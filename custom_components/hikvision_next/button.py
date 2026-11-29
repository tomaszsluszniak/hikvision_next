"""Platform for button integration (door station reboot)."""

from __future__ import annotations

from homeassistant.components.button import ENTITY_ID_FORMAT, ButtonDeviceClass, ButtonEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import slugify

from . import HikvisionConfigEntry
from .const import DOMAIN
from .hikvision_device import HikvisionDevice


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HikvisionConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add reboot button for a video intercom door station."""

    device = entry.runtime_data
    if not device.doors:
        return

    # door open buttons were replaced by door switches
    entity_registry = er.async_get(hass)
    serial = slugify(device.device_info.serial_no.lower())
    for door in device.doors:
        unique_id = f"{serial}_door_{door.id}_open"
        if entity_id := entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, unique_id):
            entity_registry.async_remove(entity_id)

    async_add_entities([RebootButton(device)])


class RebootButton(ButtonEntity):
    """Reboot the door station."""

    _attr_has_entity_name = True
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, device: HikvisionDevice) -> None:
        """Initialize."""
        self._attr_unique_id = f"{slugify(device.device_info.serial_no.lower())}_reboot"
        self.entity_id = ENTITY_ID_FORMAT.format(self.unique_id)
        self._attr_device_info = device.hass_device_info()
        self.device = device

    async def async_press(self) -> None:
        """Reboot the device."""
        try:
            await self.device.reboot()
        except Exception as ex:
            raise HomeAssistantError(f"Cannot reboot {self.device.device_info.name}: {ex}") from ex
