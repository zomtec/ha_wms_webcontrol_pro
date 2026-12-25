"""Generic entity for the WMS WebControl pro integration."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from time import monotonic
from typing import override

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import (
    DeviceInfo,
    async_get_device_id_by_identifier,
)
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from pywmswebcontrolpro.cover import Cover
from pywmswebcontrolpro.destination import Destination
from pywmswebcontrolpro.exceptions import WebControlProCommandError, WebControlProError

from .const import ATTRIBUTION, DOMAIN, MANUFACTURER
from .coordinator import WebControlProConfigEntry, WebControlProCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_send_command[T](name: str, command: Awaitable[T]) -> T:
    """Send a command to the hub and report a failure to the caller."""
    try:
        return await command
    except WebControlProCommandError as err:
        _LOGGER.debug("Hub rejected a command for %s: %s", name, err.errors)
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_rejected",
            translation_placeholders={"name": name},
        ) from err
    except WebControlProError as err:
        _LOGGER.debug("Command for %s failed: %s", name, err)
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_failed",
            translation_placeholders={"name": name},
        ) from err


def _drive_check_delay(cover: Cover) -> float | None:
    """Return the delay to check a running drive, None if none is calculated."""
    end = cover.model.movement_end
    if end is None or (remaining := end - monotonic()) <= 0:
        return None
    return remaining + cover.model.settings.settle_after_travel


@callback
def async_setup_destination_entities(
    entry: WebControlProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    factory: Callable[[WebControlProCoordinator, Destination], Iterable[Entity]],
) -> None:
    """Add the entities of all destinations and follow the configuration.

    The factory creates the entities of one destination. A destination that
    is new after the coordinator read the configuration again gets them too,
    and the entities of a destination that is gone are removed. Their
    registry entries stay until the coordinator removes the device.
    """
    coordinator = entry.runtime_data.coordinator
    known: dict[int, list[Entity]] = {}

    @callback
    def _async_follow_configuration() -> None:
        dests = coordinator.hub.dests
        for dest_id in known.keys() - dests.keys():
            for entity in known.pop(dest_id):
                # An entity that is disabled was not added and has no hass.
                if entity.hass is not None:
                    entry.async_create_task(coordinator.hass, entity.async_remove())
        new: list[Entity] = []
        for dest_id in dests.keys() - known.keys():
            known[dest_id] = list(factory(coordinator, dests[dest_id]))
            new.extend(known[dest_id])
        if new:
            async_add_entities(new)

    _async_follow_configuration()
    entry.async_on_unload(coordinator.async_add_listener(_async_follow_configuration))


@callback
def async_remove_registry_entries(
    hass: HomeAssistant, entry: WebControlProConfigEntry, domain: str, *keys: str
) -> None:
    """Remove the registry entries of entities that are not provided any more.

    Home Assistant keeps them otherwise. The keys are those of the entities.
    """
    registry = er.async_get(hass)
    suffixes = tuple(f"-{key}" for key in keys)
    for known in er.async_entries_for_config_entry(registry, entry.entry_id):
        if known.domain == domain and known.unique_id.endswith(suffixes):
            registry.async_remove(known.entity_id)


class WebControlProEntity(CoordinatorEntity[WebControlProCoordinator]):
    """Foundation of all entities of a WMS destination."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: WebControlProCoordinator,
        dest: Destination,
        key: str | None = None,
    ) -> None:
        """Initialize the entity of a destination, key tells entities apart."""
        super().__init__(coordinator)
        self._dest = dest
        dest_id = str(dest.id)
        self._attr_unique_id = f"{dest_id}-{key}" if key else dest_id
        room = dest.room
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, dest_id)},
            manufacturer=MANUFACTURER,
            model=dest.animationType.name,
            name=dest.name,
            serial_number=dest_id,
            suggested_area=room.name if room else None,
            via_device_id=async_get_device_id_by_identifier(
                coordinator.hass,
                (DOMAIN, coordinator.config_entry.entry_id),
                config_entry_id=coordinator.config_entry.entry_id,
            ),
            configuration_url=f"http://{dest.host}/control",
        )

    @override
    async def async_update(self) -> None:
        """Ask for the status of the destination, for update_entity."""
        if self.enabled:
            await self.coordinator.async_update_destination(self._dest.id)

    async def _async_command(
        self,
        command: Awaitable[float | None],
        unconfirmed_delay: float,
        cover: Cover | None = None,
    ) -> None:
        """Send a command, show the result and check it a moment later.

        The command returns the delay until the status shows its result, None
        if there is nothing to check. A command that failed or was cancelled
        may have reached the hub and has replaced a waiting status request, so
        it is checked after unconfirmed_delay, or after the drive of the cover.
        """
        try:
            delay = await async_send_command(str(self._dest), command)
        except HomeAssistantError, asyncio.CancelledError:
            if cover is not None:
                unconfirmed_delay = _drive_check_delay(cover) or unconfirmed_delay
            self._async_after_command(unconfirmed_delay, cover)
            raise
        self._async_after_command(delay, cover)

    @callback
    def _async_after_command(self, delay: float | None, cover: Cover | None) -> None:
        """Write the state and plan the status request."""
        self._async_write_command_state()
        if delay is None:
            return
        if cover is None:
            self.coordinator.async_schedule_refresh(self._dest.id, delay)
        else:
            self.coordinator.async_schedule_cover_refresh(self._dest.id, cover, delay)

    @callback
    def _async_write_command_state(self) -> None:
        """Write what a command changed in the library."""
        self.async_write_ha_state()


class WebControlProHubEntity(CoordinatorEntity[WebControlProCoordinator]):
    """Foundation of the entities of the hub itself.

    They show what the integration knows about the hub, so they stay
    available while the hub does not answer.
    """

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: WebControlProCoordinator, key: str) -> None:
        """Initialize the entity of the hub, key tells entities apart."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}-{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    @property
    def available(self) -> bool:
        """Return True, the values do not come from the hub."""
        return True
