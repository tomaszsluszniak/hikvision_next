"""Tests for video intercom (door station) support."""

import httpx
import pytest
import respx
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
import homeassistant.helpers.entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hikvision_next.const import INTERCOM_COORDINATOR
from tests.conftest import TEST_HOST

DEVICE = "DS-KV6114-WBE1"
SERIAL = "ds_kv6114_wbe10000000000engg0000000"


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_intercom_entities(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test door buttons, ring sensor and call status of a door station."""

    device = init_integration.runtime_data
    assert [(d.id, d.name) for d in device.doors] == [(1, "Furtka"), (2, "Brama")]
    assert device.capabilities.support_call_status
    # door lock relays are not exposed as alarm output switches
    assert device.capabilities.output_ports == 0
    assert not hass.states.get(f"switch.{SERIAL}_1_alarm_output")

    assert hass.states.get(f"switch.{SERIAL}_door_1")
    assert hass.states.get(f"switch.{SERIAL}_door_2")
    assert not hass.states.get(f"button.{SERIAL}_door_1_open")
    assert hass.states.get(f"binary_sensor.{SERIAL}_ring").state == STATE_OFF
    assert hass.states.get(f"sensor.{SERIAL}_call_status").state == "idle"

    # camera streams (sub-stream entity is disabled by default)
    assert hass.states.get(f"camera.{SERIAL}_101")
    assert er.async_get(hass).async_get(f"camera.{SERIAL}_102")


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_intercom_ring(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test ring sensor follows call status."""

    coordinator = init_integration.runtime_data.coordinators[INTERCOM_COORDINATOR]
    respx.get(f"{TEST_HOST}/ISAPI/VideoIntercom/callStatus?format=json").respond(
        json={"CallStatus": {"status": "ring"}}
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(f"binary_sensor.{SERIAL}_ring").state == STATE_ON
    assert hass.states.get(f"sensor.{SERIAL}_call_status").state == "ring"


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_door_switch(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Door switch opens the door, turns itself off after the open duration and closes on turn off."""
    from datetime import timedelta

    from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
    from homeassistant.const import SERVICE_TURN_OFF, SERVICE_TURN_ON
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entity_id = f"switch.{SERIAL}_door_2"
    assert hass.states.get(entity_id).state == STATE_OFF
    endpoint = respx.put(f"{TEST_HOST}/ISAPI/AccessControl/RemoteControl/door/2").respond(status_code=200)

    await hass.services.async_call(SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert "<RemoteControlDoor><cmd>open</cmd></RemoteControlDoor>" in endpoint.calls.last.request.content.decode()
    assert hass.states.get(entity_id).state == STATE_ON

    # Brama open duration is 1 s
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF

    await hass.services.async_call(SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id}, blocking=True)
    await hass.services.async_call(SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert "<RemoteControlDoor><cmd>close</cmd></RemoteControlDoor>" in endpoint.calls.last.request.content.decode()
    assert hass.states.get(entity_id).state == STATE_OFF


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_door_mode_select(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Door mode follows AcsWorkStatus doorStatus and sends remain open / resume."""
    from homeassistant.components.select import DOMAIN as SELECT_DOMAIN, SERVICE_SELECT_OPTION

    from custom_components.hikvision_next.const import INTERCOM_STATUS_COORDINATOR

    entity_id = f"select.{SERIAL}_door_1_mode"
    assert hass.states.get(entity_id).state == "normal"

    endpoint = respx.put(f"{TEST_HOST}/ISAPI/AccessControl/RemoteControl/door/1").respond(status_code=200)
    respx.get(f"{TEST_HOST}/ISAPI/AccessControl/AcsWorkStatus?format=json").respond(
        json={"AcsWorkStatus": {"doorStatus": [2, 4], "netStatus": "connect"}}
    )
    await hass.services.async_call(
        SELECT_DOMAIN, SERVICE_SELECT_OPTION, {ATTR_ENTITY_ID: entity_id, "option": "always_open"}, blocking=True
    )
    assert "<cmd>alwaysOpen</cmd>" in endpoint.calls.last.request.content.decode()
    await init_integration.runtime_data.coordinators[INTERCOM_STATUS_COORDINATOR].async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "always_open"
    # door switch shows the remain open mode
    assert hass.states.get(f"switch.{SERIAL}_door_1").state == STATE_ON

    await hass.services.async_call(
        SELECT_DOMAIN, SERVICE_SELECT_OPTION, {ATTR_ENTITY_ID: entity_id, "option": "normal"}, blocking=True
    )
    assert "<cmd>resume</cmd>" in endpoint.calls.last.request.content.decode()


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_door_open_duration(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Open duration number reads and writes Door/param."""
    from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE

    entity_id = f"number.{SERIAL}_door_1_open_duration"
    assert hass.states.get(entity_id).state == "5"
    assert hass.states.get(f"number.{SERIAL}_door_2_open_duration").state == "1"

    endpoint = respx.put(f"{TEST_HOST}/ISAPI/AccessControl/Door/param/1").respond(status_code=200)
    await hass.services.async_call(
        NUMBER_DOMAIN, SERVICE_SET_VALUE, {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: 8}, blocking=True
    )
    body = endpoint.calls.last.request.content.decode()
    assert "<openDuration>8</openDuration>" in body
    assert "<doorName>Furtka</doorName>" in body


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_reboot_and_diagnostics(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Reboot button and work status sensors."""
    from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS

    endpoint = respx.put(f"{TEST_HOST}/ISAPI/System/reboot").respond(status_code=200)
    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: f"button.{SERIAL}_reboot"}, blocking=True
    )
    assert endpoint.called

    assert hass.states.get(f"sensor.{SERIAL}_net_status").state == "connect"
    assert hass.states.get(f"sensor.{SERIAL}_ezviz_status").state == "connect"
    assert hass.states.get(f"sensor.{SERIAL}_cpu_utilization").state == "30"
    assert hass.states.get(f"sensor.{SERIAL}_memory_usage").state == "97"
    assert hass.states.get(f"sensor.{SERIAL}_device_status").state == "normal"
    # less useful ones are disabled by default
    entity = er.async_get(hass).async_get(f"sensor.{SERIAL}_sd_card_status")
    assert entity and entity.disabled


async def test_digest_nonce_not_reused(mock_isapi) -> None:
    """Door station accepts a digest nonce only twice: every request must start from a fresh challenge."""
    import itertools

    nonces = itertools.count(1)
    uses: dict[str, int] = {}

    def door_station(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization", "")
        if not auth:
            nonce = f"nonce{next(nonces)}"
            uses[nonce] = 0
            return httpx.Response(401, headers={"WWW-Authenticate": f'Digest realm="r", qop="auth", nonce="{nonce}"'})
        nonce = auth.split('nonce="')[1].split('"')[0]
        uses[nonce] += 1
        if uses[nonce] > 2:
            return httpx.Response(401)
        return httpx.Response(200, json={"CallStatus": {"status": "idle"}})

    respx.get(f"{TEST_HOST}/ISAPI/VideoIntercom/callStatus?format=json").mock(side_effect=door_station)

    for _ in range(5):
        assert await mock_isapi.get_call_status() == "idle"


@pytest.mark.parametrize("init_integration", [DEVICE], indirect=True)
async def test_intercom_tolerates_single_failure(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """A single failed poll keeps the last state instead of making entities unavailable."""

    coordinator = init_integration.runtime_data.coordinators[INTERCOM_COORDINATOR]
    route = respx.get(f"{TEST_HOST}/ISAPI/VideoIntercom/callStatus?format=json")

    route.respond(status_code=500)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{SERIAL}_call_status").state == "idle"

    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{SERIAL}_call_status").state == "unavailable"

    route.respond(json={"CallStatus": {"status": "idle"}})
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{SERIAL}_call_status").state == "idle"
