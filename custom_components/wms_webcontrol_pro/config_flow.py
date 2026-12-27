"""Config flow for the WMS WebControl pro integration."""

import ipaddress
import logging
from typing import Any, override

import probatio
from homeassistant.config_entries import (
    SOURCE_DHCP,
    SOURCE_IGNORE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from pywmswebcontrolpro.exceptions import WebControlProError
from pywmswebcontrolpro.webcontrol import WebControlPro

from .const import (
    CONF_POLL_INTERVAL,
    CONF_WEB_INTERFACE_FALLBACK,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_WEB_INTERFACE_FALLBACK,
    DOMAIN,
    MAX_POLL_INTERVAL_MINUTES,
    MIN_POLL_INTERVAL_MINUTES,
    SUGGESTED_HOST,
)
from .devices import hub_identifiers

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(
            CONF_WEB_INTERFACE_FALLBACK, default=DEFAULT_WEB_INTERFACE_FALLBACK
        ): bool,
        probatio.Required(
            CONF_POLL_INTERVAL, default=DEFAULT_POLL_INTERVAL
        ): probatio.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=MIN_POLL_INTERVAL_MINUTES,
                    max=MAX_POLL_INTERVAL_MINUTES,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement=UnitOfTime.MINUTES,
                )
            ),
            probatio.Coerce(int),
        ),
    }
)


class WebControlProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a WMS WebControl pro hub."""

    VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> WebControlProOptionsFlow:
        """Return the options flow."""
        return WebControlProOptionsFlow()

    @override
    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Handle the DHCP discovery step."""
        unique_id = format_mac(discovery_info.macaddress)
        await self.async_set_unique_id(unique_id)

        entry = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, unique_id
        )
        if entry:
            if entry.source == SOURCE_IGNORE:
                return self.async_abort(reason="already_configured")
            try:
                ipaddress.ip_address(entry.data[CONF_HOST])
            except ValueError:
                # A name-based host stays as it is.
                return self.async_abort(reason="already_configured")
            self._abort_if_unique_id_configured(updates={CONF_HOST: discovery_info.ip})

        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if not entry.unique_id and entry.data[CONF_HOST] in (
                discovery_info.hostname,
                discovery_info.ip,
            ):
                self.hass.config_entries.async_update_entry(entry, unique_id=unique_id)
                return self.async_abort(reason="already_configured")

        return await self.async_step_user()

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the user-based step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match(user_input)
            host = user_input[CONF_HOST]
            hub = WebControlPro(host, async_get_clientsession(self.hass))
            try:
                pong = await hub.ping()
                if pong:
                    await hub.refresh()
            except WebControlProError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                if not pong:
                    errors["base"] = "cannot_connect"
                elif self._is_configured_hub(hub):
                    return self.async_abort(reason="already_configured")
                else:
                    return self.async_create_entry(title=host, data=user_input)

        if self.source == SOURCE_DHCP:
            discovery_info: DhcpServiceInfo = self.init_data
            data_values = {CONF_HOST: discovery_info.ip}
        else:
            data_values = {CONF_HOST: SUGGESTED_HOST}

        self.context["title_placeholders"] = data_values
        data_schema = self.add_suggested_values_to_schema(
            STEP_USER_DATA_SCHEMA, data_values
        )
        return self.async_show_form(
            step_id="user", data_schema=data_schema, errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a change of the host of the hub."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST]
            if any(
                other.entry_id != entry.entry_id and other.data[CONF_HOST] == host
                for other in self.hass.config_entries.async_entries(DOMAIN)
            ):
                return self.async_abort(reason="already_configured")
            hub = WebControlPro(host, async_get_clientsession(self.hass))
            try:
                pong = await hub.ping()
                if pong:
                    await hub.refresh()
            except WebControlProError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                if not pong:
                    errors["base"] = "cannot_connect"
                elif self._is_other_hub(entry, hub):
                    errors["base"] = "wrong_device"
                else:
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_HOST: host}
                    )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, {CONF_HOST: entry.data[CONF_HOST]}
            ),
            errors=errors,
        )

    def _entry_identifiers(self, entry: ConfigEntry) -> set[str]:
        """Return the identifiers of the destinations and rooms of an entry.

        The hub has no serial number in its API. The devices that an entry
        created are known without a connection and even if it is not loaded.
        """
        return {
            identifier
            for device in dr.async_entries_for_config_entry(
                dr.async_get(self.hass), entry.entry_id
            )
            for domain, identifier in device.identifiers
            if domain == DOMAIN and identifier != entry.entry_id
        }

    def _is_configured_hub(self, hub: WebControlPro) -> bool:
        """Return True if an entry already has a destination or room of the hub."""
        identifiers = hub_identifiers(hub)
        return any(
            not identifiers.isdisjoint(self._entry_identifiers(entry))
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        )

    def _is_other_hub(self, entry: ConfigEntry, hub: WebControlPro) -> bool:
        """Return True if the hub has nothing in common with the entry."""
        known = self._entry_identifiers(entry)
        return bool(known) and known.isdisjoint(hub_identifiers(hub))


class WebControlProOptionsFlow(OptionsFlowWithReload):
    """Handle the options of a hub, a change reloads the entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the only step."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
