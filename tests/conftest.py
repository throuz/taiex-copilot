from copy import deepcopy

import pytest

from taiex_copilot.settings import load_defaults, settings_from_dict


@pytest.fixture
def settings():
    values = deepcopy(load_defaults())
    values["day_volume_threshold"] = 100
    values["night_volume_threshold"] = 100
    values["day_price_threshold"] = 40
    values["night_price_threshold"] = 40
    values["cooldown_seconds"] = 180
    return settings_from_dict(values)

