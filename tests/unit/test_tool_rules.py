"""
#128: allow-listed awk, sed, find, sort and uniq may not run commands or
write files through their own arguments. Each rejected form has a harmless
counterpart that still passes.
"""

import shlex

import pytest

from hai_sh.prompt import validate_command
from hai_sh.tool_rules import check_tool_arguments

REJECTED = [
    # awk: system(), pipes, getline, output redirection, indirect calls
    ("awk 'BEGIN{system(\"touch x\")}'", "system"),
    ("awk 'BEGIN { system (\"id\") }'", "system"),
    ("awk '{print | \"sh\"}' notes.txt", "print"),
    ("awk '{printf \"%s\\n\", $0 |& \"sh\"}' notes.txt", "print"),
    ("awk 'BEGIN{\"date\" | getline d; print d}'", "getline"),
    ("awk '{ getline line < \"/etc/passwd\" }' notes.txt", "getline"),
    ("awk '{print > \"out.txt\"}' notes.txt", "print"),
    ("awk '{print $1 >> \"out.txt\"}' notes.txt", "print"),
    ("awk 'BEGIN{f=\"sys\" \"tem\"; @f(\"id\")}'", "@"),
    ("awk '@load \"filefuncs\"; BEGIN{}'", "@"),
    ("awk -e 'BEGIN{system(\"id\")}'", "system"),
    # nothing hides from the raw-text checks: continuations, a '"' inside a
    # regex literal, a statement running past a newline, ';' in a string
    ("awk 'BEGIN{system\\\n(\"id\")}'", "system"),
    ("awk 'BEGIN{sys\\\ntem(\"id\")}'", "system"),
    ("awk '/\"/ {system(\"id\")} /\"/' notes.txt", "system"),
    ("awk '{print $1,\n$2 > \"out.txt\"}' notes.txt", "print"),
    ("awk '{print \"};\" > \"out.txt\"}' notes.txt", "print"),
    ("awk '{print\\\n| \"sh\"}' notes.txt", "print"),
    # strict on purpose: a keyword in a string or regex also asks
    ("awk '/getline/' notes.txt", "getline"),
    ("awk '{print \"a > b\"}' notes.txt", "print"),
    ("awk --source='BEGIN{system(\"id\")}'", "system"),
    ("awk -f prog.awk notes.txt", "file"),
    ("awk --file=prog.awk notes.txt", "file"),
    ("awk -i inc.awk 'BEGIN{}'", "option"),
    ("awk -l filefuncs 'BEGIN{}'", "option"),
    ("awk -o out.txt '{print}' notes.txt", "option"),
    ("awk --dump-variables '{print}' notes.txt", "option"),
    # sed: e and w commands, the e and w flags of s///, -i, script files
    ("sed '1e touch x' notes.txt", "'e'"),
    ("sed e cmds.txt", "'e'"),
    ("sed -n '/x/ e id' notes.txt", "'e'"),
    ("sed 's/a/b/e' notes.txt", "'e'"),
    ("sed 's/a/b/ge' notes.txt", "'e'"),
    ("sed 'w out.txt' notes.txt", "'w'"),
    ("sed '/x/W out.txt' notes.txt", "'w'"),
    ("sed 's/a/b/w out.txt' notes.txt", "'w'"),
    ("sed 's|a|b|gw out.txt' notes.txt", "'w'"),
    ("sed -e p -e '$w out.txt' notes.txt", "'w'"),
    ("sed --expression='1e id' notes.txt", "'e'"),
    ("sed -ne '1e id' notes.txt", "'e'"),
    ("sed '1{e id\n}' notes.txt", "'e'"),
    ("sed 'p;w out.txt' notes.txt", "'w'"),
    ("sed '1!e id' notes.txt", "'e'"),
    ("sed ':a e id' notes.txt", "'e'"),  # a label ends at whitespace
    ("sed 'b end\nw out.txt\n:end' notes.txt", "'w'"),
    ("sed '/a\\/b/e id' notes.txt", "'e'"),
    ("sed -i s/a/b/ notes.txt", "in place"),
    ("sed -i.bak s/a/b/ notes.txt", "in place"),
    ("sed -ni s/a/b/p notes.txt", "in place"),
    ("sed --in-place s/a/b/ notes.txt", "in place"),
    ("sed --in s/a/b/ notes.txt", "in place"),
    ("sed s/a/b/ notes.txt -i", "in place"),
    ("sed -f script.sed notes.txt", "file"),
    ("sed --file=script.sed notes.txt", "file"),
    ("sed 'k' notes.txt", "recognised"),
    ("sed 's/a/b' notes.txt", "parse"),
    # find: running commands, deleting, writing files
    ("find . -delete", "-delete"),
    ("find . -name '*.tmp' -delete", "-delete"),
    ("find . -exec cat {} +", "-exec"),
    ("find . -execdir cat {} +", "-execdir"),
    ("find . -ok cat {} +", "-ok"),
    ("find . -okdir cat {} +", "-okdir"),
    ("find . -fprint out.txt", "-fprint"),
    ("find . -fprint0 out.txt", "-fprint0"),
    ("find . -fprintf out.txt '%p'", "-fprintf"),
    ("find . -fls out.txt", "-fls"),
    # sort: output file, compress program
    ("sort -o out.txt notes.txt", "-o"),
    ("sort -oout.txt notes.txt", "-o"),
    ("sort -nro out.txt notes.txt", "-o"),
    ("sort --output=out.txt notes.txt", "output"),
    ("sort --output out.txt notes.txt", "output"),
    ("sort --out=out.txt notes.txt", "output"),
    ("sort notes.txt -o notes.txt", "-o"),
    ("sort --compress-program=sh notes.txt", "compress"),
    ("sort -k 2,2 -o out.txt notes.txt", "-o"),
    # uniq: a second file operand is written
    ("uniq in.txt out.txt", "output"),
    ("uniq -c in.txt out.txt", "output"),
    ("uniq -f 1 in.txt out.txt", "output"),
    ("uniq - out.txt", "output"),
    ("uniq -- in.txt out.txt", "output"),
    # POSIXLY_CORRECT: options stop at the first file name, so -c is a file
    ("uniq in.txt -c", "output"),
    # BSD sed's -l takes no value: the -i after it is still seen
    ("sed -l -i '' s/a/b/ notes.txt", "-l"),
    # GNU's -l eats "-e", so the positional script is what runs
    ("sed 'e id' -l -e p notes.txt", "-l"),
    ("sed -l -n p notes.txt", "-l"),
    ("sed -li '' s/a/b/ notes.txt", "-l"),  # BSD: -l -i
    ("sed -nli s/a/b/ notes.txt", "-l"),
    # POSIXLY_CORRECT: options stop at the first operand, so a later -e is
    # a file name and the first operand is the script
    ("sed 'e id' notes.txt -e p", "'e'"),
    ("sed 'w out.txt' notes.txt -e p", "'w'"),
    # a long option's value is the next word, even "--"
    ("sort --temporary-directory -- -o out.txt notes.txt", "-o"),
    ("sort --temp -- -o out.txt notes.txt", "-o"),
    ("sort --bogus notes.txt", "recognised"),
    ("sort --c notes.txt", "recognised"),
]

