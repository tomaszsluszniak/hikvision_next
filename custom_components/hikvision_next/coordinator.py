"""Coordinators."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components.switch import ENTITY_ID_FORMAT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import slugify

from .const import CALL_STATUS, CONF_ALARM_SERVER_HOST, DOMAIN, DOOR_OPEN_DURATION, HOLIDAY_MODE, SYSTEM_STATUS, WORK_STATUS
from .isapi import ISAPIUnauthorizedError

SCAN_INTERVAL_EVENTS = timedelta(seconds=120)
SCAN_INTERVAL_HOLIDAYS = timedelta(minutes=60)
SCAN_INTERVAL_CALL_STATUS = timedelta(seconds=2)
SCAN_INTERVAL_INTERCOM_STATUS = timedelta(seconds=30)
# consecutive failed polls tolerated before intercom entities become unavailable
CALL_STATUS_MAX_FAILURES = 3

_LOGGER = logging.getLogger(__name__)


class EventsCoordinator(DataUpdateCoordinator):
    """Manage fetching events state from NVR or camera."""

    def __init__(self, hass: HomeAssistant, device) -> None:
        """Initialize."""
        self.device = device

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL_EVENTS,
        )

    async def _async_update_data(self):
        """Update data via ISAPI."""
        data = {}

        # Get camera event status
        for camera in self.device.cameras:
            for event in camera.events_info:
                if event.disabled:
                    continue
                try:
                    _id = ENTITY_ID_FORMAT.format(event.unique_id)
                    data[_id] = await self.device.get_event_enabled_state(event)
                except Exception as ex:  # pylint: disable=broad-except
                    self.device.handle_exception(ex, f"Cannot fetch state for {event.id}")

        # Get NVR event status
        for event in self.device.events_info:
            if event.disabled:
                continue
            try:
                _id = ENTITY_ID_FORMAT.format(event.unique_id)
                data[_id] = await self.device.get_event_enabled_state(event)
            except Exception as ex:  # pylint: disable=broad-except
                self.device.handle_exception(ex, f"Cannot fetch state for {event.id}")

        # Get output port(s) status
        for i in range(1, self.device.capabilities.output_ports + 1):
            try:
                _id = ENTITY_ID_FORMAT.format(f"{slugify(self.device.device_info.serial_no.lower())}_{i}_alarm_output")
                data[_id] = await self.device.get_io_port_status("output", i)
            except Exception as ex:  # pylint: disable=broad-except
                self.device.handle_exception(ex, f"Cannot fetch state for alarm output {i}")

        # Refresh HDD data (storage sensors are created only for devices that had storage at startup,
        # so skip the request for devices without it, e.g. door stations)
        if self.device.storage:
            try:
                self.device.storage = await self.device.get_storage_devices()
            except Exception as ex:  # pylint: disable=broad-except
                self.device.handle_exception(ex, "Cannot fetch storage state")


        if self.device.auth_token_expired:
            self.device.auth_token_expired = False

        return data


class SecondaryCoordinator(DataUpdateCoordinator):
    """Manage fetching events state from NVR."""

    def __init__(self, hass: HomeAssistant, device) -> None:
        """Initialize."""
        self.device = device

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL_HOLIDAYS,
        )

    async def _async_update_data(self):
        """Update data via ISAPI."""
        data = {}
        try:
            if self.device.capabilities.support_holiday_mode:
                data[HOLIDAY_MODE] = await self.device.get_holiday_enabled_state()
        except Exception as ex:  # pylint: disable=broad-except
            self.device.handle_exception(ex, f"Cannot fetch state for {HOLIDAY_MODE}")
        try:
            if self.device.capabilities.support_alarm_server:
                alarm_server = await self.device.get_alarm_server()
                data[CONF_ALARM_SERVER_HOST] = {
                    "protocol_type": alarm_server.protocol_type,
                    "address": alarm_server.ip_address or alarm_server.host_name,
                    "port_no": alarm_server.port_no,
                    "path": alarm_server.url,

                }
        except Exception as ex:  # pylint: disable=broad-except
            self.device.handle_exception(ex, f"Cannot fetch state for {CONF_ALARM_SERVER_HOST}")
        return data


class IntercomCoordinator(DataUpdateCoordinator):
    """Poll call status of a video intercom door station."""

    def __init__(self, hass: HomeAssistant, device) -> None:
        """Initialize."""
        self.device = device
        self.failures = 0

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_intercom",
            update_interval=SCAN_INTERVAL_CALL_STATUS,
        )

    async def _async_update_data(self):
        """Update data via ISAPI."""
        try:
            status = await self.device.get_call_status()
        except Exception as ex:  # pylint: disable=broad-except
            self.failures += 1
            if isinstance(ex, ISAPIUnauthorizedError):
                self.device.handle_exception(ex, f"Cannot fetch {CALL_STATUS}")
            if self.data is not None and self.failures < CALL_STATUS_MAX_FAILURES:
                # keep the last state on a single failed poll, do not flap entities
                _LOGGER.debug("Cannot fetch %s (%s/%s): %s", CALL_STATUS, self.failures, CALL_STATUS_MAX_FAILURES, ex)
                return self.data
            raise UpdateFailed(f"Cannot fetch {CALL_STATUS}: {ex}") from ex

        self.failures = 0
        self.device.auth_token_expired = False
        return {CALL_STATUS: status}


class IntercomStatusCoordinator(DataUpdateCoordinator):
    """Poll door modes, open durations and connection status of a door station."""

    def __init__(self, hass: HomeAssistant, device) -> None:
        """Initialize."""
        self.device = device

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_intercom_status",
            update_interval=SCAN_INTERVAL_INTERCOM_STATUS,
        )

    async def _async_update_data(self):
        """Update data via ISAPI."""
        try:
            work_status = await self.device.get_acs_work_status()
            durations = {}
            for door in self.device.doors:
                door.open_duration = await self.device.get_door_open_duration(door.id)
                durations[door.id] = door.open_duration
        except ISAPIUnauthorizedError as ex:
            self.device.handle_exception(ex, "Cannot fetch door station status")
            raise UpdateFailed(f"Unauthorized: {ex.message}") from ex
        except Exception as ex:  # pylint: disable=broad-except
            raise UpdateFailed(f"Cannot fetch door station status: {ex}") from ex

        # CPU / memory are optional: a failure does not make door entities unavailable
        system_status = {}
        try:
            system_status = await self.device.get_system_status()
        except Exception as ex:  # pylint: disable=broad-except
            _LOGGER.debug("Cannot fetch System/status: %s", ex)
        return {WORK_STATUS: work_status, DOOR_OPEN_DURATION: durations, SYSTEM_STATUS: system_status}
