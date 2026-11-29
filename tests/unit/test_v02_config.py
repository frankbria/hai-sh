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
def test_an_out_of_range_value_is_reported_and_replaced_by_the_default():
    config = {"context": {"history_length": 1000, "max_context_tokens": 4000}, "memory": {}}
    warnings = check_context_and_memory(config)
    assert len(warnings) == 1
    assert "context.history_length" in warnings[0] and "1000" in warnings[0]
    assert config["context"]["history_length"] == 10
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
    assert config["context"] == {}


@pytest.mark.unit
def test_new_config_template_has_the_v02_sections():
    template = yaml.safe_load(get_default_config())
    for key in ("max_context_tokens", "context_relevance_threshold", "include_file_listing",
                "include_session_memory", "include_directory_memory"):
        assert key in template["context"], key
    for key in ("enabled", "session_max_interactions", "session_timeout_minutes"):
        assert key in template["memory"], key
    assert check_context_and_memory({"context": template["context"], "memory": template["memory"]}) == []
