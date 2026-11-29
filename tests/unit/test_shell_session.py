"""Shell session context: aliases and session variables (#40)."""

import time

import pytest

from hai_sh.context import format_shell_session, get_shell_aliases, get_session_env_vars


BASH_ALIASES = "alias gst='git status --short'\nalias ll='ls -alF'\nalias l='ls -CF'\n"
ZSH_ALIASES = "gst='git status --short'\nll='ls -alF'\nrun-help=man\n"


@pytest.mark.unit
def test_bash_alias_output_is_parsed():
    assert get_shell_aliases(BASH_ALIASES) == {"gst": "git status --short", "ll": "ls -alF", "l": "ls -CF"}


@pytest.mark.unit
def test_zsh_alias_output_is_parsed():
    assert get_shell_aliases(ZSH_ALIASES) == {"gst": "git status --short", "ll": "ls -alF", "run-help": "man"}


@pytest.mark.unit
def test_quoted_quotes_in_alias_values():
    raw = "alias say='echo '\\''hi'\\'''\n"
    assert get_shell_aliases(raw) == {"say": "echo 'hi'"}


@pytest.mark.unit
def test_aliases_come_from_the_environment_by_default(monkeypatch):
    monkeypatch.setenv("HAI_SHELL_ALIASES", BASH_ALIASES)
    assert "gst" in get_shell_aliases()
    monkeypatch.delenv("HAI_SHELL_ALIASES")
    assert get_shell_aliases() == {}


@pytest.mark.unit
def test_aliases_holding_secrets_are_left_out():
    raw = (
        "alias deploy='curl -u admin:" + "open" + "sesame42 https://x'\n"
        "alias tok='export GITHUB_TOKEN=ghp_" + "a" * 36 + "'\n"
        "alias ok='make test'\n"
    )
    assert get_shell_aliases(raw) == {"ok": "make test"}


@pytest.mark.unit
def test_huge_alias_list_is_capped():
    raw = "".join(f"alias a{i}='echo {i}'\n" for i in range(5000))
    aliases = get_shell_aliases(raw)
    assert 0 < len(aliases) < 5000


