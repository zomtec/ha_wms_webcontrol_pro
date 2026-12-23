"""Tests for homeassistant.update_entity on the WMS WebControl pro entities."""

import asyncio
from typing import Any

import pytest
from homeassistant.components.homeassistant.const import DOMAIN as HA_DOMAIN
from homeassistant.components.light.const import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wms_webcontrol_pro.const import DOMAIN

from .conftest import FakeGateway
from .helpers import setup_config_entry

AWNING_ID = 58717
AWNING = "cover.raum_0_markise"
VALANCE = "cover.raum_0_markise_valance"
ROLLER = "cover.wohnbereich_wohnebene_alle"
ROLLER_ID = 18894
OTHER_ROLLER = "cover.wohnbereich_wohnzimmer"
OTHER_ROLLER_ID = 116682

AWNING_SETUP = ("config_prod_awning_valance.json", "status_prod_valance.json")
ROLLER_SETUP = ("config_prod_roller_shutter.json", "status_prod_roller_shutter.json")
LIGHT_SETUP = ("config_prod_load_switch.json",)
BUSY = {"errors": [0x50005]}


async def _setup(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Set up the integration together with the update_entity action."""
    assert await async_setup_component(hass, HA_DOMAIN, {})
    assert await setup_config_entry(hass, config_entry)


async def _update(hass: HomeAssistant, gateway: FakeGateway, *ids: str) -> list[Any]:
    """Call update_entity and return the requests that it caused."""
    sent = len(gateway.commands)
    await hass.services.async_call(
        HA_DOMAIN, "update_entity", {ATTR_ENTITY_ID: list(ids)}, blocking=True
    )
    await hass.async_block_till_done()
    return [
        (c["command"], c.get("destinations", [None])[0])
        for c in gateway.commands[sent:]
    ]


def _entity_ids(hass: HomeAssistant, dest_id: int) -> list[str]:
    """Return the entities of a destination."""
    return [
        entry.entity_id
        for entry in er.async_get(hass).entities.values()
        if entry.unique_id.partition("-")[0] == str(dest_id)
    ]


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_update_entity_asks_the_named_destination(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The destination of the entity is asked, not the next one in turn."""
    await _setup(hass, mock_config_entry)

    requests = await _update(hass, gateway, OTHER_ROLLER)

    assert requests == [("getStatus", OTHER_ROLLER_ID)]


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.parametrize("delay", [0, 0.01])
@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_entities_of_one_destination_share_one_request(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    delay: float,
) -> None:
    """Entities of all platforms get the answer of one request."""
    await _setup(hass, mock_config_entry)
    entity_ids = _entity_ids(hass, AWNING_ID)
    assert {entity_id.partition(".")[0] for entity_id in entity_ids} == {
        "binary_sensor",
        "button",
        "cover",
        "number",
        "sensor",
    }
    gateway.status_delay = delay

    requests = await _update(hass, gateway, *entity_ids)

    assert requests == [("getStatus", AWNING_ID)]


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_each_destination_of_a_call_is_asked_once(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """One call for two destinations sends one request for each."""
    await _setup(hass, mock_config_entry)
    gateway.status_delay = 0.01

    requests = await _update(hass, gateway, ROLLER, OTHER_ROLLER)

    assert sorted(requests) == [
        ("getStatus", ROLLER_ID),
        ("getStatus", OTHER_ROLLER_ID),
    ]


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
async def test_a_later_call_asks_again(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The answer of an earlier call is not reused."""
    await _setup(hass, mock_config_entry)
    await _update(hass, gateway, AWNING)

    requests = await _update(hass, gateway, VALANCE)

    assert requests == [("getStatus", AWNING_ID)]


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_busy_radio_is_silent(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A busy radio channel is not reported and not asked again."""
    await _setup(hass, mock_config_entry)
    state = hass.states.get(ROLLER).state
    gateway.queue_status(ROLLER_ID, BUSY)

    requests = await _update(hass, gateway, ROLLER)

    assert requests == [("getStatus", ROLLER_ID)]
    assert hass.states.get(ROLLER).state == state


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_outage_is_noticed(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A hub that answers neither the request nor a ping is unavailable."""
    await _setup(hass, mock_config_entry)
    gateway.stop_answering("getStatus", "ping")

    await _update(hass, gateway, ROLLER)

    assert hass.states.get(ROLLER).state == STATE_UNAVAILABLE


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_update_after_an_outage_brings_the_entities_back(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A hub known to be gone is asked itself, not the destination."""
    await _setup(hass, mock_config_entry)
    gateway.stop_answering("getStatus", "getConfiguration", "ping")
    await _update(hass, gateway, ROLLER)
    gateway.stop_answering()

    requests = await _update(hass, gateway, ROLLER)

    assert requests == [("getConfiguration", None)]
    assert hass.states.get(ROLLER).state != STATE_UNAVAILABLE


@pytest.mark.parametrize("gateway", [LIGHT_SETUP], indirect=True)
async def test_a_command_does_not_wait_for_the_status_requests(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A command goes out before the update of several lights is done."""
    await _setup(hass, mock_config_entry)
    lights = hass.states.async_entity_ids(LIGHT_DOMAIN)
    assert len(lights) > 2
    gateway.status_delay = 0.01
    sent = len(gateway.commands)
    gateway.status_requested.clear()
    update = hass.async_create_task(
        hass.services.async_call(
            HA_DOMAIN, "update_entity", {ATTR_ENTITY_ID: lights}, blocking=True
        )
    )
    await gateway.status_requested.wait()

    await hass.services.async_call(
        LIGHT_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: lights[0]}, blocking=True
    )
    await update

    commands = [c["command"] for c in gateway.commands[sent:]]
    assert commands == ["getStatus", "action", *["getStatus"] * (len(lights) - 1)]


@pytest.mark.parametrize("gateway", [LIGHT_SETUP], indirect=True)
async def test_commands_to_one_light_at_once_are_sent_in_order(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """The last command decides the state."""
    await _setup(hass, mock_config_entry)
    light = hass.states.async_entity_ids(LIGHT_DOMAIN)[0]
    gateway.action_delay = 0.01
    sent = len(gateway.commands)

    await asyncio.gather(
        *(
            hass.services.async_call(
                LIGHT_DOMAIN, service, {ATTR_ENTITY_ID: light}, blocking=True
            )
            for service in (SERVICE_TURN_ON, SERVICE_TURN_OFF)
        )
    )

    values = [
        c["actions"][0]["parameters"]["onOffState"]
        for c in gateway.commands[sent:]
        if c["command"] == "action"
    ]
    assert values == [True, False]
    assert hass.states.get(light).state == STATE_OFF


@pytest.mark.parametrize("gateway", [ROLLER_SETUP], indirect=True)
async def test_hub_entity_runs_the_next_regular_request(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """An entity of the hub belongs to no destination."""
    await _setup(hass, mock_config_entry)
    connectivity = er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, f"{mock_config_entry.entry_id}-connectivity"
    )

    requests = await _update(hass, gateway, connectivity)

    assert requests == [("getConfiguration", None)]


@pytest.mark.parametrize("gateway", [("config_test.json",)], indirect=True)
async def test_scene_sends_nothing(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """A scene has no state that could be asked."""
    await _setup(hass, mock_config_entry)
    scene_ids = hass.states.async_entity_ids("scene")
    assert scene_ids

    requests = await _update(hass, gateway, *scene_ids)

    assert requests == []
