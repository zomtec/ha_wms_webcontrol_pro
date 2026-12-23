"""Tests for the covers of the WMS WebControl pro integration."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components.cover import (
    ATTR_CURRENT_POSITION,
    ATTR_CURRENT_TILT_POSITION,
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    DOMAIN as COVER_DOMAIN,
    SERVICE_CLOSE_COVER,
    SERVICE_CLOSE_COVER_TILT,
    SERVICE_OPEN_COVER,
    SERVICE_OPEN_COVER_TILT,
    SERVICE_SET_COVER_POSITION,
    SERVICE_SET_COVER_TILT_POSITION,
    SERVICE_STOP_COVER,
    SERVICE_STOP_COVER_TILT,
    SERVICE_TOGGLE_COVER_TILT,
    CoverEntityCapabilityAttribute,
    CoverEntityFeature,
)
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, Platform
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.state import async_reproduce_state
from homeassistant.helpers.storage import STORAGE_DIR
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    snapshot_platform,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.wms_webcontrol_pro.const import (
    ATTR_POSITION_SOURCE,
    DOMAIN,
    SERVICE_SET_COVER_POSITION_AND_TILT,
)
from pywmswebcontrolpro.const import (
    WMS_WebControl_pro_API_actionDescription as ACTION_DESC,
    WMS_WebControl_pro_API_actionType,
)
from pywmswebcontrolpro.destination import FOLLOW_UP_DELAY, Destination
from pywmswebcontrolpro.settings import TravelDirection

from .conftest import COMMAND_URL, FakeGateway
from .helpers import setup_config_entry

ROLLER = "cover.wohnbereich_wohnebene_alle"
ROLLER_ID = 18894
SLAT = "cover.zonwering_begane_grond_keuken_alle"
SLAT_ID = 413716
AWNING = "cover.raum_0_markise"
VALANCE = "cover.raum_0_markise_valance"
AWNING_ID = 58717

ROLLER_SETUP = ("config_prod_roller_shutter.json", "status_prod_roller_shutter.json")
SLAT_SETUP = ("config_prod_slat_rotate.json", "status_prod_slat_rotate.json")
AWNING_SETUP = ("config_prod_awning_valance.json", "status_prod_valance.json")
SLAT_DRIVE_SETUP = ("config_prod_slat_drive.json", "status_prod_slat_drive.json")


class FakeClock:
    """Replace the monotonic clock used by the covers."""

    def __init__(self) -> None:
        """Start at a fixed time."""
        self.now = 1000.0

    def __call__(self) -> float:
        """Return the current time."""
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Control the time of the calculated drives."""
    fake = FakeClock()
    monkeypatch.setattr("pywmswebcontrolpro.cover.monotonic", fake)
    return fake


def _drive_commands(gateway: FakeGateway) -> list[dict[str, Any]]:
    """Return the action requests sent to the hub."""
    return [c for c in gateway.commands if c["command"] == "action"]


