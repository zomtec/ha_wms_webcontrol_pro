"""Lights of the WMS WebControl pro integration."""

from collections.abc import Awaitable
from typing import Any, override

from homeassistant.components.light import LightEntity
from homeassistant.components.light.const import ATTR_BRIGHTNESS, ColorMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.color import brightness_to_value, value_to_brightness

from pywmswebcontrolpro.const import (
    WMS_WebControl_pro_API_actionDescription as ACTION_DESC,
)
from pywmswebcontrolpro.destination import Destination

from .const import BRIGHTNESS_SCALE
from .coordinator import WebControlProConfigEntry, WebControlProCoordinator
from .entity import WebControlProEntity, async_setup_destination_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebControlProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the lights of a hub."""
    async_setup_destination_entities(entry, async_add_entities, _entities)


def _entities(
    coordinator: WebControlProCoordinator, dest: Destination
) -> list[WebControlProLight]:
    """Return the lights of a destination."""
    if dest.hasAction(ACTION_DESC.LightDimming):
        return [WebControlProDimmer(coordinator, dest)]
    if dest.hasAction(ACTION_DESC.LightSwitch):
        return [WebControlProLight(coordinator, dest)]
    return []


class WebControlProLight(WebControlProEntity, LightEntity):
    """Representation of a WMS based light."""

    _attr_color_mode = ColorMode.ONOFF
    _attr_name = None

    def __init__(
        self, coordinator: WebControlProCoordinator, dest: Destination
    ) -> None:
        """Initialize the light."""
        super().__init__(coordinator, dest)
        self._attr_supported_color_modes = {self._attr_color_mode}
        self._light = dest.light()

    @property
    @override
    def is_on(self) -> bool | None:
        """Return true if light is on."""
        return self._light.is_on

    async def _async_run(self, command: Awaitable[float]) -> None:
        """Send a command, show the result and check it a moment later."""
        delay = await self._async_command(command)
        self.coordinator.async_schedule_refresh(self._dest.id, delay)
        self.async_write_ha_state()

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on."""
        await self._async_run(self._light.turn_on())

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off."""
        await self._async_run(self._light.turn_off())


class WebControlProDimmer(WebControlProLight):
    """Representation of a WMS-based dimmable light."""

    _attr_color_mode = ColorMode.BRIGHTNESS

    @property
    @override
    def brightness(self) -> int | None:
        """Return the brightness of this light between 1..255."""
        if (percentage := self._light.brightness) is None:
            return None
        return value_to_brightness(BRIGHTNESS_SCALE, percentage)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the dimmer on."""
        if ATTR_BRIGHTNESS not in kwargs:
            await super().async_turn_on(**kwargs)
            return

        # The hub takes whole percent and 0 is off. Not rounded up, so that sending
        # the shown brightness again does not move the dimmer.
        brightness = brightness_to_value(BRIGHTNESS_SCALE, kwargs[ATTR_BRIGHTNESS])
        percentage = max(1, round(brightness))
        await self._async_run(self._light.set_brightness(percentage))
