"""Tests for the integration inside Home Assistant."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.zte_f8748q.const import DOMAIN
from custom_components.zte_f8748q.diagnostics import async_get_config_entry_diagnostics

from .fake_router import PASSWORD, USERNAME, FakeRouter

GUEST = "switch.zte_f8748q_guest_co_2_4_ghz_ap3"


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def switch(hass: HomeAssistant, action: str) -> None:
    await hass.services.async_call("switch", action, {"entity_id": GUEST}, blocking=True)


async def poll(hass: HomeAssistant, router: FakeRouter) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=31))
    await hass.async_block_till_done(wait_background_tasks=True)


def offered(result: dict) -> list[str]:
    selector = next(iter(result["data_schema"].schema.values()))
    return [option["value"] for option in selector.config["options"]]


async def test_setup_flow(hass: HomeAssistant, router: FakeRouter) -> None:
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    login = {"host": f"https://{router.host}/", "username": USERNAME, "password": "wrong"}
    result = await flow.async_configure(result["flow_id"], login)
    assert result["errors"] == {"base": "invalid_auth"}

    result = await flow.async_configure(result["flow_id"], {**login, "host": "127.0.0.1:1"})
    assert result["errors"] == {"base": "cannot_connect"}

    router.locked = 60
    result = await flow.async_configure(result["flow_id"], login)
    assert result["errors"] == {"base": "locked"}
    router.locked = 0

    router.in_use = True
    result = await flow.async_configure(result["flow_id"], {**login, "password": PASSWORD})
    assert result["errors"] == {"base": "unexpected_answer"}
    router.in_use = False

    result = await flow.async_configure(result["flow_id"], {**login, "password": PASSWORD})
    assert result["step_id"] == "networks"
    assert offered(result) == ["AP1", "AP3", "AP6"]  # AP5 is locked by band steering
    assert next(iter(result["data_schema"].schema)).default() == []

    result = await flow.async_configure(result["flow_id"], {"networks": []})
    assert result["errors"] == {"base": "no_networks"}

    result = await flow.async_configure(result["flow_id"], {"networks": ["AP3"]})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"host": router.host, "username": USERNAME, "password": PASSWORD}
    assert result["options"] == {"networks": ["AP3"]}
    assert hass.states.async_entity_ids("switch") == [GUEST]

    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flow.async_configure(result["flow_id"], login)
    assert result["reason"] == "already_configured"


async def test_switch(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    state = hass.states.get(GUEST)
    assert state.state == "off"
    assert state.name == "ZTE F8748Q Guest & co 2.4 GHz (AP3)"
    assert state.attributes["slot"] == "AP3"

    await switch(hass, "turn_on")
    assert hass.states.get(GUEST).state == "on"
    await switch(hass, "turn_off")
    assert hass.states.get(GUEST).state == "off"
    assert [(w["_InstID"], w["Enable"]) for w in router.writes] == [
        ("DEV.WIFI.AP3", "1"),
        ("DEV.WIFI.AP3", "0"),
    ]
    assert router.logins == 3  # setup and one per switch


async def test_failed_switch(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    router.ignore_writes = True
    with pytest.raises(HomeAssistantError, match="did not apply"):
        await switch(hass, "turn_on")
    await hass.async_block_till_done()
    assert hass.states.get(GUEST).state == "off"


async def test_switch_while_someone_else_logs_in(
    hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry
) -> None:
    await setup(hass, entry)
    router.lose_session_at = [router.pages + 1]
    await switch(hass, "turn_on")
    assert hass.states.get(GUEST).state == "on"


async def test_router_in_use(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    router.in_use = True
    await poll(hass, router)
    assert router.logins > 1
    assert hass.states.get(GUEST).state == "off"
    assert router.takeovers == 0

    router.refuse_takeover = True
    with pytest.raises(HomeAssistantError, match="someone else is logged in"):
        await switch(hass, "turn_on")
    assert hass.states.get(GUEST).state == "off"

    router.refuse_takeover = False
    await switch(hass, "turn_on")
    assert hass.states.get(GUEST).state == "on"


async def test_polls_sooner_after_router_was_in_use(
    hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry
) -> None:
    await setup(hass, entry)
    coordinator = entry.runtime_data
    router.in_use = True
    waits = []
    for _ in range(7):
        await coordinator.async_refresh()
        waits.append(coordinator.update_interval.total_seconds() / 60)
    assert waits == [1, 2, 4, 8, 16, 30, 30]
    router.in_use = False
    router.ap("AP3")["Enable"] = "1"
    await poll(hass, router)
    assert hass.states.get(GUEST).state == "on"
    assert coordinator.update_interval == timedelta(minutes=30)


async def test_without_polling(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"networks": ["AP3"], "poll_interval": 0})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(GUEST).state == "off"  # read once at the start
    await poll(hass, router)
    assert router.logins == 1

    router.down = True
    with pytest.raises(HomeAssistantError):
        await switch(hass, "turn_on")
    assert hass.states.get(GUEST).state == "off"  # not stuck as unavailable
    router.down = False
    await switch(hass, "turn_on")
    assert hass.states.get(GUEST).state == "on"


async def test_unselected_network_is_refused(
    hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry
) -> None:
    await setup(hass, entry)
    with pytest.raises(HomeAssistantError, match="not managed"):
        await entry.runtime_data.async_set_enabled("AP1", False)
    assert router.logins == 1
    assert router.writes == []


async def test_polling(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    router.ap("AP3")["Enable"] = "1"
    await poll(hass, router)
    assert hass.states.get(GUEST).state == "on"

    router.down = True
    await poll(hass, router)
    assert hass.states.get(GUEST).state == "unavailable"

    router.down = False
    router.ap("AP3")["ESSID"] = "Visitors"  # the entity stays the same
    await poll(hass, router)
    assert hass.states.get(GUEST).name == "ZTE F8748Q Visitors 2.4 GHz (AP3)"


@pytest.mark.parametrize("by_switch", [False, True])
async def test_changed_password(
    hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry, by_switch: bool
) -> None:
    await setup(hass, entry)
    router.password = "changed"
    if by_switch:
        with pytest.raises(HomeAssistantError, match="refused the login"):
            await switch(hass, "turn_on")
    for _ in range(3):
        await poll(hass, router)
    assert router.logins == 2  # setup, and a single refused one
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH

    configure = hass.config_entries.flow.async_configure
    result = await configure(flow["flow_id"], {"username": USERNAME, "password": "wrong"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await configure(flow["flow_id"], {"username": USERNAME, "password": "changed"})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "changed"
    assert hass.states.get(GUEST).state == "off"


async def test_options(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    assert next(iter(result["data_schema"].schema)).default() == ["AP3"]
    result = await options.async_configure(result["flow_id"], {"networks": [], "poll_interval": 5.0})
    assert result["errors"] == {"base": "no_networks"}
    result = await options.async_configure(result["flow_id"], {"networks": ["AP6"], "poll_interval": 5.0})
    assert entry.options == {"networks": ["AP6"], "poll_interval": 5}
    await hass.async_block_till_done()
    assert hass.states.async_entity_ids("switch") == ["switch.zte_f8748q_cafe_5_ghz_ap6"]
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert [e.unique_id for e in entities] == [f"{entry.entry_id}_AP6"]


async def test_unreachable_at_start(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    router.in_use = True
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["reason"] == "not_loaded"


async def test_unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_untested_firmware(
    hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    router.firmware = "V9"
    await setup(hass, entry)
    assert "never tried on model F8748Q, hardware V2.0, firmware V9" in caplog.text


async def test_diagnostics(hass: HomeAssistant, router: FakeRouter, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "AP3" in text
    for private in (PASSWORD, "Guest", "Home", router.host):
        assert private not in text
