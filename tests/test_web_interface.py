"""Tests for the repair issue and the option of the web interface of the hub."""

import asyncio

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wms_webcontrol_pro.const import (
    CONF_POLL_INTERVAL,
    CONF_WEB_INTERFACE_FALLBACK,
    DOMAIN,
    ISSUE_TRACKER,
)
from pywmswebcontrolpro.web_interface import MAX_FAILURES
from pywmswebcontrolpro.webcontrol import WebControlPro

from .conftest import ENTRY_ID, WEB_INTERFACE_URL, FakeGateway
from .helpers import setup_config_entry, unload_config_entry

SLAT_DEST_ID = 45319
ISSUE_ID = f"web_interface_{ENTRY_ID}"
BUSY = {"errors": [0x50005]}

pytestmark = pytest.mark.parametrize(
    "gateway", [("config_prod_slat_drive.json",)], indirect=True
)


@pytest.fixture
def web_interface_entry(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Return the config entry with the web interface turned on."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_WEB_INTERFACE_FALLBACK: True}
    )
    return mock_config_entry


async def _fail_repeatedly(entry: MockConfigEntry, gateway: FakeGateway) -> None:
    """Request the status until the library reports the web interface."""
    gateway.queue_status(SLAT_DEST_ID, BUSY)
    for _ in range(MAX_FAILURES):
        await entry.runtime_data.coordinator.async_refresh_destination(SLAT_DEST_ID)


async def _set_option(hass: HomeAssistant, enabled: bool) -> None:
    """Change the option in its dialog, which reloads the entry."""
    result = await hass.config_entries.options.async_init(ENTRY_ID)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_WEB_INTERFACE_FALLBACK: enabled}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def _web_requests(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(
        WEB_INTERFACE_URL.match(str(url)) is not None
        for _, url, _, _ in aioclient_mock.mock_calls
    )


async def test_rejected_web_interface_creates_an_issue(
    hass: HomeAssistant,
    web_interface_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
) -> None:
    """The issue names the reason and where to report it, but not the host."""
    assert await setup_config_entry(hass, web_interface_entry)
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None

    await _fail_repeatedly(web_interface_entry, gateway)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert not issue.is_fixable
    assert issue.learn_more_url == ISSUE_TRACKER
    assert issue.translation_placeholders == {
        "name": "WebControl",
        "problem": "Request to /info failed: HTTP status 400",
        "issue_tracker": ISSUE_TRACKER,
    }


async def test_issue_goes_when_the_web_interface_works_again(
    hass: HomeAssistant,
    web_interface_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await setup_config_entry(hass, web_interface_entry)
    await _fail_repeatedly(web_interface_entry, gateway)
    monkeypatch.setattr(WebControlPro, "web_interface_problem", None)

    coordinator = web_interface_entry.runtime_data.coordinator
    await coordinator.async_refresh_destination(SLAT_DEST_ID)

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_issue_goes_with_the_entry(
    hass: HomeAssistant,
    web_interface_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
) -> None:
    assert await setup_config_entry(hass, web_interface_entry)
    await _fail_repeatedly(web_interface_entry, gateway)

    assert await unload_config_entry(hass, web_interface_entry)

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_web_interface_is_only_used_with_the_option(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Neither the setup nor a busy answer uses it before the option is on."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _fail_repeatedly(mock_config_entry, gateway)
    assert _web_requests(aioclient_mock) == 0

    await _set_option(hass, True)

    # Turning the option on is enough to read the key.
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _web_requests(aioclient_mock) > 0
    await _fail_repeatedly(mock_config_entry, gateway)
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is not None

    await _set_option(hass, False)
    before = _web_requests(aioclient_mock)
    await _fail_repeatedly(mock_config_entry, gateway)

    assert _web_requests(aioclient_mock) == before
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_default_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, gateway: FakeGateway
) -> None:
    assert await setup_config_entry(hass, mock_config_entry, startup_polls=False)

    result = await hass.config_entries.options.async_init(ENTRY_ID)

    assert result["data_schema"]({}) == {
        CONF_WEB_INTERFACE_FALLBACK: False,
        CONF_POLL_INTERVAL: "30",
    }


async def test_key_is_read_in_the_background(
    hass: HomeAssistant,
    web_interface_entry: MockConfigEntry,
    gateway: FakeGateway,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The setup is done while the key is still being read."""
    reading = asyncio.Event()

    async def prepare(hub: WebControlPro) -> bool:
        reading.set()
        await asyncio.Event().wait()
        return True

    monkeypatch.setattr(WebControlPro, "prepare_web_interface", prepare)

    assert await setup_config_entry(hass, web_interface_entry, startup_polls=False)

    await asyncio.wait_for(reading.wait(), 1)
    assert web_interface_entry.state is ConfigEntryState.LOADED
    assert await unload_config_entry(hass, web_interface_entry)
