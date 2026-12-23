"""Tests for the faults that the hub reports for a destination."""

from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.cover.const import DOMAIN as COVER_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_OPEN_COVER,
    SERVICE_STOP_COVER,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.wms_webcontrol_pro.const import DOMAIN

from .conftest import FakeGateway, load_fixture_object
from .helpers import setup_config_entry

DEST_ID = 18894

roller_shutter = pytest.mark.parametrize(
    "gateway",
    [("config_prod_roller_shutter.json", "status_prod_roller_shutter.json")],
    indirect=True,
)


def _status(**faults: bool) -> dict[str, Any]:
    """Return a status of the roller shutter with the given faults."""
    status = load_fixture_object("status_prod_roller_shutter.json")
    status["details"][0]["data"].update(faults)
    return status


def _entity_id(hass: HomeAssistant, domain: str, unique_id: str) -> str:
    """Return the entity id of an entity by its unique id."""
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique_id)
    assert entity_id is not None
    return entity_id


@roller_shutter
@pytest.mark.usefixtures("gateway")
async def test_problem_sensor_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The hub has its connectivity and every destination a problem sensor."""
    with patch(
        "custom_components.wms_webcontrol_pro.PLATFORMS", [Platform.BINARY_SENSOR]
    ):
        assert await setup_config_entry(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@roller_shutter
@pytest.mark.parametrize(
    ("faults", "state"),
    [
        ({"blocking": False, "heartbeatError": False}, STATE_OFF),
        ({"blocking": True, "heartbeatError": False}, STATE_ON),
        ({"blocking": False, "heartbeatError": True}, STATE_ON),
    ],
    ids=["healthy", "blocked", "heartbeat"],
)
async def test_problem_sensor_shows_the_fault(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    faults: dict[str, bool],
    state: str,
) -> None:
    """The sensor shows the reported fault and the cover stays available."""
    gateway.queue_status(DEST_ID, _status(**faults))

    assert await setup_config_entry(hass, mock_config_entry)

    sensor = hass.states.get(
        _entity_id(hass, BINARY_SENSOR_DOMAIN, f"{DEST_ID}-problem")
    )
    assert sensor is not None
    assert sensor.state == state
    assert sensor.attributes["blocking"] is faults["blocking"]
    assert sensor.attributes["heartbeat_error"] is faults["heartbeatError"]
    cover = hass.states.get(_entity_id(hass, COVER_DOMAIN, str(DEST_ID)))
    assert cover is not None
    assert cover.state != STATE_UNAVAILABLE


@roller_shutter
@pytest.mark.usefixtures("gateway")
async def test_problem_is_unknown_before_the_first_status(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Nothing is known before the gateway reported it."""
    assert await setup_config_entry(hass, mock_config_entry, startup_polls=False)

    sensor = hass.states.get(
        _entity_id(hass, BINARY_SENSOR_DOMAIN, f"{DEST_ID}-problem")
    )
    assert sensor is not None
    assert sensor.state == STATE_UNKNOWN


@roller_shutter
@pytest.mark.parametrize("service", [SERVICE_STOP_COVER, SERVICE_OPEN_COVER])
async def test_cover_is_operable_with_a_fault(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    service: str,
) -> None:
    """A command goes to the hub and leaves the fault as it is."""
    gateway.queue_status(DEST_ID, _status(blocking=True))
    assert await setup_config_entry(hass, mock_config_entry)

    await hass.services.async_call(
        COVER_DOMAIN,
        service,
        {ATTR_ENTITY_ID: _entity_id(hass, COVER_DOMAIN, str(DEST_ID))},
        blocking=True,
    )

    assert len(gateway.commands_named("action")) == 1
    sensor = hass.states.get(
        _entity_id(hass, BINARY_SENSOR_DOMAIN, f"{DEST_ID}-problem")
    )
    assert sensor is not None
    assert sensor.state == STATE_ON


@roller_shutter
async def test_fault_is_checked_again_after_a_minute(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The end of a fault shows before the next regular request."""
    gateway.queue_status(DEST_ID, _status(blocking=True), _status(blocking=False))
    assert await setup_config_entry(hass, mock_config_entry)
    entity_id = _entity_id(hass, BINARY_SENSOR_DOMAIN, f"{DEST_ID}-problem")
    assert hass.states.get(entity_id).state == STATE_ON

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(entity_id).state == STATE_OFF
