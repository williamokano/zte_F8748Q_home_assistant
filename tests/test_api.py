"""Tests for the client."""

import asyncio
import logging
from collections.abc import AsyncIterator

import aiohttp
import pytest
from pytest_socket import SocketConnectBlockedError

from custom_components.zte_f8748q.api import (
    CannotConnect,
    Client,
    LoginRejected,
    RouterError,
    RouterLocked,
    SessionLost,
)

from .fake_router import CHALLENGE, PASSWORD, TOKEN, USERNAME, FakeRouter


@pytest.fixture
async def http(router: FakeRouter) -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=False), cookie_jar=aiohttp.CookieJar(unsafe=True)
    ) as session:
        yield session


@pytest.fixture
def client(http: aiohttp.ClientSession, router: FakeRouter) -> Client:
    return Client(http, router.host, USERNAME, PASSWORD)


async def test_fetch(client: Client, router: FakeRouter) -> None:
    snapshot = await client.fetch()
    assert snapshot.device.tested
    assert list(snapshot.networks) == ["AP1", "AP3", "AP5", "AP6"]
    guest = snapshot.networks["AP3"]
    assert (guest.ssid, guest.band, guest.enabled, guest.radio_on) == ("Guest & co", "2.4GHz", False, True)
    assert guest.has_password
    assert not snapshot.networks["AP6"].has_password
    assert not snapshot.networks["AP6"].radio_on
    assert router.logins == 1


async def test_locked_networks(client: Client, router: FakeRouter) -> None:
    router.mlo_ssid = "2"
    networks = (await client.fetch()).networks
    assert {slot: n.locked_by for slot, n in networks.items()} == {
        "AP1": None,
        "AP3": None,
        "AP5": "band steering",
        "AP6": "MLO",
    }
    with pytest.raises(RouterError, match="band steering"):
        await client.set_enabled("AP5", False)
    assert router.writes == []


async def test_switch(client: Client, router: FakeRouter) -> None:
    networks = await client.set_enabled("AP3", True)
    assert networks["AP3"].enabled
    assert router.ap("AP3")["Enable"] == "1"
    await client.set_enabled("AP3", True)  # already on
    assert len(router.writes) == 1
    await client.set_enabled("AP3", False)
    assert router.ap("AP3")["Enable"] == "0"


async def test_unknown_network(client: Client) -> None:
    with pytest.raises(RouterError, match="AP99"):
        await client.set_enabled("AP99", True)


async def test_ignored_write(client: Client, router: FakeRouter) -> None:
    router.ignore_writes = True
    with pytest.raises(RouterError, match="did not apply"):
        await client.set_enabled("AP3", True)
    assert len(router.writes) == 1


async def test_failed_read_back(client: Client, router: FakeRouter) -> None:
    router.fail_reads_after_write = True
    with pytest.raises(RouterError, match="reading it back failed"):
        await client.set_enabled("AP3", True)


async def test_rejected_login_is_not_repeated(client: Client, router: FakeRouter) -> None:
    router.password = "changed"
    for _ in range(3):
        with pytest.raises(LoginRejected, match="wrong password"):
            await client.fetch()
    assert router.logins == 1


async def test_locked_router(client: Client, router: FakeRouter) -> None:
    router.locked = 60
    with pytest.raises(RouterLocked) as err:
        await client.fetch()
    assert err.value.seconds == 60
    assert router.logins == 0
    router.locked = 0
    await client.fetch()


async def test_logout_after_error(client: Client, router: FakeRouter) -> None:
    router.in_use = True
    with pytest.raises(RouterError, match="someone else"):
        await client.fetch()
    assert not router.logged_in


@pytest.mark.parametrize("page", [1, 2, 3])
async def test_switch_after_lost_session(client: Client, router: FakeRouter, page: int) -> None:
    """Pages 1 and 2 are opened before the change is sent, and page 3 after it."""
    router.lose_session_at = [page]
    assert (await client.set_enabled("AP3", True))["AP3"].enabled
    assert len(router.writes) == 1  # never sent twice
    assert router.logins == 2


async def test_fetch_after_two_lost_sessions(client: Client, router: FakeRouter) -> None:
    router.lose_session_at = [1, 2]
    assert (await client.fetch()).networks
    assert router.logins == 3


async def test_gives_up_after_three_lost_sessions(client: Client, router: FakeRouter) -> None:
    router.in_use = True
    with pytest.raises(RouterError, match="someone else"):
        await client.fetch()
    assert router.logins == 3


async def test_switch_takes_over(client: Client, router: FakeRouter) -> None:
    router.in_use = True
    assert (await client.set_enabled("AP3", True))["AP3"].enabled
    assert (router.takeovers, router.logins, len(router.writes)) == (1, 1, 1)
    await client.set_enabled("AP3", False)  # nobody to take over from
    assert router.takeovers == 1


async def test_reading_never_takes_over(client: Client, router: FakeRouter) -> None:
    router.in_use = True
    with pytest.raises(SessionLost):
        await client.fetch()
    assert router.takeovers == 0


async def test_refused_takeover(client: Client, router: FakeRouter) -> None:
    router.in_use = router.refuse_takeover = True
    with pytest.raises(SessionLost):
        await client.set_enabled("AP3", True)
    assert router.logins == 3
    assert router.writes == []


async def test_unreachable(http: aiohttp.ClientSession) -> None:
    with pytest.raises(CannotConnect):
        await Client(http, "127.0.0.1:1", USERNAME, PASSWORD).fetch()


async def test_calls_wait_for_each_other(client: Client, router: FakeRouter) -> None:
    await asyncio.gather(client.fetch(), client.set_enabled("AP3", True), client.fetch())
    assert router.logins == 3  # the fake router reports overlapping sessions


async def test_logs_have_no_secrets(client: Client, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, "custom_components.zte_f8748q"):
        await client.set_enabled("AP3", True)
    logs = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("custom_components"))
    assert "Changing" in logs
    for secret in (PASSWORD, TOKEN, CHALLENGE):
        assert secret not in logs


async def test_real_networks_are_blocked(http: aiohttp.ClientSession) -> None:
    """Guards the block that keeps tests away from real routers."""
    with pytest.raises(SocketConnectBlockedError):
        await http.get("https://192.0.2.1/")