def _parameters(command: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the parameters of every action of a request."""
    return [a["parameters"] for a in command["actions"]]


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data: Any) -> None:
    """Call a cover service and wait for the state."""
    await hass.services.async_call(
        COVER_DOMAIN, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


@pytest.mark.parametrize(
    ("gateway", "entity_id", "state", "position"),
    [
        (ROLLER_SETUP, ROLLER, "closed", 0),
        (AWNING_SETUP, AWNING, "open", 100),
        (AWNING_SETUP, VALANCE, "closed", 0),
        (SLAT_SETUP, SLAT, "closed", 0),
    ],
    indirect=["gateway"],
)
@pytest.mark.usefixtures("gateway")
async def test_cover_shows_the_measured_position(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_id: str,
    state: str,
    position: int,
) -> None:
    """The setup poll fills the position, the source is the measurement."""
    assert await setup_config_entry(hass, mock_config_entry)

    cover = hass.states.get(entity_id)

    assert cover is not None
    assert cover.state == state
    assert cover.attributes[ATTR_CURRENT_POSITION] == position
    assert cover.attributes[ATTR_POSITION_SOURCE] == "measured"


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_awning_and_valance_are_separate_covers(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Both covers of one destination keep their own unique id."""
    assert await setup_config_entry(hass, mock_config_entry)

    registry = er.async_get(hass)

    assert registry.async_get(AWNING).unique_id == str(AWNING_ID)
    assert registry.async_get(VALANCE).unique_id == f"{AWNING_ID}-valance"


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_slat_cover_shows_the_measured_tilt(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The rotation of the setup poll becomes the tilt position."""
    assert await setup_config_entry(hass, mock_config_entry)

    cover = hass.states.get(SLAT)

    assert cover is not None
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 50


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_status_without_position_updates_the_tilt(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A status with the rotation only changes the tilt and keeps the position."""
    assert await setup_config_entry(hass, mock_config_entry)
    before = hass.states.get(SLAT)
    assert before is not None
    data = mock_config_entry.runtime_data
    tilt_action = data.hub.dests[SLAT_ID].action(ACTION_DESC.SlatRotate)
    gateway.queue_status(
        SLAT_ID,
        {
            "details": [
                {
                    "destinationId": SLAT_ID,
                    "data": {
                        "productData": [
                            {"actionId": tilt_action.id, "value": {"rotation": -75}}
                        ]
                    },
                }
            ]
        },
    )

    await data.coordinator.async_refresh_destination(SLAT_ID)
    await hass.async_block_till_done()

    cover = hass.states.get(SLAT)
    assert cover is not None
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 100
    assert (
        cover.attributes[ATTR_CURRENT_POSITION]
        == before.attributes[ATTR_CURRENT_POSITION]
    )


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_measured_position_is_stored_at_once(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A status after the setup is in the stored state without a further request."""
    assert await setup_config_entry(hass, mock_config_entry)
    data = mock_config_entry.runtime_data
    drive = data.hub.dests[ROLLER_ID].action(ACTION_DESC.RollerShutterBlindDrive)
    gateway.queue_status(
        ROLLER_ID,
        {
            "details": [
                {
                    "destinationId": ROLLER_ID,
                    "data": {
                        "productData": [
                            {"actionId": drive.id, "value": {"percentage": 40}}
                        ]
                    },
                }
            ]
        },
    )

    await data.coordinator.async_refresh_destination(ROLLER_ID)
    await hass.async_block_till_done()

    path = Path(
        hass.config.path(
            STORAGE_DIR,
            f"{DOMAIN}-{mock_config_entry.entry_id}",
            str(ROLLER_ID),
            "state.json",
        )
    )
    stored = json.loads(await hass.async_add_executor_job(path.read_text))
    assert stored["actions"][str(drive.id)]["percentage"] == 40


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("service", "data", "percentage"),
    [
        (SERVICE_OPEN_COVER, {}, 0),
        (SERVICE_CLOSE_COVER, {}, 100),
        (SERVICE_SET_COVER_POSITION, {ATTR_POSITION: 30}, 70),
    ],
)
async def test_drive_command_uses_the_wms_scale(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    service: str,
    data: dict[str, Any],
    percentage: int,
) -> None:
    """The hub scale is 0 open and 100 closed, Home Assistant is the reverse."""
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.commands.clear()

    await _call(hass, service, ROLLER, **data)

    (command,) = _drive_commands(gateway)
    assert command["actions"][0]["destinationId"] == ROLLER_ID
    assert _parameters(command) == [{"percentage": percentage}]


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_unknown_travel_time_jumps_to_the_target(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """Without travel times the target is shown at once and calculated."""
    assert await setup_config_entry(hass, mock_config_entry)

    await _call(hass, SERVICE_OPEN_COVER, ROLLER)

    cover = hass.states.get(ROLLER)
    assert cover is not None
    assert cover.state == "open"
    assert cover.attributes[ATTR_CURRENT_POSITION] == 100
    assert cover.attributes[ATTR_POSITION_SOURCE] == "calculated"


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_known_travel_time_interpolates_the_position(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """A drive with a travel time shows opening and moves the position."""
    assert await setup_config_entry(hass, mock_config_entry)
    dest = mock_config_entry.runtime_data.hub.dests[ROLLER_ID]
    await dest.action(ACTION_DESC.RollerShutterBlindDrive).set_travel_time(
        TravelDirection.OPEN, 20
    )

    await _call(hass, SERVICE_OPEN_COVER, ROLLER)
    assert hass.states.get(ROLLER).state == "opening"

    clock.now += 10
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ROLLER).attributes[ATTR_CURRENT_POSITION] == 50

    clock.now += 10
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=4))
    await hass.async_block_till_done(wait_background_tasks=True)
    cover = hass.states.get(ROLLER)
    assert cover.state == "open"
    assert cover.attributes[ATTR_CURRENT_POSITION] == 100


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_command_requests_the_state_afterwards(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The settle poll asks only the moved destination and shows the result."""
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.queue_status(
        ROLLER_ID,
        {
            "details": [
                {
                    "destinationId": ROLLER_ID,
                    "data": {
                        "productData": [{"actionId": 0, "value": {"percentage": 0}}]
                    },
                }
            ]
        },
    )
    await _call(hass, SERVICE_OPEN_COVER, ROLLER)
    gateway.commands.clear()

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=130))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert [c["destinations"] for c in gateway.commands_named("getStatus")] == [
        [ROLLER_ID]
    ]
    cover = hass.states.get(ROLLER)
    assert cover.attributes[ATTR_CURRENT_POSITION] == 100
    assert cover.attributes[ATTR_POSITION_SOURCE] == "measured"


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_stop_sends_the_stop_command_and_freezes_the_drive(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """Stop is a manual command of the destination and ends the calculation."""
    assert await setup_config_entry(hass, mock_config_entry)
    dest = mock_config_entry.runtime_data.hub.dests[ROLLER_ID]
    await dest.action(ACTION_DESC.RollerShutterBlindDrive).set_travel_time(
        TravelDirection.OPEN, 20
    )
    await _call(hass, SERVICE_OPEN_COVER, ROLLER)
    gateway.commands.clear()

    await _call(hass, SERVICE_STOP_COVER, ROLLER)

    (command,) = _drive_commands(gateway)
    assert command["actions"][0]["destinationId"] == ROLLER_ID
    assert not dest.cover(ACTION_DESC.RollerShutterBlindDrive).model.is_travelling


@pytest.mark.parametrize(
    ("gateway", "entity_id", "dest_id", "features"),
    [
        (
            ROLLER_SETUP,
            ROLLER,
            ROLLER_ID,
            CoverEntityFeature.OPEN
            | CoverEntityFeature.CLOSE
            | CoverEntityFeature.SET_POSITION,
        ),
        (
            SLAT_SETUP,
            SLAT,
            SLAT_ID,
            CoverEntityFeature.OPEN
            | CoverEntityFeature.CLOSE
            | CoverEntityFeature.SET_POSITION
            | CoverEntityFeature.OPEN_TILT
            | CoverEntityFeature.CLOSE_TILT
            | CoverEntityFeature.SET_TILT_POSITION,
        ),
    ],
    indirect=["gateway"],
)
async def test_cover_without_a_stop_command_offers_no_stop(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    entity_id: str,
    dest_id: int,
    features: CoverEntityFeature,
) -> None:
    """The stop features need the stop command of the destination."""
    for dest in gateway.config["destinations"]:
        dest["actions"] = [
            action
            for action in dest["actions"]
            if dest["id"] != dest_id
            or action["actionType"] != WMS_WebControl_pro_API_actionType.Stop
        ]

    assert await setup_config_entry(hass, mock_config_entry)

    cover = hass.states.get(entity_id)
    assert cover is not None
    assert cover.attributes[ATTR_SUPPORTED_FEATURES] == features


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_rejected_command_keeps_the_state_and_checks_the_hub(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A command the hub refuses is an error and does not change the position."""
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.action_response = {"errors": [0x50005]}
    gateway.commands.clear()

    with pytest.raises(HomeAssistantError) as error:
        await _call(hass, SERVICE_OPEN_COVER, ROLLER)

    assert error.value.translation_key == "command_rejected"
    assert len(_drive_commands(gateway)) == 1
    cover = hass.states.get(ROLLER)
    assert cover.state == "closed"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=130))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(gateway.commands_named("getStatus")) == 1


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_unreachable_hub_raises_an_error(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A failed request is reported to the caller."""
    assert await setup_config_entry(hass, mock_config_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.post(COMMAND_URL, exc=TimeoutError)

    with pytest.raises(HomeAssistantError) as error:
        await _call(hass, SERVICE_OPEN_COVER, ROLLER)

    assert error.value.translation_key == "command_failed"


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_deviating_measurement_is_checked_again_a_limited_number_of_times(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A cover that moved on its own is asked again, but not forever."""
    assert await setup_config_entry(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    answers = [
        {
            "details": [
                {
                    "destinationId": ROLLER_ID,
                    "data": {
                        "productData": [
                            {"actionId": 0, "value": {"percentage": percentage}}
                        ]
                    },
                }
            ]
        }
        for percentage in (80, 60, 40, 20, 0)
    ]
    gateway.queue_status(ROLLER_ID, *answers)
    gateway.commands.clear()

    await coordinator.async_refresh_destination(ROLLER_ID)
    for step in range(1, 6):
        async_fire_time_changed(
            hass, dt_util.utcnow() + timedelta(seconds=FOLLOW_UP_DELAY * step + 1)
        )
        await hass.async_block_till_done(wait_background_tasks=True)

    # The first request and three follow-up requests.
    asked = [
        c
        for c in gateway.commands_named("getStatus")
        if c["destinations"] == [ROLLER_ID]
    ]
    assert len(asked) == 4


def _roller_status(percentage: int) -> dict[str, Any]:
    """Return a status answer of the roller shutter."""
    return {
        "details": [
            {
                "destinationId": ROLLER_ID,
                "data": {
                    "productData": [
                        {"actionId": 0, "value": {"percentage": percentage}}
                    ]
                },
            }
        ]
    }


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_command_replaces_the_pending_follow_up(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """After a command only its own request checks the cover."""
    assert await setup_config_entry(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    gateway.queue_status(ROLLER_ID, _roller_status(80))
    gateway.commands.clear()
    start = dt_util.utcnow()
    await coordinator.async_refresh_destination(ROLLER_ID)

    await _call(hass, SERVICE_STOP_COVER, ROLLER)
    for seconds in (3, FOLLOW_UP_DELAY + 1):
        async_fire_time_changed(hass, start + timedelta(seconds=seconds))
        await hass.async_block_till_done(wait_background_tasks=True)

    asked = [
        c
        for c in gateway.commands_named("getStatus")
        if c["destinations"] == [ROLLER_ID]
    ]
    assert len(asked) == 2


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("service", "data", "rotation"),
    [
        (SERVICE_SET_COVER_TILT_POSITION, {ATTR_TILT_POSITION: 100}, -75),
        (SERVICE_SET_COVER_TILT_POSITION, {ATTR_TILT_POSITION: 50}, 0),
        (SERVICE_SET_COVER_TILT_POSITION, {ATTR_TILT_POSITION: 0}, 75),
        (SERVICE_OPEN_COVER_TILT, {}, 0),
        (SERVICE_CLOSE_COVER_TILT, {}, 75),
    ],
)
@pytest.mark.usefixtures("clock")
async def test_tilt_command_uses_the_rotation_range(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    service: str,
    data: dict[str, Any],
    rotation: int,
) -> None:
    """The rotation stays within the limits of the library, -75 to 75.

    The hub of the fixture reports -127 and 127, the firmware bug.
    """
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.commands.clear()

    await _call(hass, service, SLAT, **data)

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"rotation": rotation}]


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_position_and_tilt_service_sends_both_in_one_request(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The service moves and tilts with a single request."""
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.commands.clear()

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_COVER_POSITION_AND_TILT,
        {ATTR_ENTITY_ID: SLAT, ATTR_POSITION: 40, ATTR_TILT_POSITION: 100},
        blocking=True,
    )

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"percentage": 60}, {"rotation": -75}]
    cover = hass.states.get(SLAT)
    assert cover.attributes[ATTR_CURRENT_POSITION] == 40
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 100


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("service", "data", "parameters", "position", "tilt"),
    [
        (SERVICE_OPEN_COVER, {}, [{"percentage": 0}, {"rotation": -75}], 100, 100),
        (SERVICE_CLOSE_COVER, {}, [{"percentage": 100}, {"rotation": 75}], 0, 0),
        (
            SERVICE_SET_COVER_POSITION,
            {ATTR_POSITION: 100},
            [{"percentage": 0}, {"rotation": -75}],
            100,
            100,
        ),
        (
            SERVICE_SET_COVER_POSITION,
            {ATTR_POSITION: 0},
            [{"percentage": 100}, {"rotation": 75}],
            0,
            0,
        ),
        # The slats turn back to the tilt before the drive.
        (
            SERVICE_SET_COVER_POSITION,
            {ATTR_POSITION: 30},
            [{"percentage": 70}],
            30,
            50,
        ),
    ],
)
@pytest.mark.usefixtures("clock")
async def test_slat_cover_tilts_with_open_and_close(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    service: str,
    data: dict[str, Any],
    parameters: list[dict[str, Any]],
    position: int,
    tilt: int,
) -> None:
    """Opening and closing turn the slats to the end, a position in between does not."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slats_turn_at_once(mock_config_entry)
    gateway.commands.clear()

    await _call(hass, service, SLAT, **data)

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == parameters
    cover = hass.states.get(SLAT)
    assert cover.attributes[ATTR_CURRENT_POSITION] == position
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == tilt


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_tilt_uses_the_rotation_limits_that_were_set(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The cover and the limits come from the same place, the library."""
    assert await setup_config_entry(hass, mock_config_entry)
    tilt_action = mock_config_entry.runtime_data.hub.dests[SLAT_ID].action(
        ACTION_DESC.SlatRotate
    )
    await tilt_action.set_rotation_range(minimum=-60, maximum=80)
    gateway.commands.clear()

    await _call(
        hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 100}
    )
    await _call(hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 0})

    first, second = _drive_commands(gateway)
    assert _parameters(first) == [{"rotation": -60}]
    assert _parameters(second) == [{"rotation": 80}]


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("minimum", "maximum", "service", "rotation", "tilt"),
    [
        (-75, 75, SERVICE_OPEN_COVER_TILT, 0, 50),
        (-60, 80, SERVICE_OPEN_COVER_TILT, 0, 57),
        (10, 75, SERVICE_OPEN_COVER_TILT, 10, 100),
        (-75, 75, SERVICE_CLOSE_COVER_TILT, 75, 0),
        (-60, 80, SERVICE_CLOSE_COVER_TILT, 80, 0),
        (-100, 50, SERVICE_CLOSE_COVER_TILT, -100, 100),
        (-75, 0, SERVICE_CLOSE_COVER_TILT, -75, 100),
    ],
)
@pytest.mark.usefixtures("clock")
async def test_open_and_close_tilt_follow_the_tilt_model(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    minimum: int,
    maximum: int,
    service: str,
    rotation: int,
    tilt: int,
) -> None:
    """Open turns the slats closest to 0 degrees, close to the flattest end.

    With two flattest ends the slats close at the maximum rotation, tilt 0.
    """
    assert await setup_config_entry(hass, mock_config_entry)
    await _slats_turn_at_once(mock_config_entry)
    tilt_action = mock_config_entry.runtime_data.hub.dests[SLAT_ID].action(
        ACTION_DESC.SlatRotate
    )
    await tilt_action.set_rotation_range(minimum=minimum, maximum=maximum)
    gateway.commands.clear()

    await _call(hass, service, SLAT)

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"rotation": rotation}]
    cover = hass.states.get(SLAT)
    assert cover is not None
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == tilt


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
async def test_awning_and_valance_each_get_their_status_request(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """A command for the valance does not replace the request of the awning."""
    assert await setup_config_entry(hass, mock_config_entry)
    dest = mock_config_entry.runtime_data.hub.dests[AWNING_ID]
    awning = dest.action(ACTION_DESC.AwningDrive)
    valance = dest.action(ACTION_DESC.ValanceDrive)
    await awning.set_travel_time(TravelDirection.OPEN, 60)
    await valance.set_travel_time(TravelDirection.OPEN, 10)
    gateway.commands.clear()

    await _call(hass, SERVICE_CLOSE_COVER, AWNING)
    await _call(hass, SERVICE_OPEN_COVER, VALANCE)

    # The valance is asked after its drive, the awning is still moving.
    clock.now += 13
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=13))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(gateway.commands_named("getStatus")) == 1
    assert hass.states.get(AWNING).state == "closing"

    # The hub still reports the awning extended after its calculated drive.
    clock.now += 50
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=63))
    await hass.async_block_till_done(wait_background_tasks=True)
    cover = hass.states.get(AWNING)
    assert cover.state == "open"
    assert cover.attributes[ATTR_POSITION_SOURCE] == "measured"


