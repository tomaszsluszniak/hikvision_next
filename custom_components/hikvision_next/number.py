"""Platform for number integration (door station door open duration)."""

from __future__ import annotations

from homeassistant.components.number import ENTITY_ID_FORMAT, NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from . import HikvisionConfigEntry
from .const import DOOR_OPEN_DURATION, INTERCOM_STATUS_COORDINATOR
from .isapi import DoorInfo


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HikvisionConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add door open duration numbers for a video intercom door station."""

    device = entry.runtime_data
    if coordinator := device.coordinators.get(INTERCOM_STATUS_COORDINATOR):
        async_add_entities(DoorOpenDurationNumber(coordinator, door) for door in device.doors)


class DoorOpenDurationNumber(CoordinatorEntity, NumberEntity):
    """How long the door lock stays released after opening."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:timer-lock-open-outline"
    _attr_translation_key = "door_open_duration"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    # range reported by AccessControl/Door/param/<n>/capabilities
    _attr_native_min_value = 1
    _attr_native_max_value = 255
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(self, coordinator, door: DoorInfo) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_door_{door.id}_open_duration"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()
        self._attr_translation_placeholders = {"door_name": door.name}
        self.door = door

    @property
    def native_value(self) -> int | None:
        """Return open duration in seconds."""
        return (self.coordinator.data.get(DOOR_OPEN_DURATION) or {}).get(self.door.id)

    async def async_set_native_value(self, value: float) -> None:
        """Set open duration."""
        try:
            await self.coordinator.device.set_door_open_duration(self.door.id, int(value))
        except Exception as ex:
            raise HomeAssistantError(f"Cannot set open duration of door {self.door.name}: {ex}") from ex
        await self.coordinator.async_request_refresh()