ALLOWED = [
    # awk
    "awk '{print $1}' notes.txt",
    "awk -F, '{print $2}' data.csv",
    "awk -F ':' -v n=3 '$3 > n {print $1}' notes.txt",
    "awk '/WARN|ERROR/' app.log",
    "awk '{ if ($1 > 0) print $2 }' notes.txt",
    "awk '{ s += $1 } END { print s }' notes.txt",
    "awk -e '{print $1}' notes.txt",
    "awk 'NR==1' notes.txt",
    "awk '{printf \"%s %s\\n\", $1, $2}' notes.txt",
    "awk '{print length($0)}' notes.txt",
    # sed
    "sed 's/a/b/' notes.txt",
    "sed -n 's/a/b/gp' notes.txt",
    "sed 's/a/b/2' notes.txt",
    "sed 's/a/b/I' notes.txt",
    "sed -n '1,5p' notes.txt",
    "sed '/^#/d' notes.txt",
    "sed -E 's/(x+)/[\\1]/g' notes.txt",
    "sed 's|/usr/bin|/opt/bin|g' paths.txt",
    "sed 's/e/w/g' notes.txt",
    "sed 's/w/e/' notes.txt",
    "sed -e 's/a/b/' -e 's/c/d/' notes.txt",
    "sed --expression='s/a/b/' notes.txt",
    "sed '$!d' notes.txt",
    "sed -n '/start/,/end/p' notes.txt",
    "sed '1~2d' notes.txt",
    "sed '0,/x/s//y/' notes.txt",
    "sed 'y/abc/xyz/' notes.txt",
    "sed '1i header' notes.txt",
    "sed '$a footer' notes.txt",
    "sed '2c changed' notes.txt",
    "sed 'r other.txt' notes.txt",
    "sed '/x/{p;d}' notes.txt",
    "sed = notes.txt",
    "sed -n '$=' notes.txt",
    "sed '5q' notes.txt",
    "sed ':a;N;$!ba;s/\\n/ /g' notes.txt",
    "sed 's/a\\/b/c/' notes.txt",
    "sed '/a/I d' notes.txt",
    "sed 's/x/[e]/' notes.txt",
    # find
    "find . -name '*.py'",
    "find . -type f -newer notes.txt -print",
    "find . -name '*.log' -print0",
    "find . -maxdepth 2 -printf '%p\\n'",
    "find . -name exec",
    # sort
    "sort notes.txt",
    "sort -n -r notes.txt",
    "sort -t, -k2 data.csv",
    "sort -u notes.txt",
    "sort -- -o",
    "sort --key 2 --field-separator , notes.txt",
    "sort --reverse --numeric-sort notes.txt",
    "sed -e 's/a/b/' notes.txt -n",
    # uniq
    "uniq notes.txt",
    "uniq -c notes.txt",
    "uniq -f 1 notes.txt",
    "uniq --skip-fields 1 notes.txt",
    "uniq -",
    "uniq -c -f 1 notes.txt",
    "sed -l 80 -n p notes.txt",
    "sed -l80 -n p notes.txt",
    "uniq",
]


