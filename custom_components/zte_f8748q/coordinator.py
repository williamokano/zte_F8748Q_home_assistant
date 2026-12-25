"""Refreshing the state, and the only path for changes."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Client, LoginRejected, RouterError, RouterLocked, Snapshot
from .const import CONF_NETWORKS, DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type ZteConfigEntry = ConfigEntry[ZteCoordinator]


class ZteCoordinator(DataUpdateCoordinator[Snapshot]):
    """Reads the router for all entities."""

    config_entry: ZteConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ZteConfigEntry, client: Client) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self._client = client
        self.managed: frozenset[str] = frozenset(entry.options[CONF_NETWORKS])

    async def _async_update_data(self) -> Snapshot:
        try:
            return await self._client.fetch()
        except LoginRejected as err:
            # Stops the refreshes until the user enters a new password.
            raise ConfigEntryAuthFailed(str(err)) from err
        except RouterLocked as err:
            raise UpdateFailed(str(err), retry_after=err.seconds) from err
        except RouterError as err:
            raise UpdateFailed(str(err)) from err

    async def async_set_enabled(self, slot: str, enabled: bool) -> None:
        """Turn a network on or off. Refuses networks that the user didn't select."""
        if slot not in self.managed:
            raise HomeAssistantError(f"{slot} is not managed by Home Assistant")
        try:
            networks = await self._client.set_enabled(slot, enabled)
        except LoginRejected as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"The router refused the login: {err}") from err
        except RouterLocked as err:
            raise HomeAssistantError(f"Could not switch {slot}: {err}") from err
        except RouterError as err:
            # The change may have been made, so find out.
            await self.async_request_refresh()
            raise HomeAssistantError(f"Could not switch {slot}: {err}") from err
        self.async_set_updated_data(Snapshot(self.data.device, networks))
