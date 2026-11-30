"""
Main-flow tests for #126: auto-run needs a pure reader whose files exist,
plus the confidence threshold.
"""

import io
from unittest.mock import Mock, patch

import pytest

from hai_sh.__main__ import main


def _run(command, confidence, execution=None, argv_extra=()):
    config = {
        "provider": "ollama",
        "providers": {"ollama": {"base_url": "http://localhost:11434", "model": "m"}},
        "execution": execution if execution is not None else {},
    }
    response = {"conversation": "Counting lines.", "command": command, "confidence": confidence}
    result = Mock(success=True, exit_code=0, stdout="2 my notes.txt", stderr="")
    fallback = Mock(provider=Mock(), provider_name="ollama", had_fallback=False)
    confirm = Mock(return_value=("cancel", command))
    execute = Mock(return_value=result)

    with patch("sys.argv", ["hai", *argv_extra, "count", "lines"]), \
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
def notes_dir(tmp_path, monkeypatch):
    (tmp_path / "my notes.txt").write_text("a\nb\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


@pytest.mark.unit
def test_unquoted_missing_words_prompt_even_at_95(notes_dir):
    (notes_dir / "my notes.txt").unlink()
    code, confirm, execute, out = _run("wc -l my notes.txt", 95)
    confirm.assert_called_once()
    execute.assert_not_called()
    assert "Asking first" in out and "'my'" in out


@pytest.mark.unit
def test_quoted_existing_file_auto_runs(notes_dir):
    code, confirm, execute, out = _run('wc -l "my notes.txt"', 85)
    assert code == 0
    confirm.assert_not_called()
    execute.assert_called_once_with('wc -l "my notes.txt"')
    assert "Asking first" not in out


@pytest.mark.unit
def test_below_threshold_still_prompts(notes_dir):
    code, confirm, execute, out = _run('wc -l "my notes.txt"', 84)
    confirm.assert_called_once()
    execute.assert_not_called()


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    ["sed -i s/a/b/ 'my notes.txt'", "pip install requests", "python -c 'print(1)'",
     "find . -delete", "git fetch"],
)
def test_writers_always_prompt(notes_dir, command):
    code, confirm, execute, out = _run(command, 100)
    confirm.assert_called_once()
    execute.assert_not_called()


@pytest.mark.unit
@pytest.mark.parametrize(
    "execution",
    [{"require_confirmation": True}, {"auto_execute": False}],
)
def test_require_confirmation_and_auto_execute_false_unchanged(notes_dir, execution):
    code, confirm, execute, out = _run('wc -l "my notes.txt"', 100, execution)
    confirm.assert_called_once()
    execute.assert_not_called()
    # these settings ask without the auto-run note
    assert "Asking first" not in out


@pytest.mark.unit
def test_yes_flag_still_forces_run(notes_dir):
    code, confirm, execute, out = _run("wc -l missing.txt", 50, argv_extra=("--yes",))
    confirm.assert_not_called()
    execute.assert_called_once()

