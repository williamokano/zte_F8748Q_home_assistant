"""Sessions with the router.

The router has no documented API: this sends the same requests as its web pages.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any
from urllib.parse import quote

import aiohttp
from cryptography.hazmat.primitives.asymmetric import rsa
from yarl import URL

from .crypto import find_public_key, sign
from .models import (
    CannotConnect,
    Device,
    LoginRejected,
    Network,
    RouterError,
    RouterLocked,
    SessionLost,
    Snapshot,
)
from .parser import Objects, find, parse_objects, parse_xml

_LOGGER = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=30)
_LOGOUT_TIMEOUT = 10
_CONFIRM_ATTEMPTS = 5
_SESSION_ATTEMPTS = 3

_PREFIX = "DEV.WIFI."
_WIFI_PAGE = "wlanBasic"
_WIFI_ENDPOINT = "wlan_wlansssidconf_lua.lua"
_RADIO_ENDPOINT = "wlan_wlanbasicadconf_lua.lua"

_TOKEN = re.compile(r'_sessionTmpToken\s*=\s*"((?:\\x[0-9a-fA-F]{2})+)"')

# In the page that a login gets while another address is logged in: the session to end.
_OTHER_SESSION = re.compile(r'name="preempt_sessid"\s+value="?([0-9A-Za-z]+)')

# The slots that MLO controls, by the value of MLOSSID.
_MLO_SLOTS = {
    "1": ("AP5", "AP9"),
    "2": ("AP6", "AP10"),
    "3": ("AP5", "AP9", "AP6", "AP10"),
    "4": ("AP7", "AP11"),
    "5": ("AP5", "AP9", "AP7", "AP11"),
}

type _Fields = Sequence[tuple[str, str]]


class Client:
    """Reads and switches the router's WiFi networks.

    Every call is one session: it logs in and logs out. Calls wait for each other.
    The router serves one user at a time. If it is someone else, reading fails with
    SessionLost, while switching ends the other session. If the session is lost, the
    call starts over with a new one, a few times.

    The HTTP session must belong to this client only, accept cookies from IP
    addresses and not verify the certificate, which is self-signed.
    """

    confirm_interval = 2.0  # seconds
    session_interval = 2.0

    def __init__(self, http: aiohttp.ClientSession, host: str, username: str, password: str) -> None:
        self._http = http
        self._base = f"https://{host}/"
        self._username = username
        self._password = password
        self._lock = asyncio.Lock()
        self._rejected: LoginRejected | None = None

    async def fetch(self) -> Snapshot:
        """Read the device and all networks."""

        async def read(session: _Session) -> Snapshot:
            return Snapshot(await session.device(), await session.networks())

        return await self._run(read)

    async def set_enabled(self, slot: str, enabled: bool) -> dict[str, Network]:
        """Turn a network on or off, and return all networks once that is visible."""
        # Starting over is safe: it reads the state first, and only sends what is still needed.
        return await self._run(
            lambda session: session.set_enabled(slot, enabled, self.confirm_interval), take_over=True
        )

    async def _run[T](self, call: Callable[[_Session], Awaitable[T]], *, take_over: bool = False) -> T:
        for attempt in range(1, _SESSION_ATTEMPTS + 1):
            try:
                async with self._session() as session:
                    if take_over:
                        await session.take_over()
                    return await call(session)
            except SessionLost as err:
                if attempt == _SESSION_ATTEMPTS:
                    raise
                _LOGGER.debug("Attempt %d: %s", attempt, err)
            await asyncio.sleep(self.session_interval)
        raise AssertionError("unreachable")

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[_Session]:
        async with self._lock:
            # The router locks after repeated failures, so never send a login again
            # that it already refused.
            if self._rejected is not None:
                raise LoginRejected(str(self._rejected))
            session = _Session(self._http, self._base)
            try:
                await session.login(self._username, self._password)
            except LoginRejected as err:
                self._rejected = err
                raise
            try:
                yield session
            finally:
                await session.logout()


class _Session:
    """One login."""

    def __init__(self, http: aiohttp.ClientSession, base: str) -> None:
        self._http = http
        self._base = base
        self._key: rsa.RSAPublicKey | None = None

    async def login(self, username: str, password: str) -> None:
        self._http.cookie_jar.clear()
        self._key = find_public_key(await self._request("GET", []))
        state = await self._login_state()
        if (seconds := int(state.get("lockingTime") or 0)) > 0:
            raise RouterLocked(seconds)
        challenge = parse_xml(await self._get("loginData", "login_token")).text
        if not challenge:
            raise RouterError("the router returned an empty login token")
        reply = await self._request(
            "POST",
            _query("loginData", "login_entry"),
            _encode(
                [
                    ("action", "login"),
                    ("Username", username),
                    ("Password", hashlib.sha256((password + challenge).encode()).hexdigest()),
                    ("_sessionTOKEN", state.get("sess_token", "")),
                ]
            ),
        )
        result = _parse_json(reply)
        if not result.get("login_need_refresh"):
            raise LoginRejected(
                result.get("loginErrMsg") or result.get("promptMsg") or "the router refused the login"
            )
        _LOGGER.debug("Logged in")

    async def take_over(self) -> None:
        """End the session of another address, if there is one, as the router's page offers."""
        if (other := _OTHER_SESSION.search(await self._request("GET", []))) is None:
            return
        _LOGGER.info("Ending the session of another user of the router")
        reply = await self._request(
            "POST",
            _query("loginData", "login_preempt"),
            _encode([("preempt_sessid", other[1]), ("action", "preempt")]),
        )
        if not _parse_json(reply).get("login_need_refresh"):
            raise SessionLost("the router did not end the session of another user")

    async def logout(self) -> None:
        """Log out. A failure is harmless: the router ends the session by itself."""
        try:
            async with asyncio.timeout(_LOGOUT_TIMEOUT):
                state = await self._login_state()
                form = [("IF_LogOff", "1"), ("_sessionTOKEN", state.get("sess_token", ""))]
                await self._request("POST", _query("loginData", "logout_entry"), _encode(form))
        except (RouterError, TimeoutError) as err:
            _LOGGER.debug("Logout failed: %s", err)
        else:
            _LOGGER.debug("Logged out")

    async def device(self) -> Device:
        await self._open_page("statusMgr")
        info = find(await self._read("devmgr_statusmgr_lua.lua"), "OBJ_DEVINFO_ID", "IGD")
        if not info.get("SoftwareVer"):
            raise RouterError("the router did not report its firmware version")
        return Device(info.get("ModelName", ""), info.get("HardwareVer", ""), info["SoftwareVer"])

    async def networks(self) -> dict[str, Network]:
        await self._open_page(_WIFI_PAGE)
        config = await self._read(_WIFI_ENDPOINT)
        radios = await self._read(_RADIO_ENDPOINT)
        networks = {}
        for ap in config.get("OBJ_WLANAP_ID", []):
            slot = ap.get("_InstID", "").removeprefix(_PREFIX)
            radio = find(radios, "OBJ_WLANSETTING_ID", ap.get("WLANViewName", ""))
            networks[slot] = Network(
                slot=slot,
                ssid=ap.get("ESSID", ""),
                band=radio.get("Band", ""),
                enabled=ap.get("Enable") == "1",
                hidden=ap.get("ESSIDHideEnable") == "1",
                security=ap.get("WebSecType", ""),
                radio_on=radio.get("RadioStatus") == "1",
                locked_by=_locked_by(config, slot),
            )
        if not networks:
            raise RouterError("the router returned no WiFi networks")
        return networks

    async def set_enabled(self, slot: str, enabled: bool, interval: float) -> dict[str, Network]:
        networks = await self.networks()
        if (current := networks.get(slot)) is None:
            raise RouterError(f"the router has no WiFi network {slot}")
        if current.locked_by:
            raise RouterError(f"{slot} can't be switched while {current.locked_by} is on")
        if current.enabled == enabled:
            return networks

        # These two fields are what the switch in the router's page sends.
        await self._apply(
            _WIFI_PAGE, _WIFI_ENDPOINT, [("Enable", "1" if enabled else "0"), ("_InstID", _PREFIX + slot)]
        )

        # The router can accept a change without applying it, so read it back.
        want = replace(current, enabled=enabled)
        for attempt in range(1, _CONFIRM_ATTEMPTS + 1):
            error: RouterError | None = None
            try:
                networks = await self.networks()
                if networks.get(slot) == want:
                    return networks
            except SessionLost:
                raise
            except RouterError as err:
                error = err
            _LOGGER.debug("Change of %s not visible yet, attempt %d: %s", slot, attempt, error)
            if attempt < _CONFIRM_ATTEMPTS:
                await asyncio.sleep(interval)
        if error is not None:
            raise RouterError(f"{slot} was switched, but reading it back failed: {error}") from error
        raise RouterError(f"the router accepted the change of {slot}, but did not apply it as expected")

    async def _open_page(self, view: str) -> str:
        """Open a page, so that the router serves its data, and return its token."""
        page = await self._get("menuView", view, [("Menu3Location", "0")])
        if (match := _TOKEN.search(page)) is None:
            raise SessionLost("the router gave no access, probably because someone else is logged in")
        return bytes.fromhex(match[1].replace("\\x", "")).decode()

    async def _read(self, tag: str) -> Objects:
        """Read a data endpoint. Its page must be open."""
        return parse_objects(await self._get("menuData", tag))

    async def _apply(self, view: str, tag: str, fields: _Fields) -> None:
        assert self._key is not None  # set by login
        token = await self._open_page(view)
        # Names only: values may be secret.
        _LOGGER.debug("Changing %s: %s", tag, [name for name, _ in fields])
        body = _encode([("IF_ACTION", "Apply"), *fields, ("_sessionTOKEN", token)])
        try:
            reply = await self._request(
                "POST", _query("menuData", tag), body, {"Check": sign(self._key, body)}
            )
        except RouterError as err:
            raise RouterError(f"no clear reply, so the change may have been made: {err}") from err
        parse_objects(reply)

    async def _login_state(self) -> dict[str, Any]:
        return _parse_json(await self._request("GET", _query("loginData", "login_entry")))

    async def _get(self, kind: str, tag: str, extra: _Fields = ()) -> str:
        now = str(time.time_ns() // 1_000_000)
        return await self._request("GET", [*_query(kind, tag), *extra, ("_", now)])

    async def _request(
        self, method: str, params: _Fields, body: str | None = None, headers: dict[str, str] | None = None
    ) -> str:
        url = URL(self._base + (f"?{_encode(params)}" if params else ""), encoded=True)
        headers = dict(headers or {})
        if body is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        try:
            async with self._http.request(
                method,
                url,
                data=body.encode() if body is not None else None,
                headers=headers,
                timeout=_TIMEOUT,
            ) as response:
                text = await response.text(errors="replace")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(f"can't reach the router: {err or type(err).__name__}") from err
        _LOGGER.debug(
            "%s %s: %d, %d characters", method, dict(params).get("_tag"), response.status, len(text)
        )
        if response.status != 200:
            raise RouterError(f"the router answered with status {response.status}")
        return text


def _locked_by(config: Objects, slot: str) -> str | None:
    """Return the feature for which the router's page refuses changes to a slot."""
    if slot in ("AP5", "AP9") and any(
        m.get("EnBandSteer") == "1" for m in config.get("OBJ_MAP_MASTER_ID", [])
    ):
        return "band steering"
    for mlo in config.get("OBJ_WLANMLO_ID", []):
        if mlo.get("MloEnable") == "1" and slot in _MLO_SLOTS.get(mlo.get("MLOSSID", ""), ()):
            return "MLO"
    return None


def _query(kind: str, tag: str) -> list[tuple[str, str]]:
    return [("_type", kind), ("_tag", tag)]


def _encode(fields: _Fields) -> str:
    # Spaces must be %20, not "+".
    return "&".join(f"{name}={quote(value, safe='')}" for name, value in fields)


def _parse_json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except ValueError as err:
        raise RouterError("unexpected reply to the login") from err
    if not isinstance(data, dict):
        raise RouterError("unexpected reply to the login")
    return data
