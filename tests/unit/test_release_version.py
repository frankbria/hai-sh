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
