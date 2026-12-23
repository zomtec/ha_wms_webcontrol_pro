"""Tests for the retry after a request that found the hub gone."""

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import CoreState, HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.wms_webcontrol_pro.const import (
    BASE_POLL_INTERVAL,
    RETRY_AFTER_FAILURE,
)

from .conftest import FakeGateway
from .helpers import setup_config_entry, unload_config_entry

ONE = ("config_prod_awning_valance.json", "status_prod_valance.json")
SEVERAL = ("config_prod_roller_shutter.json", "status_prod_roller_shutter.json")


def _polls(gateway: FakeGateway) -> list[str]:
    """Return the requests of the polling, without the pings."""
    return [c["command"] for c in gateway.commands if c["command"] != "ping"]


async def _pass_time(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float
) -> None:
    """Move the clock forward and run what is due."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _command_finds_hub_gone(
    hass: HomeAssistant, entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    """Let the request after a command find a hub that answers nothing."""
    gateway.stop_answering("getConfiguration", "ping", "getStatus")
    coordinator = entry.runtime_data.coordinator
    await coordinator.async_refresh_destination(next(iter(coordinator.hub.dests)))
    await hass.async_block_till_done(wait_background_tasks=True)
    gateway.commands.clear()


def _available(hass: HomeAssistant) -> bool:
    """Return True if the covers of the hub are available."""
    return all(s.state != STATE_UNAVAILABLE for s in hass.states.async_all("cover"))


@pytest.mark.parametrize("gateway", [ONE, SEVERAL], indirect=True)
async def test_hub_is_asked_again_soon_after_a_command_found_it_gone(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The retry finds the hub and the regular requests go on as before."""
    assert await setup_config_entry(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    interval = coordinator.update_interval
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)
    assert not _available(hass)
    gateway.stop_answering()

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)

    assert _polls(gateway) == ["getConfiguration"]
    assert _available(hass)
    assert coordinator.update_interval == interval

    await _pass_time(hass, freezer, interval.total_seconds() + 1)

    assert _polls(gateway) == ["getConfiguration", "getStatus"]


@pytest.mark.parametrize("gateway", [ONE, SEVERAL], indirect=True)
async def test_failed_retry_is_repeated_once_a_minute(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A hub that stays gone gets one request a minute until it answers."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)
    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)

    assert _polls(gateway) == ["getConfiguration"] * 2
    assert not _available(hass)

    gateway.stop_answering()
    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)

    assert _polls(gateway) == ["getConfiguration"] * 3
    assert _available(hass)


@pytest.mark.parametrize("gateway", [ONE, SEVERAL], indirect=True)
async def test_another_failed_command_does_not_move_the_retry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The retry stays at one minute after the first failure and is sent once."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)
    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE / 2)
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE / 2 + 1)

    assert _polls(gateway) == ["getConfiguration"]

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE / 2)

    assert _polls(gateway) == ["getConfiguration"]


@pytest.mark.parametrize("gateway", [ONE, SEVERAL], indirect=True)
async def test_earlier_regular_request_is_the_retry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A request that is due before the retry is not delayed and replaces it."""
    assert await setup_config_entry(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    await _pass_time(hass, freezer, coordinator.update_interval.total_seconds() + 1)
    await _pass_time(hass, freezer, coordinator.update_interval.total_seconds() - 10)
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)
    gateway.stop_answering()

    await _pass_time(hass, freezer, 11)

    assert _polls(gateway) == ["getConfiguration"]
    assert _available(hass)

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE)

    assert _polls(gateway) == ["getConfiguration"]


@pytest.mark.parametrize("gateway", [SEVERAL], indirect=True)
async def test_busy_radio_after_a_command_causes_no_retry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A busy destination is no outage of the hub."""
    assert await setup_config_entry(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    dest_id = next(iter(coordinator.hub.dests))
    gateway.queue_status(dest_id, {"errors": [0x50005]})
    await coordinator.async_refresh_destination(dest_id)
    gateway.commands.clear()

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)

    assert _polls(gateway) == []
    assert _available(hass)


@pytest.mark.parametrize("gateway", [ONE], indirect=True)
async def test_no_retry_with_disabled_polling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A user who turned polling off gets no request on a timer."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, pref_disable_polling=True)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)

    await _pass_time(hass, freezer, BASE_POLL_INTERVAL.total_seconds())

    assert _polls(gateway) == []


@pytest.mark.parametrize("gateway", [ONE], indirect=True)
async def test_pending_retry_is_cancelled_on_unload(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An unloaded config entry does not ask the hub any more."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)
    assert await unload_config_entry(hass, mock_config_entry)

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)

    assert _polls(gateway) == []


@pytest.mark.parametrize("gateway", [ONE], indirect=True)
async def test_no_retry_while_home_assistant_stops(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A retry that falls due during the shutdown does not ask the hub."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _command_finds_hub_gone(hass, mock_config_entry, gateway)
    hass.set_state(CoreState.stopping)

    await _pass_time(hass, freezer, RETRY_AFTER_FAILURE + 1)

    assert _polls(gateway) == []
