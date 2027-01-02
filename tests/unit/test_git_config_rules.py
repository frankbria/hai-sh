"""
#137: only the reading forms of ``git config`` pass the allow-list. A setting
can name a program that a later git call runs (core.fsmonitor, core.pager,
alias.*), so anything that sets, unsets, renames or edits asks first.
"""

import os
import random
import shlex
import shutil
import subprocess

import pytest

from hai_sh.autorun import auto_run_check
from hai_sh.prompt import validate_command
from hai_sh.tool_rules import check_tool_arguments

WRITES = [
    # the forms named in the issue
    "git config core.fsmonitor touchx",
    "git config core.pager less",
    "git config core.editor vim",
    "git config core.sshCommand 'ssh -i key'",
    "git config alias.st '!touch x'",
    "git config --global core.pager less",
    # every other way to change the config
    "git config --add remote.origin.fetch x",
    "git config --replace-all user.name x",
    "git config --unset user.name",
    "git config --unset-all user.name",
    "git config --rename-section user me",
    "git config --remove-section user",
    "git config -e",
    "git config --edit",
    "git config --global -e",
    "git config -ze",
    "git config user.name x '^old$'",
    "git config -f other.cfg user.name x",
    "git config -fother.cfg user.name x",
    "git config --file=other.cfg user.name x",
    "git config --type=bool core.bare true",
    "git config --type bool core.bare true",
    "git config --bool core.bare true",
    "git config -- user.name x",
    # git stops reading options at the first name, so these set a value
    "git config user.name --get",
    "git config user.name x --list",
    # the option's value is "--get", so there is no action and this sets
    "git config --file --get user.name x",
    "git config -f --get user.name x",
    "git config --default --list user.name x",
    "git config --type --get user.name x",
    "git config --blob --get user.name x",
    # an abbreviation git accepts
    "git config --ed",
    "git config --uns user.name",
    # git 2.46's subcommands
    "git config set user.name x",
    "git config set --append user.name x",
    "git config unset user.name",
    "git config rename-section user me",
    "git config remove-section user",
    "git config edit",
    "git config edit --global",
]

READS = [
    "git config --get user.name",
    "git config --list",
    "git config -l",
    "git config -lz",
    "git config user.name",
    "git config --global user.name",
    "git config -- user.name",
    "git config --global --get user.name",
    "git config --get user.name '^F'",
    "git config --get-all remote.origin.fetch",
    "git config --get-regexp '^alias'",
    "git config --get-urlmatch http https://example.com",
    "git config --get-color color.diff.new green",
    "git config --get-colorbool color.diff",
    "git config --list --show-origin --show-scope",
    "git config --show-origin user.name",
    "git config --list --name-only",
    "git config --local --list",
    "git config -f .gitmodules --list",
    "git config --file=.gitmodules --get-regexp path",
    "git config --file .gitmodules -l",
    "git config --blob HEAD:.gitmodules --list",
    "git config --type=bool --get core.bare",
    "git config --type bool core.bare",
    "git config --bool core.bare",
    "git config --default none --get user.name",
    "git config --includes --get user.name",
    # git 2.46's subcommands
    "git config list",
    "git config list --show-origin",
    "git config get user.name",
    "git config get --all --show-names --regexp '^alias'",
    "git config get --url=https://example.com http.proxy",
    "git config get --value '^F' user.name",
]


def _rule(command):
    return check_tool_arguments("git config", shlex.split(command)[1:])


@pytest.mark.unit
@pytest.mark.parametrize("command", WRITES)
def test_changing_forms_are_rejected(command):
    ok, why = validate_command(command)
    assert not ok, command
    assert "git config" in why
    assert _rule(command)


@pytest.mark.unit
@pytest.mark.parametrize("command", READS)
def test_reading_forms_pass(command):
    assert validate_command(command) == (True, None), command


@pytest.mark.unit
def test_the_reason_says_what_is_wrong():
    assert "sets" in validate_command("git config core.pager less")[1]
    assert "--unset" in validate_command("git config --unset user.name")[1]
    assert "edit" in validate_command("git config edit")[1]


@pytest.mark.unit
def test_a_bare_git_config_has_nothing_to_read():
    ok, why = validate_command("git config")
    assert not ok and "--list" in why


@pytest.mark.unit
@pytest.mark.parametrize("command", ["git config user.name &&git config a.b c",
                                     "git status && git config core.fsmonitor touchx",
                                     "git config --list | grep user && git config a.b c"])
def test_rule_applies_to_every_command_in_a_chain(command):
    ok, why = validate_command(command)
    assert not ok and why.startswith("'git config")


@pytest.mark.unit
def test_reading_chain_passes():
    assert validate_command("git config --list | grep user") == (True, None)


@pytest.mark.unit
@pytest.mark.parametrize(
    "command,char",
    [
        ("git config core.{pager,editor}", "{"),  # two words: sets core.pager
        ("git config user.nam*", "*"),
        ("git config user.$KEY", "$"),
        ("git config -f $F --get user.name x", "$"),  # empty $F: a set
        ('git config "user.$KEY"', "$"),
    ],
)
def test_unquoted_expansions_are_rejected(command, char):
    ok, why = validate_command(command)
    assert not ok
    assert f"'{char}' outside quotes" in why


@pytest.mark.unit
def test_backslash_newline_is_rejected():
    ok, why = validate_command('git config "user.name\\\n"')
    assert not ok and "backslash-newline" in why


@pytest.mark.unit
def test_unparseable_words_are_rejected():
    assert not validate_command("git config user.name\\")[0]


@pytest.mark.unit
@pytest.mark.parametrize("command", ["git config --get user.name", "git config a.b c"])
def test_git_config_still_never_runs_without_asking(command):
    assert not auto_run_check(command)[0]


@pytest.mark.unit
@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_accepted_arguments_never_change_a_config(tmp_path):
    """Oracle: run random accepted argument lists through the real git; no
    file may appear, change or vanish, and no editor may start."""
    repo = tmp_path / "repo"
    repo.mkdir()
    edited = tmp_path / "edited"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_EDITOR": f"touch '{edited}' #",
        "GIT_PAGER": "cat",
    }
    subprocess.run(["git", "init", "-q", "."], cwd=repo, env=env, check=True)
    (tmp_path / ".gitconfig").write_text("[a]\n\tb = 1\n")
    (repo / "f").write_text("[a]\n\tb = 1\n")

    def snapshot():
        found = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
        found[tmp_path / ".gitconfig"] = (tmp_path / ".gitconfig").read_bytes()
        return found

    words = ["--get", "--get-all", "--get-regexp", "--list", "-l", "-z", "-lz", "-e", "--edit",
             "--add", "--unset", "--global", "--local", "-f", "-ff", "--file", "--file=f",
             "--type", "--type=bool", "-t", "--default", "--blob", "--show-origin", "--",
             "a.b", "a.b", "a.b", "a.c", "x", "a", "get", "list", "set", "unset", "edit",
             "rename-section", "remove-section", "--value", "--url", "--all", "--bool"]
    rng = random.Random(137)
    before = snapshot()
    accepted = refused_sets = 0
    for _ in range(2500):
        args = [rng.choice(words) for _ in range(rng.randint(1, 5))]
        if check_tool_arguments("git config", ["config", *args]) is not None:
            refused_sets += 1
            continue
        accepted += 1
        subprocess.run(["git", "config", *args], cwd=repo, env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        assert snapshot() == before and not edited.exists(), args
    assert accepted > 200 and refused_sets > 200
