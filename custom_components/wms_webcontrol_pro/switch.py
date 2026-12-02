"""Switches of the WMS WebControl pro integration."""

from collections.abc import Awaitable
from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from pywmswebcontrolpro.const import (
    WMS_WebControl_pro_API_actionDescription as ACTION_DESC,
)
from pywmswebcontrolpro.destination import Destination

from .coordinator import WebControlProConfigEntry, WebControlProCoordinator
from .entity import WebControlProEntity, async_setup_destination_entities

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebControlProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches of a hub."""
    async_setup_destination_entities(entry, async_add_entities, _entities)


def _entities(
    coordinator: WebControlProCoordinator, dest: Destination
) -> list[WebControlProSwitch]:
    """Return the switches of a destination."""
    if dest.hasAction(ACTION_DESC.LoadSwitch):
        return [WebControlProSwitch(coordinator, dest)]
    return []


class WebControlProSwitch(WebControlProEntity, SwitchEntity):
    """Representation of a WMS based switch."""

    _attr_name = None

    def __init__(
        self, coordinator: WebControlProCoordinator, dest: Destination
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, dest)
        self._load = dest.load()

    @property
    @override
    def is_on(self) -> bool | None:
        """Return true if switch is on."""
        return self._load.is_on

    async def _async_run(self, command: Awaitable[float]) -> None:
        """Send a command, show the result and check it a moment later."""
        delay = await self._async_command(command)
        self.coordinator.async_schedule_refresh(self._dest.id, delay)
        self.async_write_ha_state()

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        await self._async_run(self._load.turn_on())

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        await self._async_run(self._load.turn_off())
