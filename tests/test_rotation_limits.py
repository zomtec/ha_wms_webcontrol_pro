"""Tests of the slat rotation limits that come from the web interface of the hub."""

import asyncio

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wms_webcontrol_pro.const import (
    CONF_WEB_INTERFACE_FALLBACK,
    DOMAIN,
)
from pywmswebcontrolpro.const import WMS_WebControl_pro_API_actionDescription
from pywmswebcontrolpro.webcontrol import WebControlPro

from .conftest import ENTRY_ID
from .helpers import setup_config_entry

ROTATE_DEST_ID = 34850

pytestmark = pytest.mark.parametrize(
    "gateway",
    [("config_prod_slat_rotate.json", "status_prod_slat_rotate.json")],
    indirect=True,
)


async def _set_option(
    hass: HomeAssistant, entry: MockConfigEntry, enabled: bool
) -> None:
    """Change the option like its dialog, which reloads the entry."""
    hass.config_entries.async_update_entry(
        entry, options={CONF_WEB_INTERFACE_FALLBACK: enabled}
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("gateway")
async def test_rotation_limits_have_no_entities_with_the_web_interface(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """The library reads the limits then, without the option they can be set."""

    def limit_entities() -> set[tuple[str, str]]:
        return {
            (entity.domain, entity.unique_id.removeprefix(f"{ROTATE_DEST_ID}-"))
            for entity in er.async_entries_for_config_entry(entity_registry, ENTRY_ID)
            if entity.unique_id.startswith(f"{ROTATE_DEST_ID}-rotation-")
        }

    expected = {
        ("number", "rotation-min"),
        ("number", "rotation-max"),
        ("button", "rotation-reset"),
    }
    assert await setup_config_entry(hass, mock_config_entry)
    assert limit_entities() == expected

    await _set_option(hass, mock_config_entry, True)
    assert limit_entities() == set()

    await _set_option(hass, mock_config_entry, False)
    assert limit_entities() == expected


@pytest.mark.usefixtures("gateway")
async def test_tilt_follows_the_limits_that_were_read(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cover shows them without waiting for the next status."""
    read = asyncio.Event()

    async def prepare(hub: WebControlPro) -> bool:
        await read.wait()
        await (
            hub.dests[ROTATE_DEST_ID]
            .action(WMS_WebControl_pro_API_actionDescription.SlatRotate)
            .set_rotation_range(minimum=-60, maximum=80)
        )
        return True

    monkeypatch.setattr(WebControlPro, "prepare_web_interface", prepare)
    assert await setup_config_entry(hass, mock_config_entry, startup_polls=False)
    cover = er.async_get(hass).async_get_entity_id("cover", DOMAIN, str(ROTATE_DEST_ID))
    assert cover is not None
    before = hass.states.get(cover)

    read.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    after = hass.states.get(cover)
    assert before is not None
    assert after is not None
    assert before.attributes["tilt_start_angle"] == 75
    assert after.attributes["tilt_start_angle"] == 80