# Harmless to these rules, but rejected earlier by the injection and
# redirect checks (any ';' or '>' in a command), so checked at rule level only.
RULE_ONLY_ALLOWED = [
    "awk -F ':' -v n=3 '$3 > n {print $1}' notes.txt",
    "awk '{ if ($1 > 0) print $2 }' notes.txt",
    "sed '/x/{p;d}' notes.txt",
    "sed ':a;N;$!ba;s/\\n/ /g' notes.txt",
    "awk 'BEGIN{ x = 1; print x }'",
]
for _c in RULE_ONLY_ALLOWED:
    if _c in ALLOWED:
        ALLOWED.remove(_c)


def _rule(command):
    words = shlex.split(command)
    return check_tool_arguments(words[0], words)


@pytest.mark.unit
@pytest.mark.parametrize("command,reason", REJECTED)
def test_rejected(command, reason):
    # validate_command rejects it (sometimes an earlier layer gets there
    # first), and the #128 rule rejects it on its own.
    ok, _ = validate_command(command)
    assert not ok, command
    why = _rule(command)
    assert why and reason in why, (command, why)


@pytest.mark.unit
@pytest.mark.parametrize("command", ALLOWED)
def test_harmless_counterpart_passes(command):
    assert validate_command(command) == (True, None), command


@pytest.mark.unit
@pytest.mark.parametrize("command", RULE_ONLY_ALLOWED)
def test_harmless_counterpart_passes_the_rule(command):
    assert _rule(command) is None, command


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "cat notes.txt | awk '{system($0)}'",
        "ls && sed -i s/a/b/ notes.txt",
        "ps aux | sort -o out.txt",
        "cat notes.txt | uniq - out.txt",
        "git status && find . -delete",
        "cat cmds.txt | sed e",
    ],
)
def test_rules_apply_to_every_segment_of_a_chain(command):
    ok, why = validate_command(command)
    assert not ok
    assert why.startswith("'")  # names the segment


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "cat notes.txt | awk '{print $1}' | sort | uniq -c",
        "ps aux | sed -n '1p' && find . -name '*.py'",
    ],
)
def test_harmless_chains_pass(command):
    assert validate_command(command) == (True, None)


