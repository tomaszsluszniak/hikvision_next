"""Platform for button integration (video intercom door opening)."""

from __future__ import annotations

from homeassistant.components.button import ENTITY_ID_FORMAT, ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import slugify

from . import HikvisionConfigEntry
from .hikvision_device import HikvisionDevice
from .isapi import DoorInfo


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HikvisionConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add door open buttons for a video intercom door station."""

    device = entry.runtime_data
    async_add_entities(DoorOpenButton(device, door) for door in device.doors)


class DoorOpenButton(ButtonEntity):
    """Open door (lock relay) of a door station."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:door-open"
    _attr_translation_key = "open_door"

    def __init__(self, device: HikvisionDevice, door: DoorInfo) -> None:
        """Initialize."""
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_door_{door.id}_open"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()
        self._attr_translation_placeholders = {"door_name": door.name}
        self.device = device
        self.door = door

    async def async_press(self) -> None:
        """Open the door."""
        try:
            await self.device.open_door(self.door.id)
        except Exception as ex:
            raise HomeAssistantError(f"Cannot open door {self.door.name}: {ex}") from ex
