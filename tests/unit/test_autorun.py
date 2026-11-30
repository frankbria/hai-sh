"""
Tests for auto_run_check (#126): a command runs without asking only when it
is a pure reader and the files it names exist. Confidence is checked
separately by should_auto_execute.
"""

import pytest

from hai_sh.autorun import auto_run_check


@pytest.fixture
def workdir(tmp_path):
    (tmp_path / "my notes.txt").write_text("a\nb\n")
    (tmp_path / "app.log").write_text("WARN x\nERROR y\n")
    (tmp_path / "README").write_text("readme\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("print(1)\n")
    (tmp_path / "src" / "util.py").write_text("")
    return tmp_path


RUNS = [
    'wc -l "my notes.txt"',
    "wc -l 'my notes.txt'",
    r"wc -l my\ notes.txt",
    "ls",
    "ls -la",
    "ls -la src",
    "ls src/*.py",
    "cat README",
    "head -n 5 app.log",
    "head -5 app.log",
    "tail -n1 app.log",
    "grep ERROR app.log",
    "grep -E 'WARN|ERROR' app.log",
    "grep -e ERROR app.log",
    "grep -rn print src",
    "grep -c -A 2 ERROR app.log",
    "stat README",
    "file README",
    "du -sh src",
    "df -h .",
    "pwd",
    "whoami",
    "date",
    "date +%Y.%m.%d",
    "ps aux",
    "echo hello.world",
    "printf '%s\\n' x.y",
    "git status",
    "git log -1 --oneline",
    "git diff origin/main..HEAD",
    "git show HEAD~1",
    "git rev-parse HEAD",
    "git branch",
    "git branch -a",
    "git remote -v",
    "git log -- README",
    # chains: every segment must pass
    "ps aux | grep python",
    "cat app.log | grep ERROR | wc -l",
    "git status && git log -1",
    "ls ~",
    "cat -- README",
    "cat app.log | cat -",
    "date -u -d tomorrow",
    "date -ud tomorrow",
    "grep -- -x app.log",
    "grep -ie error app.log",
    "grep -m 1 ERROR app.log",
    "date --date=tomorrow",
    "date --utc",
    "grep -f app.log README",
    "grep --file=app.log README",
    "grep --regexp ERROR app.log",
    "wc --files0-from=README",
    "file -f README",
    "date -r README",
    "date --reference=README",
    "head --lines 3 app.log",
    "ls src/*.py | wc -l",
]


@pytest.mark.unit
@pytest.mark.parametrize("command", RUNS)
def test_runs_without_asking(workdir, command):
    ok, why = auto_run_check(command, cwd=str(workdir))
    assert ok, why
    assert why is None


ASKS = [
    # arguments that don't exist
    ("wc -l my notes.txt", "my"),
    ("cat missing.txt", "missing.txt"),
    ("ls nowhere", "nowhere"),
    ("ls src/*.rs", "src/*.rs"),
    ("grep ERROR missing.log", "missing.log"),
    ("git log -- missing.py", "missing.py"),
    ("cat $HOME/x", "$"),
    ("cat app.log | grep x missing", "missing"),
    # allowed but not pure readers
    ("sed -i s/a/b/ app.log", "sed"),
    ("sed -n 1p app.log", "sed"),
    ("awk '{print $1}' app.log", "awk"),
    ("pip install requests", "pip"),
    ("python script.py", "python"),
    ("python3 -m http.server", "python3"),
    ("find . -delete", "find"),
    ("find . -name '*.py'", "find"),
    ("sort -o out.txt app.log", "sort"),
    ("uniq app.log out.txt", "uniq"),
    ("npm test", "npm"),
    ("uv sync", "uv"),
    ("poetry install", "poetry"),
    ("pytest", "pytest"),
    ("less README", "less"),
    ("top", "top"),
    # git subcommands that write or reach the network
    ("git fetch", "fetch"),
    ("git config user.name x", "config"),
    ("git branch newbranch", "branch"),
    ("git branch -d old", "branch"),
    ("git remote add o url", None),
    ("git remote rename o p", "remote"),
    ("git diff --output=patch.txt", "--output"),
    ("git log --output patch.txt", "--output"),
    ("git diff --ext-diff", "--ext-diff"),
    # writing flags on readers
    ("date -s '2020-01-01'", "date"),
    ("date --set=2020-01-01", "date"),
    ("file -C -m magic", "file"),
    ("date -us 2020-01-01", "date"),
    ("cat -- missing", "missing"),
    # files given through options must exist too
    ("grep -f missing app.log", "missing"),
    ("grep --file=missing app.log", "missing"),
    ("grep -ie ERROR missing.log", "missing.log"),
    ("grep -e ERROR -- missing.log", "missing.log"),
    ("wc --files0-from=missing.list", "missing.list"),
    ("du --files0-from missing.list", "missing.list"),
    ("file -fnames.txt", "names.txt"),
    ("file -m missing.mgc README", "missing.mgc"),
    ("date -r missing", "missing"),
    # a quoted or escaped glob is literal in Bash
    ("cat '*.log'", "*.log"),
    ('cat "src/*.py"', "src/*.py"),
    (r"cat \*.log", "*.log"),
    # a quoted ~ is literal
    ("ls '~'", "~"),
    ('cat "~/x"', "~/x"),
    # an expansion could turn into a writing option
    ("date $OPT", "$OPT"),
    ('date "$OPT"', "$OPT"),
    ("file $X README", "$X"),
    # GNU long options can be abbreviated
    ("date --se=2020-01-01", "date"),
    ("date --s 2020-01-01", "date"),
    ("file --comp -m magic", "file"),
    # one non-reader segment makes the chain ask
    ("ps aux | sort -o out.txt", "sort"),
    ("git status && git fetch", "fetch"),
    ("cat app.log | sed -n 1p", "sed"),
    # anything validate_command rejects never auto-runs
    ("rm -rf build", None),
    ("ls > out.txt", None),
    ("ls; mkdir x", None),
    ("mkdir x", None),
    ("ls 'unterminated", None),
]


@pytest.mark.unit
@pytest.mark.parametrize("command,reason", ASKS)
def test_asks_first(workdir, command, reason):
    ok, why = auto_run_check(command, cwd=str(workdir))
    assert not ok, f"{command!r} should ask"
    assert why
    if reason:
        assert reason in why, why


@pytest.mark.unit
def test_issue_example_missing_words_are_named(workdir):
    ok, why = auto_run_check("wc -l my notes.txt", cwd=str(workdir))
    assert not ok
    assert "'my'" in why


@pytest.mark.unit
def test_defaults_to_current_directory(workdir, monkeypatch):
    monkeypatch.chdir(workdir)
    assert auto_run_check("cat README")[0] is True
    assert auto_run_check("cat nope")[0] is False


@pytest.mark.unit
def test_empty_command():
    assert auto_run_check("")[0] is False


@pytest.mark.unit
def test_dangling_symlink_asks(workdir):
    (workdir / "latest.log").symlink_to(workdir / "rotated.log")
    ok, why = auto_run_check("cat latest.log", cwd=str(workdir))
    assert not ok
    assert "latest.log" in why


@pytest.mark.unit
def test_literal_glob_name_that_exists_runs(workdir):
    (workdir / "*.log").write_text("x")
    assert auto_run_check("cat '*.log'", cwd=str(workdir))[0] is True
