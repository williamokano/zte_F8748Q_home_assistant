"""HTTP session for the router."""

from collections.abc import Mapping
from typing import Any

from aiohttp import ClientSession, CookieJar
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import Client


def create_http_session(hass: HomeAssistant, *, auto_cleanup: bool = True) -> ClientSession:
    """Create a session that is not shared, because it holds the login cookie."""
    return async_create_clientsession(
        hass,
        verify_ssl=False,  # the router's certificate is self-signed
        auto_cleanup=auto_cleanup,
        cookie_jar=CookieJar(unsafe=True),  # by default, cookies from IP addresses are dropped
    )


def create_client(http: ClientSession, data: Mapping[str, Any]) -> Client:
    """Create a client from the settings of a config entry."""
    return Client(http, data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD])
