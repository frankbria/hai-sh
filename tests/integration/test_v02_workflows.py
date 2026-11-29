"""
End-to-end v0.2 workflows (#54): the real `hai` CLI, a fake Ollama, a temporary
HOME, and real git repositories and history files. Each test checks what the
model would receive (the request body the fake Ollama records) or what hai
keeps between runs.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.fake_ollama import FakeOllama

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def fake():
    server = FakeOllama(installed={"gemma4:e2b": 1}).start()
    yield server
    server.stop()


@pytest.fixture
def home(tmp_path, fake):
    home = tmp_path / "home"
    (home / ".hai").mkdir(parents=True)
    (home / ".hai" / "config.yaml").write_text(
        "provider: ollama\n"
        "providers:\n"
        "  ollama:\n"
        f'    base_url: "{fake.url}"\n'
        '    model: "gemma4:e2b"\n'
    )
    return home


def set_config(home: Path, extra: str) -> None:
    path = home / ".hai" / "config.yaml"
    path.write_text(path.read_text() + extra)


def run_hai(home, cwd, *args, env=None, timeout=60):
    e = {
        "HOME": str(home),
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "NO_COLOR": "1",
        "TERM": "dumb",
        "SHELL": "/bin/bash",
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    e.update(env or {})
    return subprocess.run(
        [sys.executable, "-m", "hai_sh", *args],
        cwd=cwd, env=e, capture_output=True, text=True, timeout=timeout,
    )


def last_prompt(fake) -> str:
    body = fake.generate_payloads[-1]
    return body.get("system", "") + "\n" + body.get("prompt", "")


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "T")
    (repo / "README.md").write_text("hello\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "first commit")
    return repo


# ---------------------------------------------------------------- basics


def test_suggest_only_returns_json_and_the_request_has_hais_instructions(fake, home, repo):
    proc = run_hai(home, repo, "--suggest-only", "list", "the", "files")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["command"] == "ls"
    assert "You are hai" in last_prompt(fake)


def test_context_appears_once(fake, home, repo):
    run_hai(home, repo, "--suggest-only", "what", "time", "is", "it")
    prompt = last_prompt(fake)
    assert prompt.count(f"Current directory: {repo}") == 1
    assert "Git branch: unknown" not in prompt


# ---------------------------------------------------------------- git (#42)


def test_git_context_names_dirty_files_and_stashes(fake, home, repo):
    (repo / "README.md").write_text("changed\n")
    git(repo, "stash", "push", "-q", "-m", "wip login form")
    (repo / "new file.txt").write_text("x")
    (repo / "README.md").write_text("changed again\n")
    git(repo, "add", "README.md")
    run_hai(home, repo, "--suggest-only", "what", "changed", "in", "git")
    prompt = last_prompt(fake)
    assert "Staged: README.md" in prompt
    assert "Untracked: new file.txt" in prompt
    assert "wip login form" in prompt


def test_git_context_outside_a_repository_is_absent(fake, home, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    run_hai(home, plain, "--suggest-only", "show", "git", "branch")
    assert "Git Repository: Yes" not in last_prompt(fake)


# ---------------------------------------------------------------- history (#39, #49)


def test_shell_history_reaches_the_prompt_newest_last(fake, home, repo):
    (home / ".bash_history").write_text("ls\npytest -x\nmake build\n")
    run_hai(home, repo, "--suggest-only", "run", "that", "again")
    prompt = last_prompt(fake)
    assert prompt.index("pytest -x") < prompt.index("make build")


def test_secrets_in_history_never_reach_the_prompt(fake, home, repo):
    secret = "sk-" + "q" * 40
    (home / ".bash_history").write_text(
        f"export OPENAI_API_KEY={secret}\ncurl -u bob:" + "open" + "sesame42 https://x\nls -la\n"
    )
    run_hai(home, repo, "--suggest-only", "run", "that", "again")
    prompt = last_prompt(fake)
    assert secret not in prompt and "opensesame42" not in prompt
    assert "ls -la" in prompt


def test_timestamped_bash_history_and_repeats_are_condensed(fake, home, repo):
    (home / ".bash_history").write_text(
        "#1700000000\ngit status\n#1700000001\ngit status\n#1700000002\ngit status\n"
    )
    run_hai(home, repo, "--suggest-only", "run", "that", "again")
    prompt = last_prompt(fake)
    assert "git status (×3)" in prompt
    assert "#1700000000" not in prompt


def test_zsh_history_format(fake, home, repo):
    (home / ".zsh_history").write_text(": 1700000000:0;docker ps\n")
    run_hai(home, repo, "--suggest-only", "run", "that", "again", env={"SHELL": "/usr/bin/zsh"})
    assert "docker ps" in last_prompt(fake)


# ---------------------------------------------------------------- files (#41)


def test_file_listing_follows_the_request(fake, home, repo):
    for name in ("main.py", "util.py", "notes.txt", "photo.jpg"):
        (repo / name).write_text("x")
    run_hai(home, repo, "--suggest-only", "show", "me", "the", "python", "files")
    prompt = last_prompt(fake)
    assert "main.py" in prompt and "util.py" in prompt
    assert "photo.jpg" not in prompt


def test_huge_directory_is_listed_quickly(fake, home, repo):
    big = repo / "node_modules"
    big.mkdir()
    for i in range(3000):
        (big / f"m{i}.js").write_text("")
    start = time.perf_counter()
    proc = run_hai(home, repo, "--suggest-only", "list", "files")
    assert proc.returncode == 0
    assert time.perf_counter() - start < 10
    assert "node_modules" in last_prompt(fake)


# ---------------------------------------------------------------- relevance (#47)


def test_a_git_request_keeps_git_and_leaves_out_unrelated_history(fake, home, repo):
    (home / ".bash_history").write_text("vim notes.txt\n")
    run_hai(home, repo, "--suggest-only", "what", "branch", "am", "I", "on")
    prompt = last_prompt(fake)
    assert "Git Repository: Yes" in prompt
    assert "vim notes.txt" not in prompt


def test_an_unclear_request_keeps_all_context(fake, home, repo):
    (home / ".bash_history").write_text("vim notes.txt\n")
    run_hai(home, repo, "--suggest-only", "what", "time", "is", "it")
    prompt = last_prompt(fake)
    assert "Git Repository: Yes" in prompt and "vim notes.txt" in prompt


# ---------------------------------------------------------------- budget (#48)


def test_the_request_fits_the_default_window(fake, home, repo):
    for i in range(400):
        (repo / f"file_{i:03d}_with_a_long_descriptive_name.txt").write_text("x")
    set_config(home, "context:\n  file_listing_max_files: 1000\n  max_context_tokens: 16000\n")
    run_hai(home, repo, "--suggest-only", "list", "the", "files")
    prompt = last_prompt(fake)
    # ~3 characters per token, plus 1024 for the reply, inside 4096
    assert len(prompt) // 3 + 1024 <= 4096


def test_a_too_small_window_warns(fake, home, repo):
    config = home / ".hai" / "config.yaml"
    config.write_text(config.read_text().replace(
        '    model: "gemma4:e2b"\n', '    model: "gemma4:e2b"\n    options:\n      num_ctx: 1024\n'
    ))
    proc = run_hai(home, repo, "list", "files", env={"HAI_QUIET": "1"}, timeout=60)
    assert "context window (1024 tokens)" in proc.stderr


def test_debug_shows_the_budget_and_relevance(fake, home, repo):
    proc = run_hai(home, repo, "--debug", "what", "branch", "am", "I", "on")
    assert "Debug: context budget" in proc.stderr
    assert "Debug: relevance: request needs: git" in proc.stderr


# ---------------------------------------------------------------- memory (#43)


def test_session_memory_carries_over_between_runs_in_one_terminal(fake, home, repo):
    run_hai(home, repo, "--suggest-only", "find", "large", "files")
    run_hai(home, repo, "--suggest-only", "now", "only", "the", "biggest", "one")
    prompt = last_prompt(fake)
    assert "Recent session activity" in prompt
    assert '"find large files" → ls' in prompt


def test_session_file_is_private_and_redacted(fake, home, repo):
    secret = "sk-" + "w" * 40
    run_hai(home, repo, "--suggest-only", "use", "key", secret)
    files = list((home / ".hai" / "sessions").iterdir())
    assert files and all(f.stat().st_mode & 0o077 == 0 for f in files)
    assert all(secret not in f.read_text() for f in files)


def test_session_memory_off_keeps_nothing(fake, home, repo):
    set_config(home, "memory:\n  session_enabled: false\n")
    run_hai(home, repo, "--suggest-only", "find", "large", "files")
    assert not (home / ".hai" / "sessions").exists()


# ---------------------------------------------------------------- aliases (#40)


def test_aliases_passed_by_the_shell_reach_the_prompt(fake, home, repo):
    aliases = "alias gst='git status --short'\nalias deploy='curl -u a:" + "open" + "sesame42 https://x'\n"
    run_hai(home, repo, "--suggest-only", "what", "does", "gst", "do", env={"HAI_SHELL_ALIASES": aliases})
    prompt = last_prompt(fake)
    assert "gst='git status --short'" in prompt
    assert "opensesame42" not in prompt


def test_session_variables_are_shown_and_secrets_are_not(fake, home, repo):
    run_hai(home, repo, "--suggest-only", "which", "virtualenv", "is", "active",
            env={"VIRTUAL_ENV": "/home/u/.venv", "MY_API_TOKEN": "t" * 30})
    prompt = last_prompt(fake)
    assert "VIRTUAL_ENV=/home/u/.venv" in prompt
    assert "t" * 30 not in prompt


# ---------------------------------------------------------------- config (#52)


def test_a_bad_setting_is_reported_and_hai_still_answers(fake, home, repo):
    set_config(home, "context:\n  history_length: 1000\n  histroy_length: 5\n")
    proc = run_hai(home, repo, "what", "time", "is", "it", env={"HAI_QUIET": "1"})
    assert "context.history_length is not valid" in proc.stderr
    assert "unknown setting context.histroy_length" in proc.stderr
    assert fake.generate_payloads


def test_suggest_only_output_stays_pure_json_with_warnings(fake, home, repo):
    set_config(home, "context:\n  history_length: 1000\n")
    proc = run_hai(home, repo, "--suggest-only", "list", "files")
    json.loads(proc.stdout)
    assert "not valid" not in proc.stdout + proc.stderr


# ---------------------------------------------------------------- performance


def test_a_full_request_with_all_context_is_quick(fake, home, repo):
    (home / ".bash_history").write_text("".join(f"cmd{i}\n" for i in range(5000)))
    for i in range(200):
        (repo / f"f{i}.txt").write_text("x")
    run_hai(home, repo, "--suggest-only", "list", "files")  # warm up
    start = time.perf_counter()
    proc = run_hai(home, repo, "--suggest-only", "list", "files")
    assert proc.returncode == 0
    assert time.perf_counter() - start < 5
