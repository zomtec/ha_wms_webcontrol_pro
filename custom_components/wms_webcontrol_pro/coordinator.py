"""Status polling of one WMS WebControl pro hub."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from pywmswebcontrolpro.cover import Cover
from pywmswebcontrolpro.exceptions import (
    WebControlProConnectionError,
    WebControlProError,
    WebControlProResponseError,
)
from pywmswebcontrolpro.refresh import RefreshCause, RefreshOutcome, RefreshResult
from pywmswebcontrolpro.webcontrol import WebControlPro

from .const import (
    CONF_POLL_INTERVAL,
    CONF_WEB_INTERFACE_FALLBACK,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_WEB_INTERFACE_FALLBACK,
    DOMAIN,
    ISSUE_TRACKER,
    MIN_POLL_INTERVAL,
    RETRY_AFTER_FAILURE,
    STARTUP_POLL_INTERVAL,
)
from .devices import HubDevices

_LOGGER = logging.getLogger(__name__)

type WebControlProConfigEntry = ConfigEntry[WebControlProData]

# Target of a regular request: the id of a destination or the hub itself.
HUB = None
type PollTarget = int | None

# Key of the request that checks a deviating measurement again.
FOLLOW_UP_KEY = "follow_up"


@dataclass
class WebControlProData:
    """Runtime data of a config entry."""

    hub: WebControlPro
    coordinator: WebControlProCoordinator


class WebControlProCoordinator(DataUpdateCoordinator[dict[int, RefreshOutcome]]):
    """Poll the hub and its destinations in turn and once after each command.

    Each regular update asks one target, the configuration of the hub or the
    status of one destination. The updates are spread evenly, so every target
    is asked once in the base interval and the requests never come in a burst.
    """

    config_entry: WebControlProConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: WebControlProConfigEntry,
        hub: WebControlPro,
    ) -> None:
        """Initialize the coordinator."""
        base_interval = timedelta(
            minutes=int(entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL))
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=base_interval,
        )
        self._base_interval = base_interval
        self.hub = hub
        self.configuration_reads = 0
        self._pending: dict[tuple[int, str], CALLBACK_TYPE] = {}
        self._cancel_retry: CALLBACK_TYPE | None = None
        self._stopped = False
        # Running requests of update_entity, one per destination.
        self._updates: dict[int, asyncio.Task[RefreshOutcome | None]] = {}
        # Monotonic time of the last request for each target, also a failed one.
        self._attempts: dict[PollTarget, float] = {}
        self.devices = HubDevices(hass, entry, hub)
        self._configuration_warned = False
        self._web_interface_issue = f"web_interface_{entry.entry_id}"

    def _update_failed(self) -> UpdateFailed:
        """Return the error for a hub that does not answer."""
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"host": self.hub.host},
            retry_after=RETRY_AFTER_FAILURE,
        )

    async def _async_setup(self) -> None:
        """Load the configuration of the hub."""
        try:
            await self.hub.refresh()
        except WebControlProError as err:
            raise self._update_failed() from err
        self._async_configuration_read()

    async def _async_read_configuration(self) -> None:
        """Read the configuration of the hub again, keep the known one on failure.

        A single request that fails must not make every entity unavailable
        until the next regular request. That only happens when the hub does
        not answer a ping either.
        """
        try:
            changes = await self.hub.refresh()
        except WebControlProResponseError as err:
            self._async_warn_configuration(err)
            return
        except WebControlProConnectionError as err:
            if not await self._async_hub_answers():
                raise self._update_failed() from err
            self._async_warn_configuration(err)
            return
        self._configuration_warned = False
        for dest_id in changes.removed:
            self.async_cancel_refresh(dest_id)
            self._attempts.pop(dest_id, None)
        self.devices.async_rename(changes.renamed)
        self._async_configuration_read()

    async def _async_hub_answers(self) -> bool:
        """Return True if the hub answers a ping."""
        try:
            await self.hub.ping()
        except WebControlProError:
            return False
        return True

    async def async_prepare_web_interface(self) -> None:
        """Read the key of the web interface and the rotation limits of the slats."""
        if await self.hub.prepare_web_interface():
            # The tilt depends on the limits.
            self.async_update_listeners()

    @callback
    def _async_warn_configuration(self, err: Exception) -> None:
        """Log once that the known configuration stays in use."""
        if self._configuration_warned:
            return
        self._configuration_warned = True
        _LOGGER.warning(
            "Could not read the configuration of %s, keeping the known one: %s",
            self.hub.host,
            err,
        )

    @callback
    def _async_configuration_read(self) -> None:
        """Count the read and drop the devices that are gone."""
        self.configuration_reads += 1
        self.devices.async_remove_stale()

    def _is_travelling(self, dest_id: int) -> bool:
        """Return True while the library calculates a drive of a destination."""
        covers = self.hub.dests[dest_id].covers.values()
        # Without an enabled cover entity nothing else ends a calculated drive.
        for cover in covers:
            cover.advance()
        return any(cover.model.is_travelling for cover in covers)

    def _has_pending(self, dest_id: int) -> bool:
        """Return True if a request of the destination is scheduled."""
        return any(pending_id == dest_id for pending_id, _ in self._pending)

    def _polled_destinations(self) -> list[int]:
        """Return the destinations that are asked for their status.

        Nobody sees the status of a disabled device, asking for it would only
        add radio traffic.
        """
        return [d for d in self.hub.dests if self.devices.is_enabled(d)]

    def _is_due(self, dest_id: int) -> bool:
        """Return True if the regular request may ask the destination now."""
        return not (self._has_pending(dest_id) or self._is_travelling(dest_id))

    def _next_target(self) -> PollTarget:
        """Return the target whose last request is the longest ago.

        A destination that is driving or about to be asked after a command is
        left out. With equal times the hub comes first, then the destinations
        in the order of the configuration.
        """
        if not self.last_update_success:
            return HUB
        targets: list[PollTarget] = [HUB]
        targets += [d for d in self._polled_destinations() if self._is_due(d)]
        return min(targets, key=lambda t: self._attempts.get(t, float("-inf")))

    def _poll_interval(self) -> timedelta:
        """Return the time until the next regular request.

        The base interval is shared by the hub and the polled destinations.
        After the start the destinations are asked in quick succession once.
        """
        destinations = self._polled_destinations()
        if any(d not in self._attempts and self._is_due(d) for d in destinations):
            return STARTUP_POLL_INTERVAL
        return max(self._base_interval / (len(destinations) + 1), MIN_POLL_INTERVAL)

    async def _async_update_data(self) -> dict[int, RefreshOutcome]:
        """Ask the next target, the setup already read the configuration."""
        if self.data is None:
            self._attempts[HUB] = monotonic()
            self.update_interval = self._poll_interval()
            return {}
        # This request takes the place of a retry, a failure sets its own.
        self._async_cancel_retry()
        target = self._next_target()
        outcome: RefreshOutcome | None = None
        if target is HUB:
            await self._async_read_configuration()
            self._attempts[HUB] = monotonic()
        else:
            outcome = await self._async_request_status(target, RefreshCause.SCHEDULED)
        outcomes = {
            dest_id: known
            for dest_id, known in self.data.items()
            if dest_id in self.hub.dests
        }
        if target is not HUB and outcome is not None:
            outcomes[target] = outcome
        self.update_interval = self._poll_interval()
        return outcomes

    async def _async_request_status(
        self, dest_id: int, cause: RefreshCause
    ) -> RefreshOutcome:
        """Request the status of a destination, tell if the hub is gone.

        A request that failed is followed by a ping, so a hub that stopped
        answering is noticed with the next request and not with the next
        reading of the configuration. A deviating measurement is asked again
        after the delay that the library returns.
        """
        outcome: RefreshOutcome = await self.hub.dests[dest_id].refresh(cause=cause)
        self._attempts[dest_id] = monotonic()
        self._async_update_web_interface_issue()
        if outcome.follow_up is not None:
            self.async_schedule_refresh(dest_id, outcome.follow_up, FOLLOW_UP_KEY)
        if (
            outcome.result is RefreshResult.ERROR
            and not await self._async_hub_answers()
        ):
            raise self._update_failed()
        return outcome

    @property
    def uses_web_interface(self) -> bool:
        """Return True if the web interface of the hub is turned on.

        The library then reads the rotation limits, nobody has to set them.
        """
        enabled: bool = self.config_entry.options.get(
            CONF_WEB_INTERFACE_FALLBACK, DEFAULT_WEB_INTERFACE_FALLBACK
        )
        return enabled

    @callback
    def _async_update_web_interface_issue(self) -> None:
        """Show a repair issue while the web interface of the hub is not usable.

        Its interface is not documented, a new firmware can change it. Only
        the library can be adapted to that, so the user is asked to report it.
        """
        if (problem := self.hub.web_interface_problem) is None or self._stopped:
            ir.async_delete_issue(self.hass, DOMAIN, self._web_interface_issue)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._web_interface_issue,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            learn_more_url=ISSUE_TRACKER,
            translation_key="web_interface",
            translation_placeholders={
                "name": self.config_entry.title,
                "problem": problem,
                "issue_tracker": ISSUE_TRACKER,
            },
        )

    def async_polling_diagnostics(self) -> dict[str, Any]:
        """Return the state of the regular requests for the diagnostics."""
        now = monotonic()
        targets: list[PollTarget] = [HUB, *self._polled_destinations()]
        return {
            "interval": self.update_interval.total_seconds()
            if self.update_interval
            else None,
            "next_target": "hub" if (target := self._next_target()) is HUB else target,
            "seconds_since_last_request": {
                "hub" if target is HUB else target: round(now - self._attempts[target])
                if target in self._attempts
                else None
                for target in targets
            },
        }

    @callback
    def async_schedule_refresh(self, dest_id: int, delay: float, key: str = "") -> None:
        """Request the status of one destination once after a delay.

        A pending request with the same key is replaced. Two drives of one
        destination use their own key, so each of them gets its request. A
        request after a command also replaces a pending follow-up request, the
        command starts a new series of them in the library. Nothing is planned
        after async_stop, a command can end after the entry is unloaded.
        """
        if self._stopped:
            return
        self.async_cancel_refresh(dest_id, key)
        if key != FOLLOW_UP_KEY:
            self.async_cancel_refresh(dest_id, FOLLOW_UP_KEY)

        @callback
        def _fire(_now: object) -> None:
            self._pending.pop((dest_id, key), None)
            self.config_entry.async_create_background_task(
                self.hass,
                self.async_refresh_destination(dest_id),
                name=f"{DOMAIN} refresh {dest_id}",
            )

        self._pending[(dest_id, key)] = async_call_later(self.hass, delay, _fire)

    @callback
    def async_schedule_cover_refresh(
        self, dest_id: int, cover: Cover, delay: float
    ) -> None:
        """Request the status after a command to a cover.

        Each drive of a destination gets its own request, the cover entity and
        the rotation number of the same drive share it.
        """
        self.async_schedule_refresh(dest_id, delay, str(cover.drive.id))

    @callback
    def async_schedule_refresh_all(self, delay: float, key: str) -> None:
        """Request the status of every polled destination once after a delay."""
        for dest_id in self._polled_destinations():
            self.async_schedule_refresh(dest_id, delay, key)

    @callback
    def async_cancel_refresh(self, dest_id: int, key: str | None = None) -> None:
        """Cancel the pending requests of a destination, all without a key."""
        for pending in [
            pending
            for pending in self._pending
            if pending[0] == dest_id and key in (None, pending[1])
        ]:
            self._pending.pop(pending)()

    async def async_refresh_destination(self, dest_id: int) -> RefreshOutcome | None:
        """Request the status of one destination once and notify the entities.

        The regular requests keep running. The destination was just asked, so
        its turn among them comes last.
        """
        if dest_id not in self.hub.dests:
            return None
        try:
            outcome = await self._async_request_status(dest_id, RefreshCause.COMMAND)
        except UpdateFailed as err:
            # During a known outage the next request is already set.
            if self.last_update_success:
                self.async_set_update_error(err)
                self._async_schedule_retry()
            return None
        self.data = {**(self.data or {}), dest_id: outcome}
        self.async_update_listeners()
        return outcome

    async def async_update_destination(self, dest_id: int) -> None:
        """Request the status now, calls during the request share it.

        The library only shares a request that is not sent yet. While the hub
        does not answer it is asked first, only a regular request brings the
        entities back.
        """
        if not self.last_update_success:
            await self.async_request_refresh()
            return
        if (task := self._updates.get(dest_id)) is None:
            task = self._updates[dest_id] = self.config_entry.async_create_task(
                self.hass,
                self.async_refresh_destination(dest_id),
                name=f"{DOMAIN} update {dest_id}",
                eager_start=False,
            )
            task.add_done_callback(lambda _: self._updates.pop(dest_id, None))
        await asyncio.shield(task)

    @callback
    def _async_schedule_retry(self) -> None:
        """Ask the hub again soon after a request outside the regular ones failed.

        async_set_update_error schedules nothing and ignores retry_after, only
        a failed regular request is repeated early by the base class.
        """
        if self.config_entry.pref_disable_polling:
            return
        self._async_cancel_retry()

        @callback
        def _retry(_now: object) -> None:
            self._cancel_retry = None
            if self.hass.is_stopping:
                return
            self.config_entry.async_create_background_task(
                self.hass, self.async_refresh(), name=f"{DOMAIN} retry"
            )

        self._cancel_retry = async_call_later(self.hass, RETRY_AFTER_FAILURE, _retry)

    @callback
    def _async_cancel_retry(self) -> None:
        """Cancel a pending retry."""
        if self._cancel_retry is not None:
            self._cancel_retry()
            self._cancel_retry = None

    @callback
    def async_stop(self) -> None:
        """Cancel all pending requests and plan no new ones."""
        self._stopped = True
        self._async_cancel_retry()
        ir.async_delete_issue(self.hass, DOMAIN, self._web_interface_issue)
        for dest_id in {pending_id for pending_id, _ in self._pending}:
            self.async_cancel_refresh(dest_id)
