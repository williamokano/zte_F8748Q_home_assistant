"""Setup in the user interface."""

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import CannotConnect, LoginRejected, Network, RouterError, RouterLocked, Snapshot
from .const import CONF_NETWORKS, CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL, DOMAIN, MAX_POLL_INTERVAL
from .coordinator import ZteConfigEntry
from .session import create_client, create_http_session
from .switch import describe

_LOGGER = logging.getLogger(__name__)

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_MINUTES = NumberSelector(
    NumberSelectorConfig(
        min=0, max=MAX_POLL_INTERVAL, step=1, unit_of_measurement="min", mode=NumberSelectorMode.BOX
    )
)


def _login_schema(username: str) -> dict[vol.Marker, Any]:
    return {vol.Required(CONF_USERNAME, default=username): str, vol.Required(CONF_PASSWORD): _PASSWORD}


def _networks_schema(networks: Mapping[str, Network], selected: list[str]) -> vol.Schema:
    options = [
        SelectOptionDict(value=slot, label=_label(network))
        for slot, network in networks.items()
        if not network.locked_by
    ]
    offered = {option["value"] for option in options}
    selector = SelectSelector(
        SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
    )
    default = [slot for slot in selected if slot in offered]
    return vol.Schema({vol.Required(CONF_NETWORKS, default=default): selector})


def _label(network: Network) -> str:
    notes = ["on" if network.enabled else "off"]
    if not network.has_password:
        notes.append("open, no password")
    return f"{describe(network)}: {', '.join(notes)}"


async def _try_login(hass: HomeAssistant, data: Mapping[str, Any]) -> tuple[Snapshot | None, dict[str, str]]:
    """Read the router once. Returns the errors for the form if that fails."""
    http = create_http_session(hass, auto_cleanup=False)
    try:
        return await create_client(http, data).fetch(), {}
    except LoginRejected:
        error = "invalid_auth"
    except RouterLocked:
        error = "locked"
    except CannotConnect as err:
        _LOGGER.debug("Setup failed: %s", err)
        error = "cannot_connect"
    except RouterError as err:
        _LOGGER.warning("Unexpected answer from the router: %s", err)
        error = "unexpected_answer"
    finally:
        http.detach()
    return None, {"base": error}


class ZteConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a router."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._snapshot: Snapshot | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ZteConfigEntry) -> ZteOptionsFlow:
        """Return the flow behind "Configure"."""
        return ZteOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the address and login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip().removeprefix("https://").removeprefix("http://").rstrip("/")
            self._data = {**user_input, CONF_HOST: host}
            self._async_abort_entries_match({CONF_HOST: host})
            self._snapshot, errors = await _try_login(self.hass, self._data)
            if self._snapshot is not None:
                return await self.async_step_networks()
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=self._data.get(CONF_HOST, "192.168.1.1")): str,
                **_login_schema(self._data.get(CONF_USERNAME, "admin")),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_networks(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask which networks Home Assistant may switch."""
        assert self._snapshot is not None  # set by the step before
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_NETWORKS]:
                return self.async_create_entry(
                    title=f"ZTE {self._snapshot.device.model}", data=self._data, options=user_input
                )
            errors["base"] = "no_networks"
        # Nothing is preselected, so that no network is exposed by mistake.
        schema = _networks_schema(self._snapshot.networks, [])
        return self.async_show_form(step_id="networks", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start after the router refused the login."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the new login."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            snapshot, errors = await _try_login(self.hass, {**entry.data, **user_input})
            if snapshot is not None:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        username = (user_input or entry.data)[CONF_USERNAME]
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema(_login_schema(username)), errors=errors
        )


class ZteOptionsFlow(OptionsFlowWithReload):
    """Changes which networks Home Assistant may switch, and how often it reads them."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the networks from the last refresh, which saves a login."""
        entry: ZteConfigEntry = self.config_entry
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_NETWORKS]:
                minutes = int(user_input[CONF_POLL_INTERVAL])  # the form returns a float
                return self.async_create_entry(data={**user_input, CONF_POLL_INTERVAL: minutes})
            errors["base"] = "no_networks"
        current = {**entry.options, **(user_input or {})}
        interval = current.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        schema = _networks_schema(entry.runtime_data.data.networks, current[CONF_NETWORKS]).extend(
            {vol.Required(CONF_POLL_INTERVAL, default=interval): _MINUTES}
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
