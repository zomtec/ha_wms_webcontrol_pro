"""Device registry entries of one WMS WebControl pro hub."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from pywmswebcontrolpro.webcontrol import WebControlPro

from .const import DOMAIN


def room_identifier(room_id: int) -> str:
    """Return the device identifier of a room, it cannot match a destination."""
    return f"room-{room_id}"


def hub_identifiers(hub: WebControlPro) -> set[str]:
    """Return the device identifiers of the destinations and rooms of a hub."""
    return {
        *(str(dest_id) for dest_id in hub.dests),
        *(room_identifier(room_id) for room_id in hub.rooms),
    }


class HubDevices:
    """Keep the devices of a config entry in line with the configuration of the hub."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, hub: WebControlPro
    ) -> None:
        """Initialize the device maintenance."""
        self._hass = hass
        self._entry = entry
        self._hub = hub
        self._absent: set[str] = set()

    def valid_identifiers(self) -> set[str]:
        """Return the device identifiers that belong to the hub."""
        return {self._entry.entry_id, *hub_identifiers(self._hub)}

    def is_enabled(self, dest_id: int) -> bool:
        """Return False if the device of the destination is disabled."""
        device = dr.async_get(self._hass).async_get_device_by_identifier(
            (DOMAIN, str(dest_id)), self._entry.entry_id
        )
        return device is None or not device.disabled

    @callback
    def async_rename(self, dest_ids: frozenset[int]) -> None:
        """Take over the names of destinations that were renamed on the hub.

        Only the default name of the device changes. A name given in Home
        Assistant and the entity ids stay as they are.
        """
        registry = dr.async_get(self._hass)
        for dest_id in dest_ids:
            device = registry.async_get_device_by_identifier(
                (DOMAIN, str(dest_id)), self._entry.entry_id
            )
            if device is not None:
                registry.async_update_device(
                    device.id, name=self._hub.dests[dest_id].name
                )

    @callback
    def async_remove_stale(self) -> None:
        """Remove the devices of destinations and rooms that the hub dropped.

        A device is only removed when two readings of the configuration in a
        row did not contain it. One incomplete answer of the hub would
        otherwise delete devices together with the settings of their entities.
        """
        valid = self.valid_identifiers()
        registry = dr.async_get(self._hass)
        absent: set[str] = set()
        for device in dr.async_entries_for_config_entry(registry, self._entry.entry_id):
            identifiers = {i for domain, i in device.identifiers if domain == DOMAIN}
            if not identifiers or not identifiers.isdisjoint(valid):
                continue
            if device.id in self._absent:
                registry.async_update_device(
                    device.id, remove_config_entry_id=self._entry.entry_id
                )
            else:
                absent.add(device.id)
        self._absent = absent