@pytest.mark.unit
def test_other_commands_are_not_checked():
    assert check_tool_arguments("ls", ["ls", "-delete"]) is None


@pytest.mark.unit
def test_unparseable_words_rejected():
    ok, why = validate_command("sed 's/a/b/' notes.txt\\")
    assert not ok


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    ["sed -i s/a/b/ notes.txt", "find . -delete", "sort -o o notes.txt",
     "uniq a b", "awk 'BEGIN{system(\"x\")}'"],
)
def test_rejected_forms_never_auto_run(tmp_path, monkeypatch, command):
    from hai_sh.autorun import auto_run_check

    monkeypatch.chdir(tmp_path)
    ok, _ = auto_run_check(command)
    assert not ok


@pytest.mark.unit
@pytest.mark.parametrize(
    "command,char",
    [
        ("uniq *.txt", "*"),
        ("sort * ", "*"),
        ("find . -name *.py", "*"),
        ("sed s/a/b/ notes?.txt", "?"),
        ("sed s/[0-9]// notes.txt", "["),
        ("sort {-o,out.txt} notes.txt", "{"),
        ("sed s/a/b/ $FILE", "$"),
        ("sed \"s/a/$X/\" notes.txt", "$"),
        ("cat notes.txt | sort -k1 $OPTS", "$"),
    ],
)
def test_unquoted_expansions_rejected_for_checked_tools(command, char):
    # A glob, brace or variable could expand into "-delete", "-o out" or a
    # second file for uniq; these tools need it quoted.
    ok, why = validate_command(command)
    assert not ok
    assert f"'{char}' outside quotes" in why


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "find . -name '*.py'",
        "find . -name \"*.py\"",
        "find . -name \\*.py",
        "awk \"{print \\$1}\" notes.txt",
        "sed 's/[0-9]//' notes.txt",
        "ls *.txt | sort",
        "grep -l x *.py | sort -u",
    ],
)
def test_quoted_expansions_pass(command):
    assert validate_command(command) == (True, None)


def _gnu_sed_with_sandbox():
    import shutil
    import subprocess

    if not shutil.which("sed"):
        return False
    r = subprocess.run(["sed", "--sandbox", "-n", "-e", "e id", "/dev/null"],
                       capture_output=True, text=True)
    return "sandbox" in r.stderr


@pytest.mark.unit
@pytest.mark.skipif(not _gnu_sed_with_sandbox(), reason="needs GNU sed (--sandbox)")
def test_sed_scripts_the_parser_accepts_never_run_or_write():
    """Oracle: GNU sed --sandbox refuses scripts with e, w or r. Any random
    script the parser accepts (r/R left out) must get past the sandbox."""
    import random
    import subprocess

    from hai_sh.tool_rules import _sed_script_problem

    pieces = ["b", "t", "T", ":", "b e", ": a", "v", "q", "l 5"] + list(
        "sewWpdgy/|,;{}![]^:.=\\ \n1$aIM"
    ) + ["s/a/b/", "e ", "w o", "[/]", "[]/]", "[[:alpha:]/]", "\\,", "s|", "/x/"]
    rng = random.Random(128)
    accepted = 0
    for _ in range(4000):
        script = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 12)))
        if _sed_script_problem(script) is not None:
            continue
        accepted += 1
        r = subprocess.run(["sed", "--sandbox", "-n", "-e", script, "/dev/null"],
                           capture_output=True, text=True)
        assert "sandbox" not in r.stderr, (script, r.stderr)
    assert accepted > 300


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        'find . "-de\\\nlete"',
        "find . -de\\\nlete",
        'sort "-\\\no" out.txt notes.txt',
    ],
)
def test_backslash_newline_rejected(command):
    # Bash drops a backslash-newline outside single quotes; shlex keeps it,
    # so the checker would see a different word than find runs.
    ok, why = validate_command(command)
    assert not ok, command


@pytest.mark.unit
def test_backslash_newline_reason():
    ok, why = validate_command('find . "-de\\\nlete"')
    assert "backslash-newline" in why
