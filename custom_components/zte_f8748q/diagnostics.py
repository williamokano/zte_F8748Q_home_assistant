"""Data for bug reports, without the login, the address or network names."""

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import ZteConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ZteConfigEntry) -> dict[str, Any]:
    """Return the diagnostics."""
    coordinator = entry.runtime_data
    return {
        "device": asdict(coordinator.data.device),
        "last_update_success": coordinator.last_update_success,
        "managed": sorted(coordinator.managed),
        "networks": [{**asdict(n), "ssid": "**REDACTED**"} for n in coordinator.data.networks.values()],
    }
