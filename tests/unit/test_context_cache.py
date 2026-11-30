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
    first_s = time.perf_counter() - t0
    # Best of five cached calls: a shared CI runner can stall one call (a
    # macOS py3.9 job once took 170 ms for a cached call after a 22 ms first
    # one), but not all five, while a cache that doesn't work makes every
    # call as slow as the first.
    cached_s = []
    for _ in range(5):
        t1 = time.perf_counter()
        second = collect_context(config=config, query="git status")
        cached_s.append(time.perf_counter() - t1)
        assert first["git"] == second["git"]

    assert len(calls) == 1
    assert min(cached_s) < first_s

    (sample_git_repo / "README.md").write_text("changed")
    _git(sample_git_repo, "add", "README.md")
    third = collect_context(config=config, query="git status")
    assert len(calls) == 2
    assert "1 staged" in third["git"]["formatted"]


@pytest.mark.unit
def test_git_environment_overrides_are_part_of_the_key(tmp_path, monkeypatch):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30)
    calls = []

    def compute():
        calls.append(1)
        return len(calls)

    from hai_sh.context_cache import cache_key

    monkeypatch.setenv("GIT_DIR", "/repo/a/.git")
    cache.get_or_compute("git", cache_key("/work"), "fp", compute)
    monkeypatch.setenv("GIT_DIR", "/repo/b/.git")
    assert cache.get_or_compute("git", cache_key("/work"), "fp", compute) == 2


@pytest.mark.unit
def test_a_fetch_changes_the_fingerprint(sample_git_repo):
    fp = git_fingerprint(str(sample_git_repo))
    (sample_git_repo / ".git" / "FETCH_HEAD").write_text("x")
    assert git_fingerprint(str(sample_git_repo)) != fp


@pytest.mark.unit
def test_linked_worktree_refs_come_from_the_common_dir(sample_git_repo, tmp_path):
    wt = tmp_path / "wt"
    _git(sample_git_repo, "worktree", "add", "-q", str(wt), "-b", "side")
    fp = git_fingerprint(str(wt))
    (wt / "x.txt").write_text("x")
    _git(wt, "stash", "push", "-u", "-m", "s")
    assert git_fingerprint(str(wt)) != fp


@pytest.mark.unit
def test_undecodable_path_bytes_do_not_break_the_cache(tmp_path):
    cache = ContextCache(tmp_path / "cache", ttl_seconds=30)
    key = "/work/" + b"bad\xff".decode("utf-8", "surrogateescape")
    assert cache.get_or_compute("git", key, "fp", lambda: 1) == 1
    assert cache.get_or_compute("git", key, "fp", lambda: 2) == 1


@pytest.mark.unit
def test_a_fifo_head_does_not_hang(tmp_path):
    repo = tmp_path / "r"
    (repo / ".git").mkdir(parents=True)
    os.mkfifo(repo / ".git" / "HEAD")
    start = time.perf_counter()
    git_fingerprint(str(repo))
    assert time.perf_counter() - start < 1


@pytest.mark.unit
def test_a_non_utf8_ref_name_still_fingerprints(tmp_path):
    repo = tmp_path / "r"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_bytes(b"ref: refs/heads/caf\xff\n")
    assert git_fingerprint(str(repo))
