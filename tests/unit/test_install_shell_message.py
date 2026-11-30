"""
hai-install-shell's usage message must match what the shell scripts do
(#125): @hai is only an optional prefix for the Ctrl+X Ctrl+H shortcut;
nothing handles it on Enter.
"""

import pytest

from hai_sh.install_shell import install_shell_integration


@pytest.mark.unit
def test_usage_message_ties_at_hai_to_the_shortcut(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert install_shell_integration("bash") == 0
    out = capsys.readouterr().out
    usage = out[out.index("Usage:"):]

    assert "Ctrl+X Ctrl+H" in usage
    assert "Or use the @hai prefix" not in usage
    at_hai = [line for line in usage.splitlines() if "@hai" in line]
    assert at_hai, "the message should still explain the optional prefix"
    for line in at_hai:
        assert "Ctrl+X Ctrl+H" in line or "shortcut" in line, line
    assert "not on Enter" in usage
