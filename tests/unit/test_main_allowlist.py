"""
Main-flow tests for #134: a command that fails the allow-list is still
offered, but hai shows the reason and always asks first, even with --yes.
"""

import io
from unittest.mock import Mock, patch

import pytest

from hai_sh.__main__ import main

REASON = "not in the allow-list"


def _run(command, confidence, execution=None, argv_extra=(), confirm_result=None):
    config = {
        "provider": "ollama",
        "providers": {"ollama": {"base_url": "http://localhost:11434", "model": "m"}},
        "execution": execution if execution is not None else {},
    }
    response = {"explanation": "Making a directory.", "command": command,
                "confidence": confidence}
    result = Mock(success=True, exit_code=0, stdout="done", stderr="")
    fallback = Mock(provider=Mock(), provider_name="ollama", had_fallback=False)
    confirm = Mock(return_value=confirm_result or ("cancel", command))
    execute = Mock(return_value=result)

    with patch("sys.argv", ["hai", *argv_extra, "make", "a", "dir"]), \
         patch("hai_sh.__main__.init_hai_directory", return_value=(True, None)), \
         patch("hai_sh.__main__.load_config", return_value=config), \
         patch("hai_sh.__main__.get_available_provider", return_value=fallback), \
         patch("hai_sh.__main__.generate_with_retry", return_value=response), \
         patch("hai_sh.__main__.get_user_confirmation", confirm), \
         patch("hai_sh.__main__.execute_command", execute), \
         patch("sys.stdout", new_callable=io.StringIO) as out:
        code = main()
    return code, confirm, execute, out.getvalue()


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "notes.txt").write_text("a\nb\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("NO_COLOR", "1")
    return tmp_path


@pytest.mark.unit
@pytest.mark.parametrize("confidence", [10, 100])
def test_rejected_command_shows_reason_and_asks(home, confidence):
    code, confirm, execute, out = _run("mkdir build", confidence)
    confirm.assert_called_once_with("mkdir build")
    execute.assert_not_called()  # declined
    assert code == 0
    assert REASON in out
    assert "'mkdir'" in out
    # the reason is shown once, not again as an auto-run note
    assert out.count(REASON) == 1
    assert out.count("Asking first") == 1


@pytest.mark.unit
def test_reason_sits_between_explanation_and_command(home):
    _, _, _, out = _run("mkdir build", 100)
    assert out.index("Making a directory.") < out.index(REASON) < out.index("Command:")


@pytest.mark.unit
def test_yes_does_not_skip_prompt_for_rejected_command(home):
    code, confirm, execute, out = _run("mkdir build", 100, argv_extra=("--yes",))
    confirm.assert_called_once_with("mkdir build")
    execute.assert_not_called()
    assert REASON in out


@pytest.mark.unit
def test_yes_runs_allowlisted_command_as_today(home):
    code, confirm, execute, out = _run("wc -l notes.txt", 50, argv_extra=("--yes",))
    confirm.assert_not_called()
    execute.assert_called_once_with("wc -l notes.txt")
    assert REASON not in out


@pytest.mark.unit
def test_yes_runs_allowlisted_command_even_if_file_is_missing(home):
    # --yes skips the #126 auto-run check, as before; only the allow-list gates it
    code, confirm, execute, out = _run("wc -l missing.txt", 50, argv_extra=("--yes",))
    confirm.assert_not_called()
    execute.assert_called_once_with("wc -l missing.txt")


@pytest.mark.unit
def test_allowlisted_reader_still_auto_runs(home):
    code, confirm, execute, out = _run("wc -l notes.txt", 95)
    confirm.assert_not_called()
    execute.assert_called_once_with("wc -l notes.txt")
    assert REASON not in out


@pytest.mark.unit
@pytest.mark.parametrize(
    "execution",
    [{"require_confirmation": True}, {"auto_execute": False}],
)
def test_confirmation_settings_unchanged(home, execution):
    _, confirm, execute, out = _run("wc -l notes.txt", 100, execution)
    confirm.assert_called_once()
    execute.assert_not_called()
    assert REASON not in out

    _, confirm, execute, out = _run("mkdir build", 100, execution)
    confirm.assert_called_once()
    execute.assert_not_called()
    assert REASON in out


@pytest.mark.unit
def test_confirmed_rejected_command_runs(home):
    code, confirm, execute, out = _run(
        "mkdir build", 100, confirm_result=("execute", "mkdir build")
    )
    execute.assert_called_once_with("mkdir build")
    assert code == 0


@pytest.mark.unit
def test_edited_command_runs_as_typed(home):
    code, confirm, execute, out = _run(
        "mkdir build", 100, confirm_result=("execute", "mkdir -p build/out")
    )
    execute.assert_called_once_with("mkdir -p build/out")


@pytest.mark.unit
def test_no_color_respected(home):
    _, _, _, out = _run("mkdir build", 100)
    assert "\033[" not in out


@pytest.mark.unit
def test_dangerous_allowlisted_command_with_yes_unchanged(home):
    # The allow-list rejects rm anyway; it must ask with the reason shown.
    _, confirm, execute, out = _run("rm -rf build", 100, argv_extra=("--yes",))
    confirm.assert_called_once()
    execute.assert_not_called()
