"""Tests for the status request after a command of any platform."""

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.cover import (
    ATTR_CURRENT_POSITION,
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    DOMAIN as COVER_DOMAIN,
    SERVICE_OPEN_COVER,
    SERVICE_SET_COVER_POSITION,
    SERVICE_SET_COVER_TILT_POSITION,
    SERVICE_STOP_COVER,
    CoverState,
)
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.light.const import ATTR_BRIGHTNESS
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.components.scene import DOMAIN as SCENE_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.wms_webcontrol_pro.const import DOMAIN
from pywmswebcontrolpro.const import (
    WMS_WebControl_pro_API_actionDescription as ACTION_DESC,
)
from pywmswebcontrolpro.scene import SETTLE_AFTER_SCENE
from pywmswebcontrolpro.settings import TravelDirection
from pywmswebcontrolpro.switching import SETTLE_AFTER_SWITCH
from pywmswebcontrolpro.travel import TravelSettings

from .conftest import FakeGateway
from .helpers import fire_regular_polls, setup_config_entry, unload_config_entry

ROLLER_ID = 18894
SLAT_ID = 413716
AWNING_ID = 58717
LIGHT_ID = 97358
DIMMER_ID = 97358
SWITCH_ID = 499120
SCENE_ID = 687471

ROLLER_SETUP = ("config_prod_roller_shutter.json", "status_prod_roller_shutter.json")
SLAT_SETUP = ("config_prod_slat_rotate.json", "status_prod_slat_rotate.json")
AWNING_SETUP = ("config_prod_awning_valance.json", "status_prod_valance.json")
LIGHT_SETUP = ("config_prod_light_switch.json", "status_prod_light_switch.json")
DIMMER_SETUP = ("config_prod_awning_dimmer.json", "status_prod_dimmer.json")
SWITCH_SETUP = ("config_prod_load_switch.json", "status_prod_load_switch.json")

SETTINGS = TravelSettings()


@dataclass(frozen=True)
class Command:
    """An action of an entity and the status requests that check it."""

    setup: tuple[str, str]
    domain: str
    unique_id: str
    service: str
    delay: float
    checked: list[int]
    data: dict[str, Any] = field(default_factory=dict)
    removed_action: ACTION_DESC | None = None


COMMANDS = {
    "cover_open": Command(
        ROLLER_SETUP,
        COVER_DOMAIN,
        str(ROLLER_ID),
        SERVICE_OPEN_COVER,
        SETTINGS.settle_unknown_travel,
        [ROLLER_ID],
    ),
    "cover_stop": Command(
        ROLLER_SETUP,
        COVER_DOMAIN,
        str(ROLLER_ID),
        SERVICE_STOP_COVER,
        SETTINGS.settle_after_stop,
        [ROLLER_ID],
    ),
    "cover_tilt": Command(
        SLAT_SETUP,
        COVER_DOMAIN,
        str(SLAT_ID),
        SERVICE_SET_COVER_TILT_POSITION,
        SETTINGS.settle_rotation,
        [SLAT_ID],
        {ATTR_TILT_POSITION: 30},
    ),
    "awning_open": Command(
        AWNING_SETUP,
        COVER_DOMAIN,
        str(AWNING_ID),
        SERVICE_OPEN_COVER,
        SETTINGS.settle_unknown_travel,
        [AWNING_ID],
    ),
    "valance_open": Command(
        AWNING_SETUP,
        COVER_DOMAIN,
        f"{AWNING_ID}-valance",
        SERVICE_OPEN_COVER,
        SETTINGS.settle_unknown_travel,
        [AWNING_ID],
    ),
    "light_on": Command(
        LIGHT_SETUP,
        LIGHT_DOMAIN,
        str(LIGHT_ID),
        SERVICE_TURN_ON,
        SETTLE_AFTER_SWITCH,
        [LIGHT_ID],
    ),
    "dimmer_brightness": Command(
        DIMMER_SETUP,
        LIGHT_DOMAIN,
        str(DIMMER_ID),
        SERVICE_TURN_ON,
        SETTLE_AFTER_SWITCH,
        [DIMMER_ID],
        {ATTR_BRIGHTNESS: 128},
    ),
    "switch_off": Command(
        SWITCH_SETUP,
        SWITCH_DOMAIN,
        str(SWITCH_ID),
        SERVICE_TURN_OFF,
        SETTLE_AFTER_SWITCH,
        [SWITCH_ID],
    ),
    "raw_rotation": Command(
        SLAT_SETUP,
        NUMBER_DOMAIN,
        f"{SLAT_ID}-rotation-raw",
        SERVICE_SET_VALUE,
        SETTINGS.settle_rotation,
        [SLAT_ID],
        {ATTR_VALUE: 20},
    ),
    "rotation_without_drive": Command(
        SLAT_SETUP,
        NUMBER_DOMAIN,
        f"{SLAT_ID}-rotation",
        SERVICE_SET_VALUE,
        SETTINGS.settle_rotation,
        [SLAT_ID],
        {ATTR_VALUE: 20},
        ACTION_DESC.SlatDrive,
    ),
    "identify": Command(
        SLAT_SETUP,
        BUTTON_DOMAIN,
        str(SLAT_ID),
        SERVICE_PRESS,
        SETTLE_AFTER_SWITCH,
        [SLAT_ID],
    ),
    "scene": Command(
        DIMMER_SETUP,
        SCENE_DOMAIN,
        str(SCENE_ID),
        SERVICE_TURN_ON,
        SETTLE_AFTER_SCENE,
        [58717, DIMMER_ID],
    ),
}
PARAMETRIZE_COMMANDS = pytest.mark.parametrize(
    ("command", "gateway"),
    [pytest.param(c, c.setup, id=name) for name, c in COMMANDS.items()],
    indirect=["gateway"],
)