async def _awning_with_travel_times(entry: MockConfigEntry) -> Destination:
    """Give the awning a travel time of 60 s and the valance one of 10 s."""
    dest = entry.runtime_data.hub.dests[AWNING_ID]
    for description, seconds in (
        (ACTION_DESC.AwningDrive, 60),
        (ACTION_DESC.ValanceDrive, 10),
    ):
        for direction in TravelDirection:
            await dest.action(description).set_travel_time(direction, seconds)
    return dest


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_valance_command_sends_the_running_awning_drive_again(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The library assumes that the hub runs only the last command of a destination."""
    assert await setup_config_entry(hass, mock_config_entry)
    dest = await _awning_with_travel_times(mock_config_entry)
    await _call(hass, SERVICE_CLOSE_COVER, AWNING)
    gateway.commands.clear()

    await _call(hass, SERVICE_OPEN_COVER, VALANCE)

    (command,) = _drive_commands(gateway)
    assert command["actions"] == [
        {
            "destinationId": AWNING_ID,
            "actionId": dest.action(ACTION_DESC.ValanceDrive).id,
            "parameters": {"percentage": 0},
        },
        {
            "destinationId": AWNING_ID,
            "actionId": dest.action(ACTION_DESC.AwningDrive).id,
            "parameters": {"percentage": 0},
        },
    ]
    assert hass.states.get(AWNING).state == "closing"


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
async def test_stop_of_the_valance_stops_the_awning(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """The stop of the destination stops both drives, shown before the next poll."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _awning_with_travel_times(mock_config_entry)
    await _call(hass, SERVICE_CLOSE_COVER, AWNING)
    await _call(hass, SERVICE_OPEN_COVER, VALANCE)
    clock.now += 6
    gateway.commands.clear()

    await _call(hass, SERVICE_STOP_COVER, VALANCE)
    clock.now += 1
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert gateway.commands_named("getStatus") == []
    awning = hass.states.get(AWNING)
    assert awning.state == "open"
    assert awning.attributes[ATTR_CURRENT_POSITION] == 90
    assert hass.states.get(VALANCE).state == "open"


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_valance_is_named(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The second cover of an awning can be told apart by its name."""
    assert await setup_config_entry(hass, mock_config_entry)

    assert hass.states.get(AWNING).name == "Markise"
    assert hass.states.get(VALANCE).name == "Markise Valance"


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.parametrize("service", [SERVICE_STOP_COVER, SERVICE_STOP_COVER_TILT])
@pytest.mark.usefixtures("clock")
async def test_stop_of_a_slat_cover_stops_the_rotation(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    service: str,
) -> None:
    """Both stops send the stop command of the destination, a poll shows the tilt.

    Slat roofs turn slowly, so the slats can stop between two positions.
    """
    assert await setup_config_entry(hass, mock_config_entry)
    dest = mock_config_entry.runtime_data.hub.dests[SLAT_ID]
    stop_action = dest.action(
        ACTION_DESC.ManualCommand, WMS_WebControl_pro_API_actionType.Stop
    )
    tilt_action = dest.action(ACTION_DESC.SlatRotate)
    await _call(hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 0})
    gateway.queue_status(
        SLAT_ID,
        {
            "details": [
                {
                    "destinationId": SLAT_ID,
                    "data": {
                        "productData": [
                            {"actionId": tilt_action.id, "value": {"rotation": -20}}
                        ]
                    },
                }
            ]
        },
    )
    gateway.commands.clear()

    await _call(hass, service, SLAT)

    (command,) = _drive_commands(gateway)
    assert command["responseType"] == 1
    assert command["actions"] == [
        {"destinationId": SLAT_ID, "actionId": stop_action.id, "parameters": {}}
    ]

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done(wait_background_tasks=True)

    cover = hass.states.get(SLAT)
    assert cover is not None
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 63


@pytest.mark.parametrize(
    "gateway",
    [ROLLER_SETUP, AWNING_SETUP, SLAT_DRIVE_SETUP, SLAT_SETUP],
    ids=["roller", "awning", "slat_drive", "slat_rotate"],
    indirect=True,
)
@pytest.mark.usefixtures("gateway")
async def test_cover_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Only a cover with a slat rotation shows the tilt model."""
    with patch("custom_components.wms_webcontrol_pro.PLATFORMS", [Platform.COVER]):
        assert await setup_config_entry(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("start", "rotation", "tilt"),
    [(0, 0, 50), (100, 0, 50), (50, 75, 0), (30, 75, 0)],
)
@pytest.mark.usefixtures("clock")
async def test_toggle_tilt_opens_closed_slats(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    start: int,
    rotation: int,
    tilt: int,
) -> None:
    """Both ends count as closed with even limits, toggle opens them to 0 degrees."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slats_turn_at_once(mock_config_entry)
    await _call(
        hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: start}
    )
    gateway.commands.clear()

    await _call(hass, SERVICE_TOGGLE_COVER_TILT, SLAT)

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"rotation": rotation}]
    cover = hass.states.get(SLAT)
    assert cover is not None
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == tilt


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_rotation_limits_change_the_tilt_model(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """New limits from the number entities show up in the cover at once."""
    assert await setup_config_entry(hass, mock_config_entry)
    for key, value in (("rotation-min", -60), ("rotation-max", 80)):
        number = entity_registry.async_get_entity_id(
            NUMBER_DOMAIN, DOMAIN, f"{SLAT_ID}-{key}"
        )
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: number, ATTR_VALUE: value},
            blocking=True,
        )

    cover = hass.states.get(SLAT)

    assert cover is not None
    assert cover.attributes[CoverEntityCapabilityAttribute.OPEN_TILT_POSITION] == 57
    assert cover.attributes[CoverEntityCapabilityAttribute.CLOSED_TILT_POSITIONS] == [0]
    assert cover.attributes[CoverEntityCapabilityAttribute.TILT_START_ANGLE] == 80
    assert cover.attributes[CoverEntityCapabilityAttribute.TILT_END_ANGLE] == -60


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_cover_without_a_rotation_range_has_no_angles(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Limits of 0 to 0 give no angles, the cover still loads."""
    assert await setup_config_entry(hass, mock_config_entry)
    tilt_action = mock_config_entry.runtime_data.hub.dests[SLAT_ID].action(
        ACTION_DESC.SlatRotate
    )
    await tilt_action.set_rotation_range(minimum=0, maximum=0)
    await _call(hass, SERVICE_OPEN_COVER_TILT, SLAT)

    cover = hass.states.get(SLAT)

    assert cover is not None
    assert cover.attributes[CoverEntityCapabilityAttribute.OPEN_TILT_POSITION] == 0
    assert cover.attributes[CoverEntityCapabilityAttribute.CLOSED_TILT_POSITIONS] == [
        100
    ]
    assert CoverEntityCapabilityAttribute.TILT_START_ANGLE not in cover.attributes
    assert CoverEntityCapabilityAttribute.TILT_END_ANGLE not in cover.attributes


async def _slat_with_travel_times(entry: MockConfigEntry) -> None:
    """Give the slat cover a travel time of 40 s, 60 % take 24 s.

    The slats turn at once, the tests of the turn time set it themselves.
    """
    action = entry.runtime_data.hub.dests[SLAT_ID].action(ACTION_DESC.SlatDrive)
    for direction in TravelDirection:
        await action.set_travel_time(direction, 40)
    await _slats_turn_at_once(entry)


async def _slats_turn_at_once(entry: MockConfigEntry) -> None:
    """Set the turn times of the slats to 0."""
    rotation = entry.runtime_data.hub.dests[SLAT_ID].action(ACTION_DESC.SlatRotate)
    for direction in TravelDirection:
        await rotation.set_turn_time(direction, 0)


async def _advance(hass: HomeAssistant, clock: FakeClock, seconds: float) -> None:
    """Move the drive clock and the time of Home Assistant on."""
    clock.now += seconds
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_cover_follows_a_drive_after_its_entity_id_changed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    entity_registry: er.EntityRegistry,
    clock: FakeClock,
) -> None:
    """Home Assistant adds the same entity again, which still shows its drives."""
    assert await setup_config_entry(hass, mock_config_entry)
    dest = mock_config_entry.runtime_data.hub.dests[ROLLER_ID]
    for direction in TravelDirection:
        await dest.action(ACTION_DESC.RollerShutterBlindDrive).set_travel_time(
            direction, 20
        )
    entity_registry.async_update_entity(ROLLER, new_entity_id="cover.renamed")
    await hass.async_block_till_done()

    await _call(hass, SERVICE_SET_COVER_POSITION, "cover.renamed", position=50)
    await _advance(hass, clock, 5)

    cover = hass.states.get("cover.renamed")
    assert cover.attributes[ATTR_CURRENT_POSITION] == 25


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
async def test_tilt_during_a_drive_is_sent_with_the_drive(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """The slats turn at the end instead of stopping the drive."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slat_with_travel_times(mock_config_entry)
    await _call(hass, SERVICE_SET_COVER_POSITION, SLAT, **{ATTR_POSITION: 60})
    await _advance(hass, clock, 10)
    gateway.commands.clear()

    await _call(hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 50})

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"percentage": 40}, {"rotation": 0}]
    cover = hass.states.get(SLAT)
    assert cover.state == "opening"
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 100
    await _advance(hass, clock, 14)
    cover = hass.states.get(SLAT)
    assert cover.state == "open"
    assert cover.attributes[ATTR_CURRENT_POSITION] == 60
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 50


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
async def test_status_is_requested_after_the_combined_drive(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """The settle poll waits for the rest of the drive."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slat_with_travel_times(mock_config_entry)
    await _call(hass, SERVICE_SET_COVER_POSITION, SLAT, **{ATTR_POSITION: 60})
    await _advance(hass, clock, 10)
    await _call(hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 50})
    gateway.commands.clear()
    now = dt_util.utcnow()

    async_fire_time_changed(hass, now + timedelta(seconds=15))
    await hass.async_block_till_done(wait_background_tasks=True)
    requests_before_settled = len(gateway.commands_named("getStatus"))
    async_fire_time_changed(hass, now + timedelta(seconds=17))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert requests_before_settled == 0
    assert [c["destinations"] for c in gateway.commands_named("getStatus")] == [
        [SLAT_ID]
    ]


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
async def test_drive_soon_after_a_tilt_repeats_the_tilt(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """Tilt first and drive after it, the slats end at the tilt."""
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.commands.clear()

    await _call(hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 20})
    clock.now += 0.4
    await _call(hass, SERVICE_SET_COVER_POSITION, SLAT, **{ATTR_POSITION: 60})

    assert [_parameters(c) for c in _drive_commands(gateway)] == [
        [{"rotation": 45}],
        [{"percentage": 40}, {"rotation": 45}],
    ]
    assert hass.states.get(SLAT).attributes[ATTR_CURRENT_TILT_POSITION] == 20


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
async def test_stop_during_a_drive_keeps_the_tilt_of_the_direction(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """The slats stay where the drive turned them, the tilt for the end is dropped."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slat_with_travel_times(mock_config_entry)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_COVER_POSITION_AND_TILT,
        {ATTR_ENTITY_ID: SLAT, ATTR_POSITION: 60, ATTR_TILT_POSITION: 50},
        blocking=True,
    )
    await _advance(hass, clock, 10)

    await _call(hass, SERVICE_STOP_COVER, SLAT)

    cover = hass.states.get(SLAT)
    assert cover.attributes[ATTR_CURRENT_POSITION] == 25
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 100


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("clock")
async def test_scene_with_position_and_tilt_sends_the_tilt_with_the_drive(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """Scenes set the position and then the tilt of a cover."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slat_with_travel_times(mock_config_entry)
    gateway.commands.clear()

    await async_reproduce_state(
        hass,
        [
            State(
                SLAT,
                "open",
                {ATTR_CURRENT_POSITION: 60, ATTR_CURRENT_TILT_POSITION: 50},
            )
        ],
    )

    assert [_parameters(c) for c in _drive_commands(gateway)] == [
        [{"percentage": 40}],
        [{"percentage": 40}, {"rotation": 0}],
    ]


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
async def test_scene_with_many_covers_sends_each_tilt_with_its_drive(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """Without travel times, each tilt arrives right after the drive of its cover.

    The hub takes a while for each command. The commands of the other covers
    must not delay the tilt beyond the window of an untimed drive.
    """
    assert await setup_config_entry(hass, mock_config_entry)
    covers = hass.states.async_entity_ids(COVER_DOMAIN)
    gateway.commands.clear()
    gateway.action_delay = 0.15

    await async_reproduce_state(
        hass,
        [
            State(
                entity_id,
                "open",
                {ATTR_CURRENT_POSITION: 30, ATTR_CURRENT_TILT_POSITION: 50},
            )
            for entity_id in covers
        ],
    )

    sent = [_parameters(c) for c in _drive_commands(gateway)]
    assert len(covers) == 7
    assert sent.count([{"percentage": 70}]) == len(covers)
    assert sent.count([{"percentage": 70}, {"rotation": 0}]) == len(covers)


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_raw_rotation_during_a_drive_is_sent_with_the_drive(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
) -> None:
    """The rotation number goes through the same commands as the cover."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _slat_with_travel_times(mock_config_entry)
    raw = er.async_get(hass).async_get_entity_id(
        NUMBER_DOMAIN, DOMAIN, f"{SLAT_ID}-rotation-raw"
    )
    await _call(hass, SERVICE_SET_COVER_POSITION, SLAT, **{ATTR_POSITION: 60})
    await _advance(hass, clock, 10)
    gateway.commands.clear()

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: raw, ATTR_VALUE: -75},
        blocking=True,
    )
    await _advance(hass, clock, 14)

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"percentage": 40}, {"rotation": -75}]
    cover = hass.states.get(SLAT)
    assert cover.attributes[ATTR_CURRENT_POSITION] == 60
    assert cover.attributes[ATTR_CURRENT_TILT_POSITION] == 100


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
async def test_rotation_number_and_cover_share_their_status_request(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
) -> None:
    """A drive right after a rotation replaces the request of the rotation."""
    mock_config_entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        NUMBER_DOMAIN, DOMAIN, f"{SLAT_ID}-rotation-raw", config_entry=mock_config_entry
    )
    assert await setup_config_entry(hass, mock_config_entry)
    await _slat_with_travel_times(mock_config_entry)
    raw = er.async_get(hass).async_get_entity_id(
        NUMBER_DOMAIN, DOMAIN, f"{SLAT_ID}-rotation-raw"
    )
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: raw, ATTR_VALUE: 20},
        blocking=True,
    )
    await _call(hass, SERVICE_SET_COVER_POSITION, SLAT, **{ATTR_POSITION: 60})
    gateway.commands.clear()
    now = dt_util.utcnow()

    async_fire_time_changed(hass, now + timedelta(seconds=20))
    await hass.async_block_till_done(wait_background_tasks=True)
    requests_during_the_drive = len(gateway.commands_named("getStatus"))
    async_fire_time_changed(hass, now + timedelta(seconds=30))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert requests_during_the_drive == 0
    assert [c["destinations"] for c in gateway.commands_named("getStatus")] == [
        [SLAT_ID]
    ]


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("entity_id", "service", "data", "percentage"),
    [
        (AWNING, SERVICE_OPEN_COVER, {}, 100),
        (AWNING, SERVICE_CLOSE_COVER, {}, 0),
        (AWNING, SERVICE_SET_COVER_POSITION, {ATTR_POSITION: 30}, 30),
        (VALANCE, SERVICE_OPEN_COVER, {}, 0),
        (VALANCE, SERVICE_CLOSE_COVER, {}, 100),
        (VALANCE, SERVICE_SET_COVER_POSITION, {ATTR_POSITION: 30}, 70),
    ],
)
async def test_awning_opens_by_extending(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    entity_id: str,
    service: str,
    data: dict[str, Any],
    percentage: int,
) -> None:
    """Open extends an awning, the valance keeps the reverse of the hub scale."""
    assert await setup_config_entry(hass, mock_config_entry)
    gateway.commands.clear()

    await _call(hass, service, entity_id, **data)

    (command,) = _drive_commands(gateway)
    assert _parameters(command) == [{"percentage": percentage}]


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("first", "then", "state", "position"),
    [
        (None, SERVICE_CLOSE_COVER, "closing", 50),
        (SERVICE_CLOSE_COVER, SERVICE_OPEN_COVER, "opening", 50),
    ],
    ids=["retracting", "extending"],
)
async def test_awning_state_while_moving(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    clock: FakeClock,
    first: str | None,
    then: str,
    state: str,
    position: int,
) -> None:
    """An extending awning is opening, a retracting one is closing."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _awning_with_travel_times(mock_config_entry)
    # The fixture reports the awning fully extended, 100 %.
    assert hass.states.get(AWNING).attributes[ATTR_CURRENT_POSITION] == 100
    for service in filter(None, [first]):
        await _call(hass, service, AWNING)
        clock.now += 61

    await _call(hass, then, AWNING)
    assert hass.states.get(AWNING).state == state
    clock.now += 30
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(AWNING).attributes[ATTR_CURRENT_POSITION] == position


@pytest.mark.parametrize(
    "gateway",
    [("config_prod_awning_valance.json", "status_prod_awning.json")],
    indirect=True,
)
@pytest.mark.parametrize(
    ("percentage", "state"), [(0, "closed"), (100, "open"), (30, "open")]
)
async def test_retracted_awning_is_closed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    percentage: int,
    state: str,
) -> None:
    """The percentage of the hub is how far the awning is extended."""
    gateway.statuses[AWNING_ID][0]["details"][0]["data"]["productData"][0]["value"][
        "percentage"
    ] = percentage

    assert await setup_config_entry(hass, mock_config_entry)

    cover = hass.states.get(AWNING)
    assert cover.state == state
    assert cover.attributes[ATTR_CURRENT_POSITION] == percentage


async def _raw_rotation_entity(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    """Set up the slat blind with its raw rotation and slats that take 10 s."""
    entry.add_to_hass(hass)
    raw = er.async_get(hass).async_get_or_create(
        NUMBER_DOMAIN, DOMAIN, f"{SLAT_ID}-rotation-raw", config_entry=entry
    )
    assert await setup_config_entry(hass, entry)
    await _slat_with_travel_times(entry)
    rotation = entry.runtime_data.hub.dests[SLAT_ID].action(ACTION_DESC.SlatRotate)
    for direction in TravelDirection:
        await rotation.set_turn_time(direction, 10)
    return raw.entity_id


async def _rotation_and_tilt_after(
    hass: HomeAssistant, clock: FakeClock, raw: str, seconds: float
) -> tuple[float, int]:
    """Move on in time and read the raw rotation and the tilt of the cover."""
    await _advance(hass, clock, seconds)
    return (
        float(hass.states.get(raw).state),
        hass.states.get(SLAT).attributes[ATTR_CURRENT_TILT_POSITION],
    )


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.parametrize(
    ("service", "data", "steps", "expected"),
    [
        pytest.param(
            SERVICE_SET_COVER_TILT_POSITION,
            {ATTR_TILT_POSITION: 0},
            [0, 2.5, 4],
            [(75, 50), (75, 25), (75, 0)],
            id="tilt",
        ),
        pytest.param(
            SERVICE_SET_COVER_POSITION,
            {ATTR_POSITION: 60},
            [0, 2.5, 10, 14, 6],
            [(0, 50), (0, 75), (0, 100), (0, 75), (0, 50)],
            id="drive_without_tilt",
        ),
    ],
)
@pytest.mark.usefixtures("gateway")
async def test_raw_rotation_shows_the_angle_at_the_end_of_a_movement(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    clock: FakeClock,
    service: str,
    data: dict[str, Any],
    steps: list[float],
    expected: list[tuple[float, int]],
) -> None:
    """The raw rotation shows the target while the tilt of the cover moves there."""
    raw = await _raw_rotation_entity(hass, mock_config_entry)

    await _call(hass, service, SLAT, **data)

    assert [
        await _rotation_and_tilt_after(hass, clock, raw, seconds) for seconds in steps
    ] == expected


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_raw_rotation_stops_with_the_cover(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, clock: FakeClock
) -> None:
    """A stop sets the raw rotation to the angle where the slats stopped."""
    raw = await _raw_rotation_entity(hass, mock_config_entry)
    await _call(hass, SERVICE_SET_COVER_TILT_POSITION, SLAT, **{ATTR_TILT_POSITION: 0})
    await _advance(hass, clock, 2.5)

    await _call(hass, SERVICE_STOP_COVER, SLAT)

    assert await _rotation_and_tilt_after(hass, clock, raw, 0) == (38, 25)


@pytest.mark.parametrize("gateway", [SLAT_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_set_raw_rotation_is_shown_at_once(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, clock: FakeClock
) -> None:
    """The number shows the value that was set, the cover turns there."""
    raw = await _raw_rotation_entity(hass, mock_config_entry)

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: raw, ATTR_VALUE: -75},
        blocking=True,
    )

    assert [
        await _rotation_and_tilt_after(hass, clock, raw, seconds)
        for seconds in (0, 2.5, 4)
    ] == [(-75, 50), (-75, 75), (-75, 100)]
