"""Tests for the repair issue about the direction of awnings."""

import pytest
from homeassistant.components.cover import DOMAIN as COVER_DOMAIN, CoverDeviceClass
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wms_webcontrol_pro.const import DOMAIN

from .conftest import ENTRY_ID, HOST
from .helpers import remove_config_entry

AWNING_SETUP = ("config_prod_awning_valance.json", "status_prod_valance.json")
ISSUE_ID = f"awning_direction_{ENTRY_ID}"


def _entry(minor_version: int) -> MockConfigEntry:
    """Return a config entry of the given minor version."""
    return MockConfigEntry(
        title="WebControl",
        entry_id=ENTRY_ID,
        domain=DOMAIN,
        data={"host": HOST},
        minor_version=minor_version,
    )


def _register_cover(
    hass: HomeAssistant, entry: MockConfigEntry, device_class: CoverDeviceClass
) -> None:
    """Register a cover that an earlier setup of the entry created."""
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        COVER_DOMAIN,
        DOMAIN,
        "58717",
        config_entry=entry,
        original_device_class=device_class,
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up an entry that is added already."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_existing_entry_with_an_awning_gets_the_issue(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """The owner of an awning that was set up before is told about the swap."""
    entry = _entry(minor_version=1)
    _register_cover(hass, entry, CoverDeviceClass.AWNING)

    await _setup(hass, entry)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None
    assert issue.is_fixable
    assert issue.is_persistent
    assert issue.translation_placeholders == {"name": "WebControl"}
    assert entry.minor_version == 2


@pytest.mark.parametrize(
    ("minor_version", "device_class"),
    [(1, CoverDeviceClass.SHUTTER), (2, CoverDeviceClass.AWNING)],
    ids=["no_awning", "new_entry"],
)
@pytest.mark.usefixtures("gateway")
async def test_other_entries_get_no_issue(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    minor_version: int,
    device_class: CoverDeviceClass,
) -> None:
    """Entries without an awning and entries of this version have nothing to check."""
    entry = _entry(minor_version)
    _register_cover(hass, entry, device_class)

    await _setup(hass, entry)

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_confirmed_issue_does_not_come_back(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """The issue is shown once, a reload after the confirmation adds none."""
    assert await async_setup_component(hass, "repairs", {})
    entry = _entry(minor_version=1)
    _register_cover(hass, entry, CoverDeviceClass.AWNING)
    await _setup(hass, entry)
    manager = repairs_flow_manager(hass)

    result = await manager.async_init(DOMAIN, data={"issue_id": ISSUE_ID})
    assert result["type"] is FlowResultType.FORM
    result = await manager.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.parametrize("gateway", [AWNING_SETUP], indirect=True)
@pytest.mark.usefixtures("gateway")
async def test_removing_the_entry_removes_the_issue(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """No issue stays behind for an entry that is gone."""
    entry = _entry(minor_version=1)
    _register_cover(hass, entry, CoverDeviceClass.AWNING)
    await _setup(hass, entry)

    await remove_config_entry(hass, entry)

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None
