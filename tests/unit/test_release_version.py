"""Tests for scripts/release_version.py, the Publish workflow's version gate."""

import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "release_version", REPO / "scripts" / "release_version.py"
)
rv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rv)


def _make_repo(tmp_path, pyproject="0.1.4", init="0.1.4", changelog="## Unreleased\n"):
    (tmp_path / "hai_sh").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "hai-sh"\nversion = "{pyproject}"\n'
        '\n[tool.ruff]\ntarget-version = "py39"\n'
    )
    (tmp_path / "hai_sh" / "__init__.py").write_text(
        f'"""hai."""\n__version__ = "{init}"\n__all__ = ["__version__"]\n'
    )
    (tmp_path / "CHANGELOG.md").write_text(f"# Changelog\n\n{changelog}")
    return tmp_path


def test_real_repo_versions_agree():
    """pyproject.toml and hai_sh/__init__.py carry the same version today."""
    import hai_sh

    assert rv.current_version(REPO) == hai_sh.__version__


def test_install_shell_reports_the_package_version(monkeypatch, capsys):
    """hai-install-shell --version follows __version__ instead of a typed copy."""
    import hai_sh
    from hai_sh import install_shell

    monkeypatch.setattr("sys.argv", ["hai-install-shell", "--version"])
    with pytest.raises(SystemExit):
        install_shell.main()
    assert capsys.readouterr().out.strip() == f"hai-sh {hai_sh.__version__}"


class TestTestPyPI:
    def test_writes_the_version_into_both_files(self, tmp_path):
        root = _make_repo(tmp_path)
        assert rv.prepare(root, "testpypi", "0.1.5rc1") == "0.1.5rc1"
        assert 'version = "0.1.5rc1"' in (root / "pyproject.toml").read_text()
        assert '__version__ = "0.1.5rc1"' in (root / "hai_sh" / "__init__.py").read_text()
        # Other lines that look like versions are untouched.
        assert 'target-version = "py39"' in (root / "pyproject.toml").read_text()

    def test_normalises_the_version(self, tmp_path):
        root = _make_repo(tmp_path)
        assert rv.prepare(root, "testpypi", "0.1.5-RC1") == "0.1.5rc1"

    def test_needs_a_version(self, tmp_path):
        with pytest.raises(rv.ReleaseError, match="needs --version"):
            rv.prepare(_make_repo(tmp_path), "testpypi", "")

    @pytest.mark.parametrize("bad", ["0.1.4", "0.1.4rc1", "0.1.3"])
    def test_refuses_a_version_not_above_the_current_one(self, tmp_path, bad):
        root = _make_repo(tmp_path)
        with pytest.raises(rv.ReleaseError, match="must be higher"):
            rv.prepare(root, "testpypi", bad)
        assert 'version = "0.1.4"' in (root / "pyproject.toml").read_text()

    @pytest.mark.parametrize("bad", ["next", "0.1.5 rc1", '0.1.5"\nevil = "1'])
    def test_refuses_an_invalid_version(self, tmp_path, bad):
        root = _make_repo(tmp_path)
        with pytest.raises(rv.ReleaseError, match="not a valid PEP 440"):
            rv.prepare(root, "testpypi", bad)
        assert (root / "pyproject.toml").read_text().count("version") == 2

    def test_refuses_a_local_version(self, tmp_path):
        with pytest.raises(rv.ReleaseError, match="local part"):
            rv.prepare(_make_repo(tmp_path), "testpypi", "0.1.5rc1+mine")

    def test_refuses_files_that_disagree(self, tmp_path):
        with pytest.raises(rv.ReleaseError, match="pyproject.toml says 0.1.4"):
            rv.prepare(_make_repo(tmp_path, init="0.1.3"), "testpypi", "0.1.5rc1")


