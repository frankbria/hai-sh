"""Context caching between hai runs (#51)."""

import os
import subprocess
import time

import pytest

from hai_sh.context_cache import ContextCache, git_fingerprint


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.mark.unit
def test_a_value_is_reused_within_the_ttl(tmp_path):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30)
    calls = []
    def compute():
        calls.append(1)
        return {"n": len(calls)}
    assert cache.get_or_compute("git", "/p", "fp", compute) == {"n": 1}
    assert cache.get_or_compute("git", "/p", "fp", compute) == {"n": 1}
    assert len(calls) == 1


@pytest.mark.unit
def test_a_changed_fingerprint_recomputes(tmp_path):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30)
    calls = []
    def compute():
        calls.append(1)
        return len(calls)
    cache.get_or_compute("git", "/p", "a", compute)
    assert cache.get_or_compute("git", "/p", "b", compute) == 2


@pytest.mark.unit
def test_an_expired_value_recomputes(tmp_path, monkeypatch):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30)
    calls = []
    def compute():
        calls.append(1)
        return len(calls)
    cache.get_or_compute("git", "/p", "fp", compute)
    later = time.time() + 31
    monkeypatch.setattr("hai_sh.context_cache.time.time", lambda: later)
    assert cache.get_or_compute("git", "/p", "fp", compute) == 2


@pytest.mark.unit
def test_ttl_zero_turns_caching_off(tmp_path):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=0)
    calls = []
    def compute():
        calls.append(1)
        return len(calls)
    cache.get_or_compute("git", "/p", "fp", compute)
    assert cache.get_or_compute("git", "/p", "fp", compute) == 2
    assert not (tmp_path / "cache").exists() or not list((tmp_path / "cache").iterdir())


@pytest.mark.unit
def test_cache_size_is_bounded(tmp_path):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30, max_entries=5)
    for i in range(12):
        cache.get_or_compute("git", f"/p{i}", "fp", lambda: {"i": 1})
    files = [p for p in (tmp_path / "cache").iterdir() if p.name.startswith("ctx-")]
    assert len(files) <= 5


@pytest.mark.unit
def test_cache_files_are_private_and_corruption_recomputes(tmp_path):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30)
    cache.get_or_compute("git", "/p", "fp", lambda: 1)
    (entry,) = [p for p in (tmp_path / "cache").iterdir() if p.name.startswith("ctx-")]
    assert entry.stat().st_mode & 0o077 == 0
    entry.write_text("{broken")
    assert cache.get_or_compute("git", "/p", "fp", lambda: 2) == 2


@pytest.mark.unit
def test_git_fingerprint_changes_with_commits_staging_and_new_files(sample_git_repo):
    fp = git_fingerprint(str(sample_git_repo))
    (sample_git_repo / "new.txt").write_text("x")
    time.sleep(0.01)
    os.utime(sample_git_repo, None)
    fp_new_file = git_fingerprint(str(sample_git_repo))
    assert fp_new_file != fp
    _git(sample_git_repo, "add", "new.txt")
    fp_staged = git_fingerprint(str(sample_git_repo))
    assert fp_staged != fp_new_file
    _git(sample_git_repo, "commit", "-m", "x")
    assert git_fingerprint(str(sample_git_repo)) != fp_staged


@pytest.mark.unit
def test_git_fingerprint_outside_a_repo(tmp_path):
    assert git_fingerprint(str(tmp_path)).startswith("nogit:")


@pytest.mark.unit
def test_collect_context_reuses_git_context_and_is_faster(sample_git_repo, monkeypatch):
    from hai_sh import context as ctx
    from hai_sh.prompt import collect_context

    monkeypatch.chdir(sample_git_repo)
    calls = []
    real = ctx.get_git_context_enhanced
    monkeypatch.setattr(ctx, "get_git_context_enhanced", lambda *a, **k: calls.append(1) or real(*a, **k))
    config = {"context": {"include_history": False, "include_env_vars": False, "include_file_listing": False,
                          "context_relevance_threshold": 0.0, "cache_ttl_seconds": 30}}

    t0 = time.perf_counter()
    first = collect_context(config=config, query="git status")
    t1 = time.perf_counter()
    second = collect_context(config=config, query="git status")
    t2 = time.perf_counter()

    assert first["git"] == second["git"]
    assert len(calls) == 1
    assert (t2 - t1) < (t1 - t0)

    (sample_git_repo / "README.md").write_text("changed")
    _git(sample_git_repo, "add", "README.md")
    third = collect_context(config=config, query="git status")
    assert len(calls) == 2
    assert "1 staged" in third["git"]["formatted"]
