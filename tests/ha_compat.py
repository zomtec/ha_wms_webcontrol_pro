"""Run pytest-homeassistant-custom-component 0.13.375 on Home Assistant 2026.12.

The test package has no release for 2026.12 yet. This plugin is loaded with -p
before the test package and makes two of its assumptions true again:

- Home Assistant 2026.12 replaces httpx with httpx2 when it is imported first,
  the test package imports httpx earlier through respx.
- `_clear_logger_overwrites` moved to `homeassistant.components.logger.helpers`.

Remove this module and the -p option in pytest.ini once a test package for
Home Assistant 2026.12 is released.
"""

import homeassistant.const  # noqa: F401
from homeassistant.components import logger
from homeassistant.components.logger import helpers

logger._clear_logger_overwrites = helpers._clear_logger_overwrites