class TestPyPI:
    def test_passes_a_bumped_version_with_a_changelog_section(self, tmp_path):
        root = _make_repo(tmp_path, "0.1.5", "0.1.5", "## v0.1.5 (2026-12-01)\n")
        before = (root / "pyproject.toml").read_text()
        assert rv.prepare(root, "pypi", "") == "0.1.5"
        assert rv.prepare(root, "pypi", "0.1.5") == "0.1.5"
        assert (root / "pyproject.toml").read_text() == before
        bare = _make_repo(tmp_path / "bare", "0.1.5", "0.1.5", "## v0.1.5\n")
        assert rv.prepare(bare, "pypi", "") == "0.1.5"

    def test_refuses_a_version_that_isnt_in_the_files(self, tmp_path):
        root = _make_repo(tmp_path, changelog="## v0.1.4\n")
        with pytest.raises(rv.ReleaseError, match="bump the version in a PR first"):
            rv.prepare(root, "pypi", "0.1.5")

    @pytest.mark.parametrize(
        "headings",
        [
            "## v0.1.50\n## Unreleased\n",
            "## v0.1.5.1 (2026-12-01)\n",
            "## v0.1.5+local\n",
            "## v0.1.5rc1\n",
            "## Unreleased\n\n```markdown\n## v0.1.5 (example)\n```\n",
            "## Unreleased\n\n````markdown\n```\n## v0.1.5 (example)\n````\n",
            "## Unreleased\n\n~~~\n## v0.1.5 (example)\n~~~~\n",
            "## Unreleased\n\n```\n## v0.1.5 (left open)\n",
            "## Unreleased\n\n<!--\n## v0.1.5\n-->\n",
        ],
    )
    def test_refuses_without_a_changelog_section(self, tmp_path, headings):
        root = _make_repo(tmp_path, "0.1.5", "0.1.5", headings)
        with pytest.raises(rv.ReleaseError, match='no "## v0.1.5" section'):
            rv.prepare(root, "pypi", "")

    def test_refuses_a_local_version(self, tmp_path):
        root = _make_repo(tmp_path, "0.1.5+local", "0.1.5+local", "## v0.1.5+local\n")
        with pytest.raises(rv.ReleaseError, match="local part"):
            rv.prepare(root, "pypi", "")

    def test_refuses_a_version_not_in_normal_form(self, tmp_path):
        """The built files use the normal form, so the workflow's name check would fail."""
        root = _make_repo(tmp_path, "0.1.5-RC1", "0.1.5-RC1", "## v0.1.5-RC1\n")
        with pytest.raises(rv.ReleaseError, match="write it as 0.1.5rc1"):
            rv.prepare(root, "pypi", "")

    def test_refuses_a_dev_release(self, tmp_path):
        root = _make_repo(tmp_path, "0.1.5.dev1", "0.1.5.dev1", "## v0.1.5.dev1\n")
        with pytest.raises(rv.ReleaseError, match="dev release"):
            rv.prepare(root, "pypi", "")


def test_main_reports_errors_without_a_traceback(tmp_path, capsys):
    root = _make_repo(tmp_path)
    assert rv.main(["--target", "testpypi", "--version", "0.1.5rc1", "--root", str(root)]) == 0
    assert capsys.readouterr().out.strip() == "0.1.5rc1"
    assert rv.main(["--target", "pypi", "--root", str(root)]) == 1
    assert "release_version:" in capsys.readouterr().err


def test_workflow_only_runs_by_hand_and_pins_the_publish_action():
    """Publishing never starts on a push or PR, and the upload action is pinned."""
    text = (REPO / ".github" / "workflows" / "publish.yml").read_text()
    on_block = text.split("\non:", 1)[1].split("\npermissions:", 1)[0]
    assert "workflow_dispatch" in on_block
    for trigger in ("push", "pull_request", "release", "schedule"):
        assert not re.search(rf"^\s+{trigger}:", on_block, re.MULTILINE)
    uses = re.findall(r"uses:\s*(pypa/gh-action-pypi-publish@\S+)", text)
    assert uses and all(re.fullmatch(r"pypa/gh-action-pypi-publish@[0-9a-f]{40}", u) for u in uses)
    # Inputs reach shell steps only through env, never ${{ }} inside run:
    for run in re.findall(r"run: \|\n((?:\s{10,}.*\n)+)", text):
        assert "${{ inputs." not in run and "${{ github.event.inputs" not in run


_spec_up = importlib.util.spec_from_file_location("check_uploaded", REPO / "scripts" / "check_uploaded.py")
cu = importlib.util.module_from_spec(_spec_up)
_spec_up.loader.exec_module(cu)