async def _setup(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    gateway: FakeGateway,
    command: Command,
) -> str:
    """Set up the hub and return the entity of the command."""
    for dest in gateway.config["destinations"]:
        dest["actions"] = [
            a
            for a in dest["actions"]
            if a["actionDescription"] != command.removed_action
        ]
    assert await setup_config_entry(hass, config_entry)
    entity_id = er.async_get(hass).async_get_entity_id(
        command.domain, DOMAIN, command.unique_id
    )
    assert entity_id is not None
    gateway.commands.clear()
    return entity_id


async def _call(hass: HomeAssistant, command: Command, entity_id: str) -> None:
    """Call the action of a command."""
    await hass.services.async_call(
        command.domain,
        command.service,
        {ATTR_ENTITY_ID: entity_id, **command.data},
        blocking=True,
    )


async def _cancel_during_request(
    hass: HomeAssistant, gateway: FakeGateway, command: Command, entity_id: str
) -> None:
    """Cancel an action while the hub has its request."""
    gateway.action_delay = 0.05
    task = hass.async_create_task(_call(hass, command, entity_id))
    await gateway.action_requested.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def _requests_after(
    hass: HomeAssistant, gateway: FakeGateway, seconds: float
) -> list[int]:
    """Let time pass and return the destinations asked for their status."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)
    return sorted(c["destinations"][0] for c in gateway.commands_named("getStatus"))


@PARAMETRIZE_COMMANDS
@pytest.mark.parametrize(
    ("answer", "unanswered", "translation_key"),
    [
        pytest.param({"errors": [0x50005]}, (), "command_rejected", id="rejected"),
        pytest.param(
            {"status": 0}, ("action", "sceneActions"), "command_failed", id="timeout"
        ),
    ],
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_failed_command_is_checked(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    command: Command,
    answer: dict[str, object],
    unanswered: tuple[str, ...],
    translation_key: str,
) -> None:
    """The hub may have run a command that failed, so the status is asked."""
    entity_id = await _setup(hass, mock_config_entry, gateway, command)
    gateway.action_response = answer
    gateway.stop_answering(*unanswered)

    with pytest.raises(HomeAssistantError) as error:
        await _call(hass, command, entity_id)

    assert error.value.translation_key == translation_key
    assert await _requests_after(hass, gateway, command.delay - 1) == []
    assert await _requests_after(hass, gateway, command.delay + 1) == command.checked


@PARAMETRIZE_COMMANDS
@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_cancelled_command_is_checked(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    command: Command,
) -> None:
    """A cancelled action still plans the status request.

    The library finished the command, so slats that turn are asked right after.
    """
    entity_id = await _setup(hass, mock_config_entry, gateway, command)

    await _cancel_during_request(hass, gateway, command, entity_id)

    assert await _requests_after(hass, gateway, 1) == []
    assert await _requests_after(hass, gateway, command.delay + 1) == command.checked


@PARAMETRIZE_COMMANDS
@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_command_that_ends_after_the_unload_is_not_checked(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    command: Command,
) -> None:
    """No request goes to the hub after the entry is unloaded."""
    entity_id = await _setup(hass, mock_config_entry, gateway, command)
    gateway.action_delay = 0.05
    task = hass.async_create_task(_call(hass, command, entity_id))
    await gateway.action_requested.wait()

    assert await unload_config_entry(hass, mock_config_entry)
    await task

    assert await _requests_after(hass, gateway, command.delay + 1) == []


async def _with_travel_times(config_entry: MockConfigEntry, dest_id: int) -> None:
    """Set 20 seconds for a full drive of the slat or roller drive."""
    dest = config_entry.runtime_data.hub.dests[dest_id]
    for drive in dest.covers.values():
        for direction in TravelDirection:
            await drive.drive.set_travel_time(direction, 20)


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_cancelled_drive_is_shown_and_checked_at_its_end(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The library finishes a sent command, so the cover shows the drive."""
    command = COMMANDS["cover_open"]
    entity_id = await _setup(hass, mock_config_entry, gateway, command)
    await _with_travel_times(mock_config_entry, ROLLER_ID)
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_SET_COVER_POSITION,
        {ATTR_ENTITY_ID: entity_id, ATTR_POSITION: 50},
        blocking=True,
    )
    gateway.action_requested.clear()

    await _cancel_during_request(hass, gateway, command, entity_id)

    cover = hass.states.get(entity_id)
    assert cover.state == CoverState.OPENING
    assert cover.attributes[ATTR_CURRENT_POSITION] < 100
    assert await _requests_after(hass, gateway, 15) == []
    assert await _requests_after(hass, gateway, 23) == [ROLLER_ID]


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_failed_command_during_a_drive_keeps_the_check_at_its_end(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A rejected stop leaves the drive running, so it is checked afterwards."""
    command = COMMANDS["cover_stop"]
    entity_id = await _setup(hass, mock_config_entry, gateway, command)
    await _with_travel_times(mock_config_entry, ROLLER_ID)
    await _call(hass, COMMANDS["cover_open"], entity_id)
    gateway.action_response = {"errors": [0x50005]}

    with pytest.raises(HomeAssistantError):
        await _call(hass, command, entity_id)

    assert await _requests_after(hass, gateway, 15) == []
    assert await _requests_after(hass, gateway, 23) == [ROLLER_ID]


@pytest.mark.parametrize("gateway", [LIGHT_SETUP], indirect=True)
async def test_cancelled_light_shows_the_new_state(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The state that the library took over is written."""
    command = COMMANDS["light_on"]
    entity_id = await _setup(hass, mock_config_entry, gateway, command)

    await _cancel_during_request(hass, gateway, command, entity_id)

    assert hass.states.get(entity_id).state == STATE_ON


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_drive_of_a_disabled_cover_ends(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    entity_registry: er.EntityRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a cover entity the regular requests still end the drive."""
    now = [1000.0]
    for module in ("pywmswebcontrolpro.cover", f"custom_components.{DOMAIN}.entity"):
        monkeypatch.setattr(f"{module}.monotonic", lambda: now[0])
    mock_config_entry.add_to_hass(hass)
    entity_registry.async_get_or_create(
        COVER_DOMAIN,
        DOMAIN,
        str(ROLLER_ID),
        config_entry=mock_config_entry,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    assert await setup_config_entry(hass, mock_config_entry)
    await _with_travel_times(mock_config_entry, ROLLER_ID)
    hub = mock_config_entry.runtime_data.hub
    await hub.dests[ROLLER_ID].cover(ACTION_DESC.RollerShutterBlindDrive).open()
    gateway.commands.clear()
    now[0] += 30

    await fire_regular_polls(hass, mock_config_entry, 2)

    assert [c["destinations"] for c in gateway.commands_named("getStatus")] == [
        [ROLLER_ID]
    ]
