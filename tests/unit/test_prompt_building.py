"""Prompt building: context appears once, in the system prompt (#53)."""

import pytest

from hai_sh.prompt import build_system_prompt, collect_context
from hai_sh.providers.anthropic import AnthropicProvider
from hai_sh.providers.ollama import OllamaProvider
from hai_sh.providers.openai import OpenAIProvider

CONTEXT = {
    "cwd": "/home/u/proj",
    "git": {"is_repo": True, "formatted": "Git Repository: Yes\nBranch: main (abc1234)"},
    "env": {"formatted": "User: u\nShell: /bin/bash"},
}


@pytest.mark.unit
def test_ollama_prompt_has_the_context_once():
    provider = OllamaProvider({"format": None})
    system_prompt = build_system_prompt(CONTEXT)

    payload = provider.build_payload("list files", CONTEXT, system_prompt)

    assert payload["prompt"].count("Current directory: /home/u/proj") == 1
    assert "Git branch: unknown" not in payload["prompt"]
    assert payload["prompt"].endswith("list files")


@pytest.mark.unit
def test_ollama_system_field_prompt_is_just_the_request():
    provider = OllamaProvider({"format": None, "system_field": True})
    payload = provider.build_payload("list files", CONTEXT, build_system_prompt(CONTEXT))
    assert payload["prompt"] == "list files"
    assert payload["system"].count("Current directory: /home/u/proj") == 1


@pytest.mark.unit
def test_ollama_without_system_prompt_still_gets_context():
    provider = OllamaProvider({"format": None})
    payload = provider.build_payload("list files", {"cwd": "/tmp"}, None)
    assert payload["prompt"] == "Current directory: /tmp\n\nlist files"


class _Capture:
    """Stands in for an SDK client and records the request."""

    def __init__(self, reply):
        self.kwargs = None
        self.reply = reply

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.reply


@pytest.mark.unit
def test_openai_system_message_has_the_context_once():
    from types import SimpleNamespace

    provider = OpenAIProvider({"api_key": "sk-test-key-1234567890", "model": "gpt-4o-mini"})
    reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))])
    capture = _Capture(reply)
    provider.client = SimpleNamespace(chat=SimpleNamespace(completions=capture))

    provider.generate("list files", CONTEXT, build_system_prompt(CONTEXT))

    system = capture.kwargs["messages"][0]["content"]
    assert system.count("Current directory: /home/u/proj") == 1
    assert "Git branch: unknown" not in system


@pytest.mark.unit
def test_anthropic_system_message_has_the_context_once():
    from types import SimpleNamespace

    provider = AnthropicProvider({"api_key": "sk-ant-test-key-1234567890"})
    capture = _Capture(
        SimpleNamespace(content=[SimpleNamespace(type="text", text="{}")])
    )
    provider.client = SimpleNamespace(messages=capture)

    provider.generate("list files", CONTEXT, build_system_prompt(CONTEXT))

    assert capture.kwargs["system"].count("Current directory: /home/u/proj") == 1
    assert "Git branch: unknown" not in capture.kwargs["system"]


@pytest.mark.unit
def test_a_failing_memory_source_does_not_break_context(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    class BrokenSession:
        def format_for_context(self):
            raise OSError("disk gone")

    class Manager:
        session = BrokenSession()
        directory = BrokenSession()

    config = {"context": {"include_session_memory": True, "include_directory_memory": True,
                          "include_git_state": False, "include_history": False}}
    context = collect_context(config=config, query="list files", memory_manager=Manager())

    assert context["cwd"] == str(tmp_path)
