"""The autouse fixture that drops an inherited ANTHROPIC_BASE_URL must keep it
for opted-in live integration tests: those call the real API with the
developer's key, and dropping their gateway would send that key and the
prompt to Anthropic's public API instead."""

import pytest

from tests.conftest import keeps_inherited_anthropic_base_url


@pytest.mark.unit
@pytest.mark.parametrize(
    "markers, opted_in, keeps",
    [
        ({"integration", "anthropic"}, True, True),
        ({"integration"}, True, True),
        ({"integration", "anthropic"}, False, False),
        ({"unit"}, True, False),
        (set(), True, False),
    ],
)
def test_keeps_inherited_base_url_only_for_opted_in_live_tests(markers, opted_in, keeps):
    assert keeps_inherited_anthropic_base_url(markers, opted_in) is keeps
