"""Parallel context collection with a timeout and a sequential fallback (#50)."""

import threading
import time

import pytest

from hai_sh.prompt import collect_context, run_collectors


@pytest.mark.unit
def test_collectors_run_in_parallel():
    # Check that the collectors overlap rather than timing the whole run: a
    # stalled CI runner once took 0.47 s against a 0.45 s bound.
    spans = {}

    def slow(name):
        def run():
            started = time.perf_counter()
            time.sleep(0.2)
            spans[name] = (started, time.perf_counter())
            return name
        return run

    results, report = run_collectors({"a": slow("A"), "b": slow("B"), "c": slow("C")}, timeout=2.0)
    assert results == {"a": "A", "b": "B", "c": "C"}
    assert report == {"timed_out": [], "failed": [], "mode": "parallel"}
    # Every collector started before any of them finished.
    assert max(s for s, _ in spans.values()) < min(e for _, e in spans.values())


@pytest.mark.unit
def test_a_source_past_the_timeout_is_left_out():
    release = threading.Event()

    def stuck():
        release.wait(5)
        return "late"

    start = time.perf_counter()
    results, report = run_collectors({"fast": lambda: "ok", "stuck": stuck}, timeout=0.1)
    elapsed = time.perf_counter() - start
    release.set()
    assert results == {"fast": "ok"}
    assert report["timed_out"] == ["stuck"]
    assert elapsed < 0.5


@pytest.mark.unit
def test_a_failing_source_is_skipped():
    def boom():
        raise RuntimeError("no")

    results, report = run_collectors({"ok": lambda: "fine", "bad": boom}, timeout=1.0)
    assert results == {"ok": "fine"}
    assert report["failed"] == ["bad"]


@pytest.mark.unit
def test_sequential_mode_runs_one_after_another():
    order = []

    def make(name):
        def run():
            order.append((name, threading.current_thread() is threading.main_thread()))
            return name
        return run

    results, report = run_collectors({"a": make("a"), "b": make("b")}, timeout=1.0, parallel=False)
    assert results == {"a": "a", "b": "b"}
    assert order == [("a", True), ("b", True)]
    assert report["mode"] == "sequential"


@pytest.mark.unit
def test_falls_back_to_sequential_when_threads_cannot_start(monkeypatch):
    def no_threads(*args, **kwargs):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr("hai_sh.prompt.threading.Thread.start", no_threads)
    results, report = run_collectors({"a": lambda: "A", "b": lambda: "B"}, timeout=1.0)
    assert results == {"a": "A", "b": "B"}
    assert report["mode"] == "sequential"


@pytest.mark.unit
def test_empty_results_are_not_included():
    results, _ = run_collectors({"a": lambda: "", "b": lambda: "B"}, timeout=1.0)
    assert results == {"b": "B"}


@pytest.mark.unit
def test_collect_context_reports_timed_out_sources(monkeypatch, tmp_path):
    from hai_sh import context as ctx

    monkeypatch.chdir(tmp_path)
    release = threading.Event()
    monkeypatch.setattr(ctx, "get_shell_history", lambda **kw: release.wait(5) or {})
    config = {"context": {"include_git_state": False, "include_file_listing": False,
                          "context_relevance_threshold": 0.0, "collection_timeout_ms": 100}}
    report = {}
    start = time.perf_counter()
    context = collect_context(config=config, query="x", report=report)
    release.set()
    assert time.perf_counter() - start < 1.0
    assert "shell_history" not in context
    assert report["collection"]["timed_out"] == ["shell_history"]
    assert "env" in context


@pytest.mark.unit
def test_a_slow_source_no_longer_holds_up_the_request(monkeypatch, tmp_path):
    """Sequential (as before #50): a 1 s git call costs 1 s. Parallel: the limit."""
    from hai_sh import context as ctx

    monkeypatch.chdir(tmp_path)

    def slow_git(*args, **kwargs):
        time.sleep(1.0)
        return {"is_git_repo": False}

    monkeypatch.setattr(ctx, "get_git_context_enhanced", slow_git)

    def elapsed(parallel):
        config = {"context": {"include_file_listing": True, "context_relevance_threshold": 0.0,
                              "parallel_collection": parallel, "collection_timeout_ms": 300}}
        start = time.perf_counter()
        collect_context(config=config, query="x")
        return time.perf_counter() - start

    assert elapsed(False) >= 1.0
    assert elapsed(True) < 0.8


@pytest.mark.unit
def test_a_single_slow_collector_is_bounded_too():
    release = threading.Event()

    def stuck():
        release.wait(5)
        return "late"

    start = time.perf_counter()
    results, report = run_collectors({"git": stuck}, timeout=0.1)
    release.set()
    assert results == {}
    assert report["timed_out"] == ["git"]
    assert time.perf_counter() - start < 0.5


@pytest.mark.unit
def test_partial_thread_start_failure_does_not_rerun_started_sources(monkeypatch):
    real_start = threading.Thread.start
    calls = {"git": 0}
    started = []

    def start_once(self):
        if started:
            raise RuntimeError("can't start new thread")
        started.append(self)
        return real_start(self)

    def git():
        calls["git"] += 1
        return "G"

    monkeypatch.setattr("hai_sh.prompt.threading.Thread.start", start_once)
    results, report = run_collectors({"git": git, "env": lambda: "E"}, timeout=1.0)
    assert results == {"git": "G", "env": "E"}
    assert calls["git"] == 1
