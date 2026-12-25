"""Tests for the repair issue and the option of the web interface of the hub."""

import asyncio

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wms_webcontrol_pro.const import (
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


async def _fail_repeatedly(entry: MockConfigEntry, gateway: FakeGateway) -> None:
    """Request the status until the library reports the web interface."""
    gateway.queue_status(SLAT_DEST_ID, BUSY)
    for _ in range(MAX_FAILURES):
        await entry.runtime_data.coordinator.async_refresh_destination(SLAT_DEST_ID)


def _web_requests(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(
        WEB_INTERFACE_URL.match(str(url)) is not None
        for _, url, _, _ in aioclient_mock.mock_calls
    )


async def test_rejected_web_interface_creates_an_issue(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
) -> None:
    """The issue names the reason and where to report it, but not the host."""
    assert await setup_config_entry(hass, mock_config_entry)
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None

    await _fail_repeatedly(mock_config_entry, gateway)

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
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await setup_config_entry(hass, mock_config_entry)
    await _fail_repeatedly(mock_config_entry, gateway)
    monkeypatch.setattr(WebControlPro, "web_interface_problem", None)

    coordinator = mock_config_entry.runtime_data.coordinator
    await coordinator.async_refresh_destination(SLAT_DEST_ID)

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_issue_goes_with_the_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
) -> None:
    assert await setup_config_entry(hass, mock_config_entry)
    await _fail_repeatedly(mock_config_entry, gateway)

    assert await unload_config_entry(hass, mock_config_entry)

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_option_switches_the_web_interface_off(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    issue_registry: ir.IssueRegistry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The change reloads the entry, then only the API is asked."""
    assert await setup_config_entry(hass, mock_config_entry)
    await _fail_repeatedly(mock_config_entry, gateway)

    result = await hass.config_entries.options.async_init(ENTRY_ID)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert result["data_schema"]({}) == {CONF_WEB_INTERFACE_FALLBACK: True}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_WEB_INTERFACE_FALLBACK: False}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == {CONF_WEB_INTERFACE_FALLBACK: False}

    before = _web_requests(aioclient_mock)
    await _fail_repeatedly(mock_config_entry, gateway)

    assert before
    assert _web_requests(aioclient_mock) == before
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CoreState.running, ConfigEntryState.SETUP_IN_PROGRESS),
        (CoreState.starting, ConfigEntryState.LOADED),
    ],
)
async def test_only_the_start_does_not_wait_for_the_key(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    gateway: FakeGateway,
    monkeypatch: pytest.MonkeyPatch,
    state: CoreState,
    expected: ConfigEntryState,
) -> None:
    """The key is read during the setup, but Home Assistant starts without it."""
    reading = asyncio.Event()
    finish = asyncio.Event()

    async def prepare(hub: WebControlPro) -> bool:
        reading.set()
        await finish.wait()
        return True

    monkeypatch.setattr(WebControlPro, "prepare_web_interface", prepare)
    hass.set_state(state)
    mock_config_entry.add_to_hass(hass)

    setup = hass.async_create_task(
        hass.config_entries.async_setup(mock_config_entry.entry_id)
    )
    await reading.wait()
    done, _ = await asyncio.wait((setup,), timeout=0.5)

    assert mock_config_entry.state is expected
    assert bool(done) is (expected is ConfigEntryState.LOADED)

    finish.set()
    assert await setup
    assert mock_config_entry.state is ConfigEntryState.LOADED
