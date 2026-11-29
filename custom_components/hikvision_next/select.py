"""Platform for select integration (door station door mode)."""

from __future__ import annotations

from homeassistant.components.select import ENTITY_ID_FORMAT, SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from . import HikvisionConfigEntry
from .const import DOOR_MODE_BY_STATUS, DOOR_MODE_COMMANDS, INTERCOM_STATUS_COORDINATOR, WORK_STATUS
from .isapi import DoorInfo


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HikvisionConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add door mode selects for a video intercom door station."""

    device = entry.runtime_data
    if coordinator := device.coordinators.get(INTERCOM_STATUS_COORDINATOR):
        async_add_entities(DoorModeSelect(coordinator, door) for door in device.doors)


class DoorModeSelect(CoordinatorEntity, SelectEntity):
    """Door mode: normal (opens on command) or always open."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:door"
    _attr_translation_key = "door_mode"
    _attr_options = list(DOOR_MODE_COMMANDS)

    def __init__(self, coordinator, door: DoorInfo) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_door_{door.id}_mode"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()
        self._attr_translation_placeholders = {"door_name": door.name}
        self.door = door

    @property
    def current_option(self) -> str | None:
        """Return the door mode (None for modes that cannot be set, e.g. sleep)."""
        door_status = (self.coordinator.data.get(WORK_STATUS) or {}).get("doorStatus") or []
        if len(door_status) < self.door.id:
            return None
        return DOOR_MODE_BY_STATUS.get(door_status[self.door.id - 1])

    async def async_select_option(self, option: str) -> None:
        """Set the door mode."""
        try:
            await self.coordinator.device.open_door(self.door.id, DOOR_MODE_COMMANDS[option])
        except Exception as ex:
            raise HomeAssistantError(f"Cannot set mode of door {self.door.name}: {ex}") from ex
        await self.coordinator.async_request_refresh()
