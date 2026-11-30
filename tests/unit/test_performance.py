"""Performance budgets for v0.2 (#56): startup, context collection, memory."""

import os
import subprocess
import sys
import time

import pytest

HEAVY = ("openai", "anthropic", "pydantic", "rich", "requests", "textual")


@pytest.mark.unit
def test_starting_hai_loads_no_heavy_library():
    """`hai --version` (and any run on Ollama) must not import the cloud SDKs,
    pydantic, rich or requests: together they took ~0.8 s."""
    code = (
        "import sys, hai_sh.__main__\n"
        f"print(','.join(m for m in {HEAVY!r} if m in sys.modules))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


@pytest.mark.unit
def test_hai_version_starts_quickly():
    env = dict(os.environ, NO_COLOR="1")
    best = 1e9
    for _ in range(3):
        start = time.perf_counter()
        subprocess.run([sys.executable, "-m", "hai_sh", "--version"], capture_output=True, env=env, check=True)
        best = min(best, time.perf_counter() - start)
    # ~0.09 s on a laptop (it was ~0.9 s); generous for slow CI machines
    assert best < 0.5


@pytest.mark.unit
def test_lazy_names_still_import():
    import hai_sh
    from hai_sh.providers import AnthropicProvider, OpenAIProvider, get_registry

    assert hai_sh.OpenAIProvider is OpenAIProvider
    assert AnthropicProvider.__name__ == "AnthropicProvider"
    assert {"openai", "anthropic", "ollama"} <= set(get_registry().list())
    assert all(hasattr(hai_sh, name) for name in hai_sh.__all__)


@pytest.mark.unit
def test_context_collection_is_under_100ms(sample_git_repo, monkeypatch):
    from hai_sh.prompt import collect_context

    monkeypatch.chdir(sample_git_repo)
    for i in range(100):
        (sample_git_repo / f"f{i}.txt").write_text("x")
    config = {"context": {"include_file_listing": True, "context_relevance_threshold": 0.0}}
    collect_context(config=config, query="what changed")
    best = 1e9
    for _ in range(3):
        start = time.perf_counter()
        collect_context(config=config, query="what changed")
        best = min(best, time.perf_counter() - start)
    assert best < 0.1


@pytest.mark.unit
def test_memory_operations_are_under_20ms(tmp_path, monkeypatch):
    from hai_sh.memory import MemoryManager

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    warm = MemoryManager()
    warm.load_all()
    warm.update_memory("q", "ls", "out", True)
    warm.save_all()
    # Up to 20 passes, stopping at the first one under budget: these take
    # ~1 ms locally, but stalled macOS runners have taken 20.3-20.4 ms on
    # every pass of a best-of-three and a best-of-five. A real slowdown
    # makes every pass slow.
    best = 1e9
    for i in range(20):
        start = time.perf_counter()
        manager = MemoryManager()
        manager.load_all()
        manager.update_memory("list files", f"ls -la {i}", "a\nb", True)
        manager.save_all()
        best = min(best, time.perf_counter() - start)
        if best < 0.02:
            break
    assert best < 0.02


@pytest.mark.unit
def test_a_failed_lazy_import_keeps_the_registration():
    from hai_sh.providers.registry import ProviderRegistry

    registry = ProviderRegistry()
    registry.register_lazy("broken", "hai_sh.does_not_exist", "Nope")
    with pytest.raises(ImportError):
        registry.get("broken")
    assert registry.is_registered("broken")


@pytest.mark.unit
def test_a_lazy_class_must_be_a_provider():
    from hai_sh.providers.registry import ProviderRegistry

    registry = ProviderRegistry()
    registry.register_lazy("notprovider", "hai_sh.redaction", "redact_sensitive_output")
    with pytest.raises(ValueError, match="BaseLLMProvider"):
        registry.get("notprovider")