class TestCheckUploaded:
    def test_all_files_served_unchanged(self):
        assert cu.compare({"a.whl": "1", "a.tar.gz": "2"}, {"a.whl": "1", "a.tar.gz": "2", "x": "9"}) == []

    def test_reports_a_missing_file(self):
        assert cu.compare({"a.whl": "1", "a.tar.gz": "2"}, {"a.whl": "1"}) == ["a.tar.gz is not on the index"]

    def test_reports_a_file_that_differs(self):
        (problem,) = cu.compare({"a.whl": "1"}, {"a.whl": "3"})
        assert "has sha256 3, built 1" in problem

    def test_stops_at_once_on_a_different_file(self, tmp_path, monkeypatch):
        (tmp_path / "a.whl").write_bytes(b"built")
        calls = []
        monkeypatch.setattr(cu, "index_files", lambda base, v: calls.append(v) or {"a.whl": "other"})
        monkeypatch.setattr(cu.time, "sleep", lambda s: pytest.fail("should not wait"))
        assert cu.main(["https://pypi.org", "0.1.5", str(tmp_path)]) == 1
        assert calls == ["0.1.5"]

    def test_waits_for_the_index_then_passes(self, tmp_path, monkeypatch):
        import hashlib

        (tmp_path / "a.whl").write_bytes(b"built")
        digest = hashlib.sha256(b"built").hexdigest()
        answers = iter([{}, {"a.whl": digest}])
        monkeypatch.setattr(cu, "index_files", lambda base, v: next(answers))
        monkeypatch.setattr(cu.time, "sleep", lambda s: None)
        assert cu.main(["https://pypi.org", "0.1.5", str(tmp_path)]) == 0

    def test_refuses_a_non_https_index(self, tmp_path):
        assert cu.main(["http://pypi.org", "0.1.5", str(tmp_path)]) == 2


class TestCheckBeforeUpload:
    """--before stops a run whose files differ from ones already on the index."""

    @staticmethod
    def _dist(tmp_path):
        import hashlib

        (tmp_path / "a.whl").write_bytes(b"wheel")
        (tmp_path / "a.tar.gz").write_bytes(b"sdist")
        return {n: hashlib.sha256(b).hexdigest() for n, b in (("a.whl", b"wheel"), ("a.tar.gz", b"sdist"))}

    def test_new_version_passes(self, tmp_path, monkeypatch):
        import urllib.error

        self._dist(tmp_path)

        def not_found(base, v):
            raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)

        monkeypatch.setattr(cu, "index_files", not_found)
        assert cu.main(["--before", "https://pypi.org", "0.1.5", str(tmp_path)]) == 0

    def test_same_files_from_a_partial_upload_pass(self, tmp_path, monkeypatch):
        digests = self._dist(tmp_path)
        monkeypatch.setattr(cu, "index_files", lambda base, v: {"a.whl": digests["a.whl"]})
        assert cu.main(["--before", "https://pypi.org", "0.1.5", str(tmp_path)]) == 0

    def test_a_different_file_already_there_stops_the_upload(self, tmp_path, monkeypatch, capsys):
        self._dist(tmp_path)
        monkeypatch.setattr(cu, "index_files", lambda base, v: {"a.whl": "from-another-build"})
        assert cu.main(["--before", "https://pypi.org", "0.1.5", str(tmp_path)]) == 1
        assert "a.whl on the index has sha256 from-another-build" in capsys.readouterr().err

    def test_a_file_this_run_didnt_build_stops_the_upload(self, tmp_path, monkeypatch, capsys):
        digests = self._dist(tmp_path)
        monkeypatch.setattr(cu, "index_files", lambda base, v: {**digests, "a-other.whl": "x"})
        assert cu.main(["--before", "https://pypi.org", "0.1.5", str(tmp_path)]) == 1
        assert "a-other.whl is on the index but this run didn't build it" in capsys.readouterr().err

    def test_other_index_errors_stop_the_upload(self, tmp_path, monkeypatch):
        import urllib.error

        self._dist(tmp_path)

        def server_error(base, v):
            raise urllib.error.HTTPError("u", 503, "Unavailable", {}, None)

        monkeypatch.setattr(cu, "index_files", server_error)
        assert cu.main(["--before", "https://pypi.org", "0.1.5", str(tmp_path)]) == 1


def test_workflow_checks_the_index_before_each_upload():
    text = (REPO / ".github" / "workflows" / "publish.yml").read_text()
    for job, index in (("publish-testpypi", "https://test.pypi.org"), ("publish-pypi", "https://pypi.org")):
        body = text.split(f"\n  {job}:\n", 1)[1].split("\n  verify-testpypi:", 1)[0]
        before = body.index(f"check_uploaded.py --before {index} ")
        upload = body.index("pypa/gh-action-pypi-publish@")
        after = body.index(f"check_uploaded.py {index} ")
        assert before < upload < after


