"""Binary sensors of the WMS WebControl pro integration."""

from typing import Any, override

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from pywmswebcontrolpro.destination import Destination

from .coordinator import WebControlProConfigEntry, WebControlProCoordinator
from .entity import (
    WebControlProEntity,
    WebControlProHubEntity,
    async_setup_destination_entities,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebControlProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors of a hub and its destinations."""
    async_add_entities([WebControlProConnectivity(entry.runtime_data.coordinator)])
    async_setup_destination_entities(entry, async_add_entities, _entities)


def _entities(
    coordinator: WebControlProCoordinator, dest: Destination
) -> list[WebControlProProblem]:
    """Return the binary sensors of a destination."""
    return [WebControlProProblem(coordinator, dest)]


class WebControlProConnectivity(WebControlProHubEntity, BinarySensorEntity):
    """Tells if the hub answered the last regular request."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: WebControlProCoordinator) -> None:
        """Initialize the binary sensor of the hub."""
        super().__init__(coordinator, "connectivity")

    @property
    @override
    def is_on(self) -> bool:
        """Return True if the hub answered."""
        return self.coordinator.last_update_success


class WebControlProProblem(WebControlProEntity, BinarySensorEntity):
    """Fault that the hub reports, the component stays operable meanwhile."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "problem"

    def __init__(
        self, coordinator: WebControlProCoordinator, dest: Destination
    ) -> None:
        """Initialize the binary sensor of a destination."""
        super().__init__(coordinator, dest, "problem")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return True while a fault is reported, None before a report."""
        return self._dest.fault

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Tell the two faults apart."""
        return {
            "blocking": self._dest.blocking,
            "heartbeat_error": self._dest.heartbeat_error,
        }
