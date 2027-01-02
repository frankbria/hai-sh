"""
Run the real Ctrl+X Ctrl+H binding functions from bash_integration.sh and
zsh_integration.sh against a fake Ollama, the way a user's shell does.

Without gum the bindings capture `hai --suggest-only` stdout and stderr
together and parse that as JSON, so anything extra hai prints breaks every
query. These tests catch that, and check the missing-model answer reaches the
user as text with an empty command line.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fake_ollama import FakeOllama

INTEGRATIONS = Path(__file__).resolve().parents[2] / "hai_sh" / "integrations"
SHELLS = ["bash", "zsh"]

pytestmark = pytest.mark.integration


def shell_script(shell: str, line: str, prelude: str = "") -> str:
    quoted = line.replace("'", "'\\''")
    if shell == "bash":
        return (
            f"source {INTEGRATIONS / 'bash_integration.sh'} 2>/dev/null\n"
            f"{prelude}"
            f"READLINE_LINE='{quoted}'; READLINE_POINT=${{#READLINE_LINE}}\n"
            "_hai_trigger; rc=$?\n"
            'printf "\\n<<RC=%s>>\\n<<LINE=%s>>\\n" "$rc" "$READLINE_LINE"\n'
        )
    # zsh: the widget needs ZLE only for zle/bindkey; stub them.
    return (
        "zle() { :; }; bindkey() { :; }\n"
        f"source {INTEGRATIONS / 'zsh_integration.sh'}\n"
        f"{prelude}"
        f"BUFFER='{quoted}'; CURSOR=${{#BUFFER}}\n"
        "_hai_trigger_widget; rc=$?\n"
        'printf "\\n<<RC=%s>>\\n<<LINE=%s>>\\n" "$rc" "$BUFFER"\n'
    )


@pytest.fixture
def fake():
    server = FakeOllama().start()
    yield server
    server.stop()


@pytest.fixture
def env(tmp_path, fake):
    """A HOME with a config pointing at the fake, and PATH with hai but no gum."""
    home = tmp_path / "home"
    (home / ".hai").mkdir(parents=True)
    (home / ".hai" / "config.yaml").write_text(
        "provider: ollama\n"
        "providers:\n"
        "  ollama:\n"
        f'    base_url: "{fake.url}"\n'
        '    model: "gemma4:e2b"\n'
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    hai = bindir / "hai"
    repo = Path(__file__).resolve().parents[2]
    hai.write_text(f'#!/bin/sh\ncd "{repo}" && exec "{sys.executable}" -m hai_sh "$@"\n')
    hai.chmod(0o755)
    path_dirs = [str(bindir)] + [
        d for d in ("/usr/local/bin", "/usr/bin", "/bin") if os.path.isdir(d)
    ]
    e = {
        "HOME": str(home),
        "PATH": os.pathsep.join(path_dirs),
        "HAI_QUIET": "1",
        "HAI_TESTING": "1",
        "NO_COLOR": "1",
        "TERM": "dumb",
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    return e


def run_binding(shell: str, line: str, env: dict, prelude: str = ""):
    exe = shutil.which(shell)
    if exe is None:
        pytest.skip(f"{shell} is not installed")
    if any(shutil.which("gum", path=d) for d in env["PATH"].split(os.pathsep)):
        pytest.skip("gum is on PATH; this test covers the no-gum path")
    args = [exe, "--norc", "--noprofile"] if shell == "bash" else [exe, "-f"]
    proc = subprocess.run(
        args,
        input=shell_script(shell, line, prelude),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    out = proc.stdout
    rc = out.rsplit("<<RC=", 1)[1].split(">>", 1)[0]
    new_line = out.rsplit("<<LINE=", 1)[1].split(">>", 1)[0]
    return out, rc, new_line


@pytest.mark.parametrize("shell", SHELLS)
def test_command_lands_on_the_prompt(shell, fake, env):
    fake.installed["gemma4:e2b"] = 1
    out, rc, line = run_binding(shell, "@hai list the files", env)
    assert "Error parsing response" not in out, out
    assert rc == "0", out
    assert line == "\\ls", out  # the bindings escape aliases with a backslash
    assert "Lists the files." in out


@pytest.mark.parametrize("shell", SHELLS)
def test_missing_model_says_what_to_run(shell, fake, env):
    out, rc, line = run_binding(shell, "@hai list the files", env)
    assert "Error parsing response" not in out, out
    assert rc == "0", out
    assert line == "", out  # nothing put on the prompt to run
    assert "hai-model pull gemma4:e2b" in out
    assert fake.pull_requests == []


@pytest.mark.parametrize("shell", SHELLS)
def test_ollama_down_says_what_to_run(shell, env):
    cfg = Path(env["HOME"]) / ".hai" / "config.yaml"
    cfg.write_text("provider: ollama\nproviders:\n  ollama:\n    base_url: http://127.0.0.1:9\n")
    out, rc, line = run_binding(shell, "@hai list the files", env)
    assert "Error parsing response" not in out, out
    assert rc == "0", out
    assert line == ""
    assert "Ollama" in out


def stub_hai(env: dict, body: str) -> dict:
    """PATH starting with a `hai` that runs ``body`` (sh) instead of the real one."""
    stub = Path(env["HOME"]) / "stub"
    stub.mkdir()
    (stub / "hai").write_text(f"#!/bin/sh\n{body}\n")
    (stub / "hai").chmod(0o755)
    return dict(env, PATH=str(stub) + os.pathsep + env["PATH"])


NO_ANSWER = '{"conversation": "Start Ollama first.", "command": "", "confidence": 0}'


@pytest.mark.parametrize("shell", SHELLS)
def test_exit_2_with_json_is_shown_as_a_reply(shell, env):
    """hai exits 2 with its usual JSON when no model can answer (#140)."""
    e = stub_hai(env, f"echo '{NO_ANSWER}'; exit 2")
    out, rc, line = run_binding(shell, "@hai list the files", e)
    assert "Error calling hai" not in out, out
    assert "Start Ollama first." in out and '"conversation"' not in out, out
    assert rc == "0" and line == "", out


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(
    "body",
    [
        "echo 'usage: hai [-h]' >&2; exit 2",  # argparse also exits 2
        f"echo '{NO_ANSWER}'; exit 1",  # any other code is still an error
    ],
)
def test_other_failures_are_still_errors(shell, body, env):
    out, rc, line = run_binding(shell, "@hai list the files", stub_hai(env, body))
    assert "Error calling hai" in out, out
    assert rc == "1", out
    assert line == "@hai list the files", out  # the typed line comes back


@pytest.mark.parametrize("shell", SHELLS)
def test_exit_2_is_checked_with_jq_when_there_is_no_python(shell, env):
    """Without python3 the bindings parse with jq, which must spot a non-JSON reply."""
    if not shutil.which("jq"):
        pytest.skip("jq is not installed")
    bindir = Path(env["HOME"]) / "nopython"
    bindir.mkdir()
    for tool in ("sh", "jq", "awk", "head", "cat"):
        (bindir / tool).symlink_to(shutil.which(tool))
    e = stub_hai(env, 'case "$*" in *good*) echo \'' + NO_ANSWER + "'; exit 2;; esac\n"
                 "echo 'usage: hai [-h]' >&2; exit 2")
    e["PATH"] = os.pathsep.join([str(Path(env["HOME"]) / "stub"), str(bindir)])
    out, rc, line = run_binding(shell, "@hai good", e)
    assert "Start Ollama first." in out and rc == "0", out
    out, rc, line = run_binding(shell, "@hai bad", e)
    assert "Error calling hai" in out and rc == "1", out


@pytest.mark.parametrize("shell", SHELLS)
def test_command_with_quotes_lands_on_the_prompt(shell, fake, env):
    # Double quotes become \" in JSON; the old parser read those as Python
    # escapes and failed on any quoted command.
    fake.installed["gemma4:e2b"] = 1
    fake.answer = {
        "explanation": 'Finds "TODO" lines.',
        "command": 'grep -rn "TODO" .',
        "confidence": 90,
    }
    out, rc, line = run_binding(shell, "@hai find todo lines", env)
    assert "Error parsing response" not in out, out
    assert rc == "0", out
    assert line == '\\grep -rn "TODO" .', out
    assert 'Finds "TODO" lines.' in out


@pytest.mark.parametrize("shell", SHELLS)
def test_shell_aliases_reach_the_prompt(shell, fake, env):
    """A child process can't see aliases; the binding passes them to hai (#40)."""
    fake.installed["gemma4:e2b"] = 1
    script_alias = "alias gst='git status --short'\n"
    env = dict(env)
    out, rc, line = run_binding(shell, "@hai what does gst do", env, prelude=script_alias)
    assert rc == "0", out
    prompts = [r.get("prompt", "") + r.get("system", "") for r in fake.generate_payloads]
    assert any("gst='git status --short'" in p for p in prompts), prompts


@pytest.mark.parametrize("shell", SHELLS)
def test_hai_wrapper_passes_aliases_when_run_directly(shell, env):
    """Typing `hai ...` in an integrated shell runs the wrapper function."""
    exe = shutil.which(shell)
    if exe is None:
        pytest.skip(f"{shell} is not installed")
    integ = INTEGRATIONS / f"{shell}_integration.sh"
    stub = Path(env["HOME"]) / "showenv"
    stub.mkdir()
    (stub / "hai").write_text('#!/bin/sh\nprintf "%s" "$HAI_SHELL_ALIASES"\n')
    (stub / "hai").chmod(0o755)
    stubs = "zle() { :; }; bindkey() { :; }\n" if shell == "zsh" else ""
    script = (
        f"{stubs}source {integ} 2>/dev/null\n"
        "alias gst='git status --short'\n"
        "hai anything\n"
    )
    e = dict(env, PATH=str(stub) + os.pathsep + env["PATH"])
    args = [exe, "--norc", "--noprofile"] if shell == "bash" else [exe, "-f"]
    proc = subprocess.run(args, input=script, capture_output=True, text=True, env=e, timeout=30)
    assert "gst=" in proc.stdout and "git status --short" in proc.stdout, proc.stdout + proc.stderr


@pytest.mark.parametrize("shell", SHELLS)
def test_integration_loads_when_hai_is_already_an_alias(shell, env):
    exe = shutil.which(shell)
    if exe is None:
        pytest.skip(f"{shell} is not installed")
    stubs = "zle() { :; }; bindkey() { :; }\n" if shell == "zsh" else ""
    script = (
        f"{stubs}alias hai='hai --debug'\n"
        f"source {INTEGRATIONS / f'{shell}_integration.sh'} 2>&1\n"
        "echo LOADED\n"
    )
    args = [exe, "--norc", "--noprofile"] if shell == "bash" else [exe, "-f"]
    proc = subprocess.run(args, input=script, capture_output=True, text=True, env=env, timeout=30)
    assert "LOADED" in proc.stdout, proc.stdout + proc.stderr
    assert "parse error" not in proc.stdout + proc.stderr
