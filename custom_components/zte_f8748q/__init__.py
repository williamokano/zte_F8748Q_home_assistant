"""The ZTE F8748Q integration."""

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .coordinator import ZteConfigEntry, ZteCoordinator
from .session import create_client, create_http_session

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: ZteConfigEntry) -> bool:
    """Set up a router."""
    coordinator = ZteCoordinator(hass, entry, create_client(create_http_session(hass), entry.data))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    device = coordinator.data.device
    if not device.tested:
        _LOGGER.warning(
            "This integration was never tried on model %s, hardware %s, firmware %s. "
            "Switching networks may fail or behave differently",
            device.model,
            device.hardware,
            device.firmware,
        )

    # Remove the entities of networks that are no longer selected.
    registry = er.async_get(hass)
    wanted = {unique_id(entry, slot) for slot in coordinator.managed}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in wanted:
            registry.async_remove(entity.entity_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZteConfigEntry) -> bool:
    """Unload a router."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def unique_id(entry: ZteConfigEntry, slot: str) -> str:
    """Return the unique ID of a network's switch, which survives a rename."""
    return f"{entry.entry_id}_{slot}"
