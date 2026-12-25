"""A switch for each selected WiFi network."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import unique_id
from .api import Network
from .const import DOMAIN
from .coordinator import ZteConfigEntry, ZteCoordinator

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: ZteConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the switches."""
    coordinator = entry.runtime_data
    async_add_entities(NetworkSwitch(coordinator, slot) for slot in sorted(coordinator.managed))


class NetworkSwitch(CoordinatorEntity[ZteCoordinator], SwitchEntity):
    """Turns a WiFi network on and off."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ZteCoordinator, slot: str) -> None:
        super().__init__(coordinator)
        self._slot = slot
        entry = coordinator.config_entry
        device = coordinator.data.device
        self._attr_unique_id = unique_id(entry, slot)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"ZTE {device.model}",
            manufacturer="ZTE",
            model=device.model,
            hw_version=device.hardware,
            sw_version=device.firmware,
            configuration_url=f"https://{entry.data[CONF_HOST]}/",
        )

    @property
    def _network(self) -> Network | None:
        return self.coordinator.data.networks.get(self._slot)

    @property
    def available(self) -> bool:
        """Whether the router still has this network.

        Without polling, nothing would make the switch available again after an error,
        so it keeps the last known state.
        """
        polling = self.coordinator.update_interval is not None
        return (super().available or not polling) and self._network is not None

    @property
    def name(self) -> str:
        """Names are not unique on the router, so add the band and the slot."""
        return describe(self._network) if self._network else self._slot

    @property
    def is_on(self) -> bool | None:
        """Whether the network is on."""
        return self._network.enabled if self._network else None

    @property
    def icon(self) -> str:
        """The icon for the state."""
        return "mdi:wifi" if self.is_on else "mdi:wifi-off"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """More about the network."""
        if (network := self._network) is None:
            return None
        return {
            "slot": network.slot,
            "ssid": network.ssid,
            "band": network.band,
            "security": network.security,
            "hidden": network.hidden,
            "radio_on": network.radio_on,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the network on."""
        await self.coordinator.async_set_enabled(self._slot, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the network off."""
        await self.coordinator.async_set_enabled(self._slot, False)


def describe(network: Network) -> str:
    """Return a name such as "Guest 2.4 GHz (AP3)"."""
    band = network.band.replace("GHz", " GHz")
    return " ".join(part for part in (network.ssid, band, f"({network.slot})") if part)