def test_workflow_lets_the_index_refuse_other_files():
    """skip-existing would let a different file with the same name pass silently."""
    text = (REPO / ".github" / "workflows" / "publish.yml").read_text()
    assert not re.search(r"^\s*skip-existing:", text, re.MULTILINE)


def test_check_uploaded_retries_a_stalled_read(tmp_path, monkeypatch):
    import hashlib

    (tmp_path / "a.whl").write_bytes(b"built")
    digest = hashlib.sha256(b"built").hexdigest()
    answers = iter([TimeoutError("read timed out"), {"a.whl": digest}])

    def index(base, v):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(cu, "index_files", index)
    monkeypatch.setattr(cu.time, "sleep", lambda s: None)
    assert cu.main(["https://pypi.org", "0.1.5", str(tmp_path)]) == 0


def test_check_uploaded_ignores_publish_attestations(tmp_path, monkeypatch):
    """gh-action-pypi-publish leaves NAME.publish.attestation files in dist/."""
    import hashlib

    (tmp_path / "a-1.0-py3-none-any.whl").write_bytes(b"built")
    (tmp_path / "a-1.0-py3-none-any.whl.publish.attestation").write_bytes(b"{}")
    digest = hashlib.sha256(b"built").hexdigest()
    monkeypatch.setattr(cu, "index_files", lambda base, v: {"a-1.0-py3-none-any.whl": digest})
    monkeypatch.setattr(cu.time, "sleep", lambda s: pytest.fail("should not wait"))
    assert cu.main(["https://pypi.org", "1.0", str(tmp_path)]) == 0


@pytest.mark.parametrize(
    "changelog, found",
    [
        ("<!--\n```\n-->\n## v0.1.5 (2026-12-01)\n", True),
        ("```\n<!--\n```\n## v0.1.5 (2026-12-01)\n", True),
        ("<!-- ``` -->\n## v0.1.5\n", True),
        ("```\n<!--\n## v0.1.5\n```\n", False),
        ("<!-- draft -->## v0.1.5\n", False),
        ("Hide drafts with `<!--`.\n\n## v0.1.5\n", True),
        ("```python\n## v0.1.5\n```\n", False),
    ],
)
def test_changelog_gate_reads_fences_and_comments_in_order(tmp_path, changelog, found):
    root = _make_repo(tmp_path, "0.1.5", "0.1.5", changelog)
    if found:
        assert rv.prepare(root, "pypi", "") == "0.1.5"
    else:
        with pytest.raises(rv.ReleaseError, match='no "## v0.1.5" section'):
            rv.prepare(root, "pypi", "")


def test_check_uploaded_fails_on_a_file_this_run_didnt_build(tmp_path, monkeypatch, capsys):
    import hashlib

    (tmp_path / "a.whl").write_bytes(b"built")
    digest = hashlib.sha256(b"built").hexdigest()
    monkeypatch.setattr(cu, "index_files", lambda base, v: {"a.whl": digest, "a-linux.whl": "x"})
    monkeypatch.setattr(cu.time, "sleep", lambda s: pytest.fail("should not wait"))
    assert cu.main(["https://pypi.org", "0.1.5", str(tmp_path)]) == 1
    assert "a-linux.whl is on the index but this run didn't build it" in capsys.readouterr().err


def test_install_check_covers_python_3_9_on_linux_with_a_runner_that_has_it():
    """setup-python has no 3.9 build for Ubuntu 26.04 (today's ubuntu-latest).

    The run for 0.1.5rc1 failed there, so the 3.9 Linux leg is pinned to an
    Ubuntu that has the build, and no 3.9 leg is left on ubuntu-latest.
    """
    import yaml

    text = (REPO / ".github" / "workflows" / "publish.yml").read_text()
    matrix = yaml.safe_load(text)["jobs"]["verify-testpypi"]["strategy"]["matrix"]
    legs = {(os_, py) for os_ in matrix["os"] for py in matrix["python"]}
    legs -= {(e["os"], e["python"]) for e in matrix.get("exclude", [])}
    legs |= {(i["os"], i["python"]) for i in matrix.get("include", [])}
    assert ("ubuntu-latest", "3.9") not in legs
    assert ("ubuntu-24.04", "3.9") in legs
    assert {("ubuntu-latest", "3.13"), ("macos-latest", "3.9"), ("macos-latest", "3.13")} <= legs
