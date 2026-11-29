"""v0.2 settings: defaults match the schema, bad values are reported (#52)."""

import yaml
import pytest

from hai_sh.config import DEFAULT_CONFIG, check_context_and_memory
from hai_sh.init import create_default_config as get_default_config
from hai_sh.schema import ContextConfig, MemoryConfig


@pytest.mark.unit
@pytest.mark.parametrize("section, model", [("context", ContextConfig), ("memory", MemoryConfig)])
def test_default_config_matches_the_schema(section, model):
    defaults = DEFAULT_CONFIG[section]
    for name, field in model.model_fields.items():
        assert name in defaults, f"{section}.{name} missing from DEFAULT_CONFIG"
        assert defaults[name] == field.get_default(call_default_factory=True), f"{section}.{name}"
    assert set(defaults) <= set(model.model_fields), "DEFAULT_CONFIG has keys the schema doesn't"


@pytest.mark.unit
def test_valid_settings_give_no_warnings():
    config = {"context": dict(DEFAULT_CONFIG["context"]), "memory": dict(DEFAULT_CONFIG["memory"])}
    assert check_context_and_memory(config) == []


@pytest.mark.unit
def test_an_out_of_range_value_is_reported_and_set_to_the_bound():
    config = {"context": {"history_length": 1000, "max_context_tokens": 4000}, "memory": {}}
    warnings = check_context_and_memory(config)
    assert len(warnings) == 1
    assert "context.history_length is not valid" in warnings[0]
    assert config["context"]["history_length"] == 100
    assert config["context"]["max_context_tokens"] == 4000


@pytest.mark.unit
def test_a_wrong_type_is_reported():
    config = {"context": {}, "memory": {"session_max_interactions": "lots"}}
    warnings = check_context_and_memory(config)
    assert any("memory.session_max_interactions" in w for w in warnings)
    assert config["memory"]["session_max_interactions"] == 10


@pytest.mark.unit
def test_unknown_keys_are_reported_but_kept():
    config = {"context": {"histroy_length": 5}, "memory": {"session_size": 4}}
    warnings = check_context_and_memory(config)
    assert any("context.histroy_length" in w and "unknown" in w for w in warnings)
    # session_size is an older name hai still reads
    assert not any("session_size" in w for w in warnings)
    assert config["context"]["histroy_length"] == 5


@pytest.mark.unit
def test_a_section_that_is_not_a_mapping_is_reported():
    config = {"context": ["oops"], "memory": {}}
    warnings = check_context_and_memory(config)
    assert any("context" in w and "mapping" in w for w in warnings)
    assert config["context"]["include_file_listing"] is True


@pytest.mark.unit
def test_new_config_template_has_the_v02_sections():
    template = yaml.safe_load(get_default_config())
    for key in ("max_context_tokens", "context_relevance_threshold", "include_file_listing",
                "include_session_memory", "include_directory_memory"):
        assert key in template["context"], key
    for key in ("enabled", "session_max_interactions", "session_timeout_minutes"):
        assert key in template["memory"], key
    assert check_context_and_memory({"context": template["context"], "memory": template["memory"]}) == []


@pytest.mark.unit
def test_warning_never_prints_the_value():
    secret = "sk-" + "z" * 40
    config = {"context": {"history_length": secret}, "memory": {}}
    warnings = check_context_and_memory(config)
    assert warnings and secret not in " ".join(warnings)


@pytest.mark.unit
def test_coercible_values_are_converted():
    config = {"context": {"context_relevance_threshold": "0.3", "history_length": "5"}, "memory": {}}
    assert check_context_and_memory(config) == []
    assert config["context"]["context_relevance_threshold"] == 0.3
    assert config["context"]["history_length"] == 5


@pytest.mark.unit
def test_null_section_becomes_the_defaults():
    config = {"context": None, "memory": None}
    assert check_context_and_memory(config) == []
    assert config["memory"]["enabled"] is True
    assert config["context"]["include_file_listing"] is True


@pytest.mark.unit
def test_malformed_section_is_replaced_by_schema_defaults():
    config = {"context": ["oops"], "memory": {}}
    check_context_and_memory(config)
    assert config["context"] == ContextConfig().model_dump()


@pytest.mark.unit
@pytest.mark.parametrize(
    "section, key, value, expected",
    [
        ("context", "max_context_tokens", 0, 500),
        ("context", "history_length", 1000, 100),
        ("memory", "session_max_interactions", 101, 100),
        ("context", "context_relevance_threshold", -1, 0.0),
    ],
)
def test_out_of_range_numbers_go_to_the_nearest_bound(section, key, value, expected):
    config = {"context": {}, "memory": {}}
    config[section][key] = value
    warnings = check_context_and_memory(config)
    assert config[section][key] == expected
    assert warnings and f"using {expected!r}" in warnings[0]


@pytest.mark.unit
def test_app_mode_repairs_settings_too():
    import io
    from unittest.mock import patch

    from hai_sh.__main__ import main

    config = {"provider": "ollama", "providers": {"ollama": {"model": "gemma4:e2b"}},
              "context": {"history_length": 1000}}
    seen = {}

    def fake_app(validated, query):
        seen["history_length"] = validated.context.history_length
        return 0

    with patch("sys.argv", ["hai", "--app-mode", "hello"]):
        with patch("hai_sh.__main__.init_hai_directory", return_value=(True, None)):
            with patch("hai_sh.__main__.load_config", return_value=config):
                with patch("hai_sh.__main__.run_app_mode", side_effect=fake_app):
                    with patch("sys.stderr", new_callable=io.StringIO):
                        assert main() == 0
    assert seen["history_length"] == 100
