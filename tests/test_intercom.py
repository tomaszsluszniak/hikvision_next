"""Tests for video intercom (door station) support."""

import httpx
import pytest
import respx
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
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

    assert hass.states.get(f"button.{SERIAL}_door_1_open")
    assert hass.states.get(f"button.{SERIAL}_door_2_open")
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
async def test_open_door(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test door open button payload."""

    endpoint = respx.put(f"{TEST_HOST}/ISAPI/AccessControl/RemoteControl/door/2").respond(status_code=200)

    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: f"button.{SERIAL}_door_2_open"}, blocking=True
    )

    assert endpoint.called
    body = endpoint.calls.last.request.content.decode()
    assert "<RemoteControlDoor><cmd>open</cmd></RemoteControlDoor>" in body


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
