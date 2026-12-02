"""Covers of the WMS WebControl pro integration."""

from datetime import datetime
from time import monotonic
from typing import Any, override

from homeassistant.components.cover import (
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from pywmswebcontrolpro.action import ActionList
from pywmswebcontrolpro.const import (
    WMS_WebControl_pro_API_actionDescription as ACTION_DESC,
    WMS_WebControl_pro_API_actionType,
    WMS_WebControl_pro_API_responseType,
)
from pywmswebcontrolpro.destination import Destination
from pywmswebcontrolpro.refresh import RefreshOutcome
from pywmswebcontrolpro.travel import CoverModel, wms_percentage_to_position

from .const import (
    ATTR_POSITION_SOURCE,
    FOLLOW_UP_POLL_DELAY,
    MAX_FOLLOW_UP_POLLS,
    TRAVEL_UPDATE_INTERVAL,
)
from .coordinator import WebControlProConfigEntry, WebControlProCoordinator
from .entity import WebControlProEntity, async_setup_destination_entities

PARALLEL_UPDATES = 1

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

    The library keeps the position model of the drive action, the entity
    sends the commands, shows the model and hands the measured values over.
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
        self._action = dest.action(self._drive_action_desc)
        # Each drive of a destination asks for the status on its own.
        self._refresh_key = str(self._action.id)
        self._model: CoverModel = self._action.model
        self._last_outcome: RefreshOutcome | None = None
        self._unsub_tick: CALLBACK_TYPE | None = None
        self._follow_ups = 0

    # --- Lifecycle ---

    @override
    async def async_added_to_hass(self) -> None:
        """Take over the status of the setup poll."""
        await super().async_added_to_hass()
        self._take_measurement()

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Stop the position updates."""
        await super().async_will_remove_from_hass()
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
        return self._model.position_int

    @property
    @override
    def is_closed(self) -> bool | None:
        """Return if the cover is closed, None while the position is unknown."""
        position = self._model.position_int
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

    # --- Measurements ---

    def _measured_tilt(self, outcome: RefreshOutcome) -> int | None:
        """Return the tilt contained in a status result."""
        return None

    @callback
    def _take_measurement(self) -> None:
        """Take over a new measured position or tilt while the cover stands still."""
        outcome = self.coordinator.data.get(self._dest.id)
        if outcome is None or outcome is self._last_outcome:
            return
        self._last_outcome = outcome
        if not outcome:
            self._follow_ups = 0
            return

        value = outcome.values.get(self._action.id)
        position = (
            wms_percentage_to_position(value.get("percentage")) if value else None
        )
        tilt = self._measured_tilt(outcome)
        if position is None and tilt is None:
            self._follow_ups = 0
            return

        # A status can contain the tilt without the position, it is used too.
        result = self._action.apply_measurement(monotonic(), position, tilt)
        self._sync_ticker()
        if not result.applied:
            return
        if result.deviation and self._follow_ups < MAX_FOLLOW_UP_POLLS:
            # The cover moved without a command of this integration or is
            # still moving. Ask again until two results match.
            self._follow_ups += 1
            self._schedule_refresh(FOLLOW_UP_POLL_DELAY)
        else:
            self._follow_ups = 0

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Take over the measurement and write the state."""
        self._take_measurement()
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
        if self._model.is_travelling and self._unsub_tick is None:
            self._unsub_tick = async_track_time_interval(
                self.hass, self._tick, TRAVEL_UPDATE_INTERVAL
            )
        elif not self._model.is_travelling:
            self._stop_ticker()

    @callback
    def _tick(self, _now: datetime) -> None:
        """Write the calculated position if it changed."""
        before = self._model.position_int
        finished = self._model.advance(monotonic())
        self._sync_ticker()
        if finished or self._model.position_int != before:
            self.async_write_ha_state()

    # --- Commands ---

    @callback
    def _schedule_refresh(self, delay: float) -> None:
        """Ask for the status of the destination once after a delay."""
        self.coordinator.async_schedule_refresh(self._dest.id, delay, self._refresh_key)

    async def _async_send(
        self,
        action_list: ActionList,
        response_type: WMS_WebControl_pro_API_responseType = (
            WMS_WebControl_pro_API_responseType.Instant
        ),
    ) -> None:
        """Send a command to the hub, check the real state if that failed."""
        try:
            await self._async_command(action_list(responseType=response_type))
        except HomeAssistantError:
            if not self._model.is_travelling:
                self._schedule_refresh(self._model.settings.settle_unknown_travel)
            raise

    async def _async_after_command(self, delay: float) -> None:
        """Store the state, update timers and write the state."""
        self._follow_ups = 0
        self._sync_ticker()
        await self._action.sync()
        self._schedule_refresh(delay)
        self.async_write_ha_state()

    async def _async_move(
        self, action_list: ActionList, position: int, tilt: int | None = None
    ) -> None:
        """Send a drive command and start the calculated drive."""
        await self._async_send(action_list)
        delay = self._action.start_move(monotonic(), position, tilt)
        await self._async_after_command(delay)

    @override
    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move the cover to a specific position."""
        position = kwargs[ATTR_POSITION]
        await self._async_move(self._action.prep(percentage=100 - position), position)

    @override
    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the cover."""
        await self._async_move(self._action.prep(percentage=0), 100)

    @override
    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the cover."""
        await self._async_move(self._action.prep(percentage=100), 0)

    @override
    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the device if in motion."""
        action = self._dest.action(
            ACTION_DESC.ManualCommand,
            WMS_WebControl_pro_API_actionType.Stop,
        )
        await self._async_send(
            action.prep(), WMS_WebControl_pro_API_responseType.Detailed
        )
        await self._async_after_command(self._model.stop(monotonic()))


class WebControlProAwning(WebControlProCover):
    """Representation of a WMS based awning."""

    _attr_device_class = CoverDeviceClass.AWNING
    _attr_name = None
    _drive_action_desc = ACTION_DESC.AwningDrive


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

    @override
    def _measured_tilt(self, outcome: RefreshOutcome) -> int | None:
        """Return the tilt contained in a status result."""
        value = outcome.values.get(self._tilt_action.id)
        rotation = value.get("rotation") if value else None
        if isinstance(rotation, bool) or not isinstance(rotation, (int, float)):
            return None
        return self._tilt_action.rotation_to_tilt(rotation)

    @property
    @override
    def current_cover_tilt_position(self) -> int | None:
        """Return current position of cover tilt."""
        return self._model.tilt

    # The library derives the tilt model from the rotation limits in use, which
    # change at runtime, so these are properties and not _attr_ values.
    @property
    @override
    def open_tilt_position(self) -> int:
        """Return the tilt of open slats."""
        return self._tilt_action.open_tilt

    @property
    @override
    def closed_tilt_positions(self) -> list[int]:
        """Return the tilts of closed slats."""
        return self._tilt_action.closed_tilts

    @property
    @override
    def tilt_start_angle(self) -> int | None:
        """Return the slat angle at tilt 0."""
        angles = self._tilt_action.tilt_angles
        return None if angles is None else angles[0]

    @property
    @override
    def tilt_end_angle(self) -> int | None:
        """Return the slat angle at tilt 100."""
        angles = self._tilt_action.tilt_angles
        return None if angles is None else angles[1]

    @override
    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the cover and tilt to minimum like the WMS WebControl pro."""
        action_list = self._action.prep(percentage=0)
        action_list += self._tilt_action.prep(
            rotation=self._tilt_action.tilt_to_rotation(100)
        )
        await self._async_move(action_list, 100, 100)

    @override
    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the cover and tilt to maximum like the WMS WebControl pro."""
        action_list = self._action.prep(percentage=100)
        action_list += self._tilt_action.prep(
            rotation=self._tilt_action.tilt_to_rotation(0)
        )
        await self._async_move(action_list, 0, 0)

    @override
    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move the cover to a specific position and tilt for open/close."""
        target_position = kwargs[ATTR_POSITION]
        if target_position == 0:
            await self.async_close_cover()
        elif target_position == 100:
            await self.async_open_cover()
        else:
            await super().async_set_cover_position(**kwargs)

    async def _async_tilt(self, rotation: float, tilt: int) -> None:
        """Send a tilt-only command, it ends a running drive."""
        await self._async_send(self._tilt_action.prep(rotation=rotation))
        await self._async_after_command(self._model.set_tilt(monotonic(), tilt))

    @override
    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        """Set the cover tilt position."""
        tilt = kwargs[ATTR_TILT_POSITION]
        await self._async_tilt(self._tilt_action.tilt_to_rotation(tilt), tilt)

    @override
    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        """Turn the slats to the open tilt of the library."""
        await self._async_tilt(
            self._tilt_action.open_rotation, self._tilt_action.open_tilt
        )

    @override
    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        """Turn the slats to the first closed tilt of the library."""
        tilt = self._tilt_action.closed_tilts[0]
        await self._async_tilt(self._tilt_action.tilt_to_rotation(tilt), tilt)

    @override
    async def async_stop_cover_tilt(self, **kwargs: Any) -> None:
        """Stop the slats, the hub has one stop command for drive and rotation."""
        await self.async_stop_cover()

    async def async_set_cover_position_and_tilt(self, **kwargs: Any) -> None:
        """Handle the service action call to set cover position and tilt."""
        position = kwargs[ATTR_POSITION]
        tilt = kwargs[ATTR_TILT_POSITION]
        action_list = self._action.prep(percentage=100 - position)
        action_list += self._tilt_action.prep(
            rotation=self._tilt_action.tilt_to_rotation(tilt)
        )
        await self._async_move(action_list, position, tilt)
