"""Refreshing the state, and the only path for changes."""

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Client, LoginRejected, RouterError, RouterLocked, SessionLost, Snapshot
from .const import CONF_NETWORKS, CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type ZteConfigEntry = ConfigEntry[ZteCoordinator]


class ZteCoordinator(DataUpdateCoordinator[Snapshot]):
    """Reads the router for all entities."""

    config_entry: ZteConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ZteConfigEntry, client: Client) -> None:
        minutes = entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=minutes) if minutes else None,
        )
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
        except SessionLost as err:
            # Someone else is using the router, which says nothing about the networks.
            if self.data is None:
                raise UpdateFailed(str(err)) from err
            _LOGGER.info("Keeping the last known state: %s", err)
            return self.data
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
        except SessionLost as err:
            raise HomeAssistantError(
                f"Could not switch {slot}: someone else is logged in to the router, such as in its web page. "
                "Log out there and try again"
            ) from err
        except RouterError as err:
            # The change may have been made, so find out.
            await self.async_request_refresh()
            raise HomeAssistantError(f"Could not switch {slot}: {err}") from err
        self.async_set_updated_data(Snapshot(self.data.device, networks))
