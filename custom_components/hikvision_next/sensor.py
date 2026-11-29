"""Platform for sensor integration."""

from __future__ import annotations

from homeassistant.components.sensor import ENTITY_ID_FORMAT, SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from . import HikvisionConfigEntry
from .const import (
    CALL_STATUS,
    CALL_STATUS_OPTIONS,
    CONF_ALARM_SERVER_HOST,
    INTERCOM_COORDINATOR,
    INTERCOM_STATUS_COORDINATOR,
    SECONDARY_COORDINATOR,
    SYSTEM_STATUS,
    WORK_STATUS,
)
from .isapi import StorageInfo

# AcsWorkStatus keys shown as diagnostic sensors: (key, entity key, icon, enabled by default)
WORK_STATUS_SENSORS = [
    ("netStatus", "net_status", "mdi:lan", True),
    ("ezvizStatus", "ezviz_status", "mdi:cloud", True),
    ("sipStatus", "sip_status", "mdi:phone-voip", False),
    ("voipStatus", "voip_status", "mdi:phone-voip", False),
    ("wifiStatus", "wifi_status", "mdi:wifi", False),
    ("wifiSignalStrength", "wifi_signal_strength", "mdi:wifi-strength-2", False),
    ("TFCardStatus", "sd_card_status", "mdi:micro-sd", False),
]

# System/status values: (key, icon, unit)
SYSTEM_STATUS_SENSORS = [
    ("device_status", "mdi:check-network-outline", None),
    ("cpu_utilization", "mdi:cpu-32-bit", PERCENTAGE),
    ("memory_usage", "mdi:memory", PERCENTAGE),
]

NOTIFICATION_HOST_KEYS = [
    "protocol_type",
    "address", # ip_address or host_name
    "port_no",
    "path",
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HikvisionConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add diagnostic sensors for hikvision alarm server settings and storage items."""

    device = entry.runtime_data
    coordinator = device.coordinators.get(SECONDARY_COORDINATOR)

    entities = []
    if coordinator:
        for key in NOTIFICATION_HOST_KEYS:
            entities.append(AlarmServerSensor(coordinator, key))

        for item in list(device.storage):
            entities.append(StorageSensor(coordinator, item))

    if intercom_coordinator := device.coordinators.get(INTERCOM_COORDINATOR):
        entities.append(CallStatusSensor(intercom_coordinator))

    if intercom_status_coordinator := device.coordinators.get(INTERCOM_STATUS_COORDINATOR):
        for key, entity_key, icon, enabled in WORK_STATUS_SENSORS:
            entities.append(WorkStatusSensor(intercom_status_coordinator, key, entity_key, icon, enabled))
        system_status = (intercom_status_coordinator.data or {}).get(SYSTEM_STATUS) or {}
        for key, icon, unit in SYSTEM_STATUS_SENSORS:
            if key in system_status:
                entities.append(SystemStatusSensor(intercom_status_coordinator, key, icon, unit))

    async_add_entities(entities, True)


class AlarmServerSensor(CoordinatorEntity, SensorEntity):
    """Alarm Server settings sensor."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:ip-network"

    def __init__(self, coordinator, key: str) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{device.device_info.serial_no}_{CONF_ALARM_SERVER_HOST}_{key}"
        # unique_id keeps the raw serial number (existing entities), entity_id must be a valid slug
        self.entity_id = ENTITY_ID_FORMAT.format(slugify(self.unique_id))
        self._attr_device_info = device.hass_device_info()
        self._attr_translation_key = f"notifications_host_{key}"
        self.key = key

    @property
    def native_value(self) -> str | None:
        """Return the state of the sensor."""
        host = self.coordinator.data.get(CONF_ALARM_SERVER_HOST)
        return host.get(self.key)


class StorageSensor(CoordinatorEntity, SensorEntity):
    """HDD, NAS status sensor."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:harddisk"

    def __init__(self, coordinator, hdd: StorageInfo) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{device.device_info.serial_no}_{hdd.id}_{hdd.name}"
        self.entity_id = ENTITY_ID_FORMAT.format(slugify(self.unique_id))
        self._attr_device_info = device.hass_device_info()
        self._attr_name = f"{hdd.type} {hdd.name}"
        self.hdd = hdd

    @property
    def native_value(self) -> str | None:
        """Return the state of the sensor."""
        hdd = self.coordinator.device.get_storage_device_by_id(self.hdd.id)
        return str(hdd.status).upper() if hdd else None

    @property
    def extra_state_attributes(self):
        """Return extra attributes."""
        attrs = {}
        attrs["type"] = self.hdd.type
        attrs["capacity"] = self.hdd.capacity
        attrs["freespace"] = self.hdd.freespace
        if self.hdd.ip:
            attrs["ip"] = self.hdd.ip
        return attrs


class CallStatusSensor(CoordinatorEntity, SensorEntity):
    """Video intercom call status (idle, ring, onCall)."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = CALL_STATUS_OPTIONS
    _attr_icon = "mdi:phone-ring"
    _attr_translation_key = CALL_STATUS

    def __init__(self, coordinator) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_{CALL_STATUS}"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()

    @property
    def native_value(self) -> str | None:
        """Return the call status."""
        status = self.coordinator.data.get(CALL_STATUS)
        return status if status in CALL_STATUS_OPTIONS else None


class WorkStatusSensor(CoordinatorEntity, SensorEntity):
    """Door station connection / storage status (AccessControl/AcsWorkStatus)."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, key: str, entity_key: str, icon: str, enabled: bool) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_{entity_key}"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()
        self._attr_translation_key = entity_key
        self._attr_icon = icon
        self._attr_entity_registry_enabled_default = enabled
        self.key = key

    @property
    def native_value(self) -> str | int | None:
        """Return the status."""
        return (self.coordinator.data.get(WORK_STATUS) or {}).get(self.key)


class SystemStatusSensor(CoordinatorEntity, SensorEntity):
    """Door station CPU / memory utilization (System/status)."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, key: str, icon: str, unit: str | None) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_{key}"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()
        self._attr_translation_key = key
        self._attr_icon = icon
        if unit:
            self._attr_native_unit_of_measurement = unit
            self._attr_state_class = SensorStateClass.MEASUREMENT
        self.key = key

    @property
    def native_value(self) -> str | int | None:
        """Return the value."""
        return (self.coordinator.data.get(SYSTEM_STATUS) or {}).get(self.key)