@pytest.mark.unit
def test_session_variables_follow_include_and_exclude(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/home/u/proj/.venv")
    monkeypatch.setenv("NODE_ENV", "development")
    monkeypatch.setenv("MY_APP_MODE", "dev")
    monkeypatch.setenv("MY_APP_TOKEN", "x" * 30)

    default = get_session_env_vars()
    assert default["VIRTUAL_ENV"] == "/home/u/proj/.venv"
    assert "MY_APP_MODE" not in default

    custom = get_session_env_vars(include=["MY_APP_*", "NODE_ENV"], exclude=["NODE_*"])
    assert custom == {"MY_APP_MODE": "dev"}  # MY_APP_TOKEN is sensitive


@pytest.mark.unit
def test_long_session_values_are_cut(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/v" * 200)
    assert len(get_session_env_vars()["VIRTUAL_ENV"]) <= 103


@pytest.mark.unit
def test_format_prefers_aliases_the_request_mentions():
    aliases = {f"a{i}": f"echo {i}" for i in range(30)}
    aliases["gst"] = "git status --short"
    text = format_shell_session({"VIRTUAL_ENV": "/v"}, aliases, query="what does gst do", max_aliases=5)
    assert "Session: VIRTUAL_ENV=/v" in text
    assert "gst='git status --short'" in text
    assert text.count("='") <= 5
    assert "(+26 more)" in text
    assert "only in your shell" in text


@pytest.mark.unit
def test_format_is_empty_without_anything():
    assert format_shell_session({}, {}, query="x") == ""


@pytest.mark.unit
def test_collection_is_fast():
    raw = "".join(f"alias a{i}='echo {i} && ls -la /tmp'\n" for i in range(300))
    # Best of five: a shared CI runner can stall one pass (a macOS py3.9 job
    # once took 53 ms against a usual 7 ms), but it won't stall all five,
    # while a real slowdown in the code makes every pass slow.
    timings = []
    for _ in range(5):
        start = time.perf_counter()
        get_shell_aliases(raw)
        get_session_env_vars()
        timings.append((time.perf_counter() - start) * 1000)
    assert min(timings) < 50


@pytest.mark.unit
def test_collect_context_includes_aliases_and_session_vars(monkeypatch, tmp_path):
    from hai_sh.prompt import collect_context

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HAI_SHELL_ALIASES", BASH_ALIASES)
    monkeypatch.setenv("VIRTUAL_ENV", "/home/u/.venv")
    config = {"context": {"include_git_state": False, "include_history": False,
                          "include_file_listing": False, "context_relevance_threshold": 0.0}}
    env_text = collect_context(config=config, query="what does gst do")["env"]["formatted"]
    assert "gst='git status --short'" in env_text
    assert "VIRTUAL_ENV=/home/u/.venv" in env_text

    config["context"]["include_aliases"] = False
    env_text = collect_context(config=config, query="what does gst do")["env"]["formatted"]
    assert "gst=" not in env_text


@pytest.mark.unit
def test_the_raw_alias_payload_is_never_a_session_variable(monkeypatch):
    monkeypatch.setenv("HAI_SHELL_ALIASES", "alias x='y'")
    monkeypatch.setenv("HAI_APP_MODE", "0")
    found = get_session_env_vars(include=["HAI_*"])
    assert "HAI_SHELL_ALIASES" not in found
    assert found == {"HAI_APP_MODE": "0"}


@pytest.mark.unit
@pytest.mark.parametrize(
    "value",
    [
        "docker login -u deploy -p " + "open" + "sesame42 registry.example.com",
        "podman login --password=" + "open" + "sesame42 quay.io",
        "somecli --password " + "open" + "sesame42",
    ],
)
def test_login_passwords_in_aliases_are_left_out(value):
    from hai_sh.context import _is_sensitive_command

    assert _is_sensitive_command(value)
    assert get_shell_aliases(f"alias dl='{value}'\n") == {}


@pytest.mark.unit
@pytest.mark.parametrize("value", ["mkdir -p build", "ssh -p 2222 host", "cp -p a b"])
def test_other_dash_p_flags_are_fine(value):
    from hai_sh.context import _is_sensitive_command

    assert not _is_sensitive_command(value)


@pytest.mark.unit
def test_multi_line_alias_value_is_kept():
    raw = "alias two='echo one\necho two'\nalias ll='ls -l'\n"
    assert get_shell_aliases(raw) == {"two": "echo one\necho two", "ll": "ls -l"}


@pytest.mark.unit
def test_ssh_connection_is_not_a_default_session_variable(monkeypatch):
    monkeypatch.setenv("SSH_CONNECTION", "10.0.0.1 5000 10.0.0.2 22")
    assert "SSH_CONNECTION" not in get_session_env_vars()


@pytest.mark.unit
def test_commands_hai_runs_do_not_inherit_the_alias_list(monkeypatch):
    from hai_sh.executor import execute_command

    monkeypatch.setenv("HAI_SHELL_ALIASES", "alias x='secret stuff'")
    result = execute_command("env")
    assert "HAI_SHELL_ALIASES" not in result.stdout
    assert "HOME=" in result.stdout


@pytest.mark.unit
def test_redis_cli_passwords_are_sensitive():
    from hai_sh.context import _is_sensitive_command

    assert _is_sensitive_command("redis-cli -a " + "open" + "sesame42 ping")
    assert _is_sensitive_command("redis-cli --pass " + "open" + "sesame42 ping")
    assert not _is_sensitive_command("redis-cli ping")


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        'redis-cli "-a" ' + "open" + "sesame42 ping",
        "redis-cli '--pass' " + "open" + "sesame42 ping",
        'docker login -u me "-p" ' + "open" + "sesame42 r.io",
    ],
)
def test_quoted_password_flags_are_seen(command):
    from hai_sh.context import _is_sensitive_command

    assert _is_sensitive_command(command)


@pytest.mark.unit
@pytest.mark.parametrize("scheme", ["redis", "amqp", "mysql", "ftp", "rediss"])
def test_credentials_in_any_url_are_redacted(monkeypatch, scheme):
    secret = "open" + "sesame42"
    monkeypatch.setenv("MY_URL", f"{scheme}://default:{secret}@cache:6379/0")
    found = get_session_env_vars(include=["MY_URL"])
    assert secret not in found.get("MY_URL", "")


@pytest.mark.unit
def test_https_url_password_with_a_colon_is_redacted(monkeypatch):
    secret = "open:" + "sesame42"
    monkeypatch.setenv("DOCKER_HOST", f"https://me:{secret}@docker.example.com")
    assert "sesame42" not in get_session_env_vars().get("DOCKER_HOST", "")


@pytest.mark.unit
@pytest.mark.parametrize("sep", [";", "&&", "|", "&"])
def test_redis_cli_after_a_separator_is_seen(sep):
    from hai_sh.context import _is_sensitive_command

    assert _is_sensitive_command(f"cd /tmp{sep}redis-cli -a " + "open" + "sesame42 ping")
