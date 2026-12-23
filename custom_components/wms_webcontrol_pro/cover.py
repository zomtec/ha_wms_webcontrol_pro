"""Covers of the WMS WebControl pro integration."""

from collections.abc import Awaitable
from datetime import datetime
from typing import Any, override

from homeassistant.components.cover import (
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from pywmswebcontrolpro.const import (
    WMS_WebControl_pro_API_actionDescription as ACTION_DESC,
)
from pywmswebcontrolpro.destination import Destination
from pywmswebcontrolpro.travel import CoverModel

from .const import ATTR_POSITION_SOURCE, TRAVEL_UPDATE_INTERVAL
from .conversion import (
    closed_tilts,
    open_tilt,
    percentage_from_position,
    position_from_extension,
    position_from_percentage,
    rotation_to_tilt,
    tilt_angles,
    tilt_to_rotation,
)
from .coordinator import WebControlProConfigEntry, WebControlProCoordinator
from .entity import WebControlProEntity, async_setup_destination_entities

# The library sends the commands one after the other. Without a limit here,
# the tilt of a scene reaches the library right after the drive of its own
# cover and is sent together with it, instead of waiting for other covers.
PARALLEL_UPDATES = 0

# The features are set explicitly: the default of Home Assistant drops
# SET_POSITION and the tilt features while position or tilt are unknown.
BASE_FEATURES = (
    CoverEntityFeature.OPEN
    | CoverEntityFeature.CLOSE
    | CoverEntityFeature.STOP
    | CoverEntityFeature.SET_POSITION
)
TILT_FEATURES = (
    BASE_FEATURES
    | CoverEntityFeature.OPEN_TILT
    | CoverEntityFeature.CLOSE_TILT
    | CoverEntityFeature.SET_TILT_POSITION
    | CoverEntityFeature.STOP_TILT
)
# Both stops send the stop command of the destination.
STOP_FEATURES = CoverEntityFeature.STOP | CoverEntityFeature.STOP_TILT


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebControlProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the covers of a hub."""
    async_setup_destination_entities(entry, async_add_entities, _entities)


def _entities(
    coordinator: WebControlProCoordinator, dest: Destination
) -> list[WebControlProCover]:
    """Return the covers of a destination."""
    entities: list[WebControlProCover] = []
    if dest.hasAction(ACTION_DESC.AwningDrive):
        entities.append(WebControlProAwning(coordinator, dest))
        if dest.hasAction(ACTION_DESC.ValanceDrive):
            entities.append(WebControlProValance(coordinator, dest))
    elif dest.hasAction(ACTION_DESC.RollerShutterBlindDrive):
        entities.append(WebControlProRollerShutter(coordinator, dest))
    elif dest.hasAction(ACTION_DESC.SlatDrive):
        if dest.hasAction(ACTION_DESC.SlatRotate):
            entities.append(WebControlProSlatRotate(coordinator, dest))
        else:
            entities.append(WebControlProSlat(coordinator, dest))
    return entities


class WebControlProCover(WebControlProEntity, CoverEntity):
    """Base representation of a WMS based cover.

    The library keeps the movement model of the drive action in the values of
    the hub and takes the measured values over with each status. The entity
    converts its position and tilt, sends the commands and shows the model.
    """

    _drive_action_desc: ACTION_DESC
    # Tells a second cover of a destination apart in the unique id.
    _unique_key: str | None = None
    _attr_supported_features = BASE_FEATURES
    _attr_translation_key = "cover"
    _unrecorded_attributes = frozenset({ATTR_POSITION_SOURCE})

    def __init__(
        self, coordinator: WebControlProCoordinator, dest: Destination
    ) -> None:
        """Initialize the cover."""
        super().__init__(coordinator, dest, self._unique_key)
        self._cover = dest.cover(self._drive_action_desc)
        self._action = self._cover.drive
        self._model: CoverModel = self._cover.model
        self._unsub_tick: CALLBACK_TYPE | None = None
        self._removed = False
        if not self._cover.can_stop:
            self._attr_supported_features &= ~STOP_FEATURES

    # --- Lifecycle ---

    @override
    async def async_added_to_hass(self) -> None:
        """Allow the position updates again, a new entity id adds the entity anew."""
        await super().async_added_to_hass()
        self._removed = False

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Stop the position updates."""
        await super().async_will_remove_from_hass()
        self._removed = True
        self._stop_ticker()

    # --- State ---

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the origin of the position."""
        source = self._model.source
        return {ATTR_POSITION_SOURCE: source.value if source else None}

    @property
    @override
    def current_cover_position(self) -> int | None:
        """Return current position of cover."""
        return position_from_percentage(self._model.percentage)

    @property
    @override
    def is_closed(self) -> bool | None:
        """Return if the cover is closed, None while the position is unknown."""
        position = self.current_cover_position
        if position is None:
            return None
        return position == 0

    @property
    @override
    def is_opening(self) -> bool:
        """Return if the cover is opening."""
        return self._model.is_opening

    @property
    @override
    def is_closing(self) -> bool:
        """Return if the cover is closing."""
        return self._model.is_closing

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Follow a drive that a status shows and write the state."""
        self._sync_ticker()
        super()._handle_coordinator_update()

    # --- Position updates during a drive ---

    @callback
    def _stop_ticker(self) -> None:
        """Stop the position updates."""
        if self._unsub_tick is not None:
            self._unsub_tick()
            self._unsub_tick = None

    @callback
    def _sync_ticker(self) -> None:
        """Run the position updates only while a drive is calculated."""
        # A command can end after the entity is removed.
        if self._removed:
            return
        if self._model.is_travelling and self._unsub_tick is None:
            self._unsub_tick = async_track_time_interval(
                self.hass, self._tick, TRAVEL_UPDATE_INTERVAL
            )
        elif not self._model.is_travelling:
            self._stop_ticker()

    @callback
    def _tick(self, _now: datetime) -> None:
        """Write the calculated position and tilt if they changed."""
        before = (self.current_cover_position, self.current_cover_tilt_position)
        finished = self._cover.advance()
        self._sync_ticker()
        after = (self.current_cover_position, self.current_cover_tilt_position)
        # A stop of the other drive of the destination ends the drive as well.
        if finished or after != before or self._unsub_tick is None:
            self.async_write_ha_state()

    # --- Commands ---

    @callback
    @override
    def _async_write_command_state(self) -> None:
        """Follow the calculated drive and write the state."""
        self._sync_ticker()
        self.async_write_ha_state()

    async def _async_move(self, command: Awaitable[float]) -> None:
        """Send a command that drives the cover."""
        await self._async_command(
            command, self._model.settings.settle_unknown_travel, self._cover
        )

    async def _async_turn(self, command: Awaitable[float]) -> None:
        """Send a command that turns the slats."""
        await self._async_command(
            command, self._model.settings.settle_rotation, self._cover
        )

    @override
    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move the cover to a specific position."""
        await self._async_move(
            self._cover.move(percentage_from_position(kwargs[ATTR_POSITION]))
        )

    @override
    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the cover."""
        await self._async_move(self._cover.open())

    @override
    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the cover."""
        await self._async_move(self._cover.close())

    @override
    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the device if in motion."""
        await self._async_command(
            self._cover.stop(), self._model.settings.settle_after_stop, self._cover
        )


class WebControlProAwning(WebControlProCover):
    """Representation of a WMS based awning.

    Open means extended. The percentage of the hub says how far an awning is
    extended, so opening it is the close command of the library.
    """

    _attr_device_class = CoverDeviceClass.AWNING
    _attr_name = None
    _drive_action_desc = ACTION_DESC.AwningDrive

    @property
    @override
    def current_cover_position(self) -> int | None:
        """Return how far the awning is extended."""
        return position_from_extension(self._model.percentage)

    @property
    @override
    def is_opening(self) -> bool:
        """Return if the awning is extending."""
        return self._model.is_closing

    @property
    @override
    def is_closing(self) -> bool:
        """Return if the awning is retracting."""
        return self._model.is_opening

    @override
    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Extend the awning to a specific position."""
        await self._async_move(self._cover.move(kwargs[ATTR_POSITION]))

    @override
    async def async_open_cover(self, **kwargs: Any) -> None:
        """Extend the awning."""
        await self._async_move(self._cover.close())

    @override
    async def async_close_cover(self, **kwargs: Any) -> None:
        """Retract the awning."""
        await self._async_move(self._cover.open())


class WebControlProValance(WebControlProCover):
    """Representation of a WMS based valance."""

    _attr_device_class = CoverDeviceClass.SHADE
    _attr_translation_key = "valance"
    _unique_key = "valance"
    _drive_action_desc = ACTION_DESC.ValanceDrive


class WebControlProRollerShutter(WebControlProCover):
    """Representation of a WMS based roller shutter or blind."""

    _attr_device_class = CoverDeviceClass.SHUTTER
    _attr_name = None
    _drive_action_desc = ACTION_DESC.RollerShutterBlindDrive


class WebControlProSlat(WebControlProCover):
    """Representation of a WMS based blind using a slat drive."""

    _attr_device_class = CoverDeviceClass.BLIND
    _attr_name = None
    _drive_action_desc = ACTION_DESC.SlatDrive


class WebControlProSlatRotate(WebControlProSlat):
    """Representation of a WMS based blind which supports tilting."""

    _attr_supported_features = TILT_FEATURES
    _tilt_action_desc = ACTION_DESC.SlatRotate

    def __init__(
        self, coordinator: WebControlProCoordinator, dest: Destination
    ) -> None:
        """Initialize the cover with its tilt action."""
        super().__init__(coordinator, dest)
        self._tilt_action = dest.action(self._tilt_action_desc)

    @property
    @override
    def current_cover_tilt_position(self) -> int | None:
        """Return current position of cover tilt."""
        rotation = self._model.rotation
        if rotation is None:
            return None
        return rotation_to_tilt(rotation, *self._tilt_action.rotation_range)

    # The tilt model follows the rotation limits in use of the library, which
    # change at runtime, so these are properties and not _attr_ values.
    @property
    @override
    def open_tilt_position(self) -> int:
        """Return the tilt of open slats."""
        return open_tilt(*self._tilt_action.rotation_range)

    @property
    @override
    def closed_tilt_positions(self) -> list[int]:
        """Return the tilts of closed slats."""
        return closed_tilts(*self._tilt_action.rotation_range)

    @property
    @override
    def tilt_start_angle(self) -> int | None:
        """Return the slat angle at tilt 0."""
        angles = tilt_angles(*self._tilt_action.rotation_range)
        return None if angles is None else angles[0]

    @property
    @override
    def tilt_end_angle(self) -> int | None:
        """Return the slat angle at tilt 100."""
        angles = tilt_angles(*self._tilt_action.rotation_range)
        return None if angles is None else angles[1]

    def _rotation(self, tilt: float) -> int:
        """Return the rotation of a tilt with the limits in use."""
        return tilt_to_rotation(tilt, *self._tilt_action.rotation_range)

    @override
    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        """Set the cover tilt position, a running drive continues."""
        await self._async_turn(
            self._cover.set_rotation(self._rotation(kwargs[ATTR_TILT_POSITION]))
        )

    @override
    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        """Turn the slats to the open rotation of the library."""
        await self._async_turn(self._cover.open_slats())

    @override
    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        """Turn the slats to the first closed rotation of the library."""
        await self._async_turn(self._cover.close_slats())

    @override
    async def async_stop_cover_tilt(self, **kwargs: Any) -> None:
        """Stop the slats, the hub has one stop command for drive and rotation."""
        await self.async_stop_cover()

    async def async_set_cover_position_and_tilt(self, **kwargs: Any) -> None:
        """Handle the service action call to set cover position and tilt."""
        await self._async_move(
            self._cover.move(
                percentage_from_position(kwargs[ATTR_POSITION]),
                self._rotation(kwargs[ATTR_TILT_POSITION]),
            )
        )
