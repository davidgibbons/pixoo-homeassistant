from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN, VERSION
from .library import NAME, library


async def async_setup_entry(hass, config_entry: ConfigEntry, async_add_entities):
    async_add_entities([PictureSetSelect(config_entry)], True)


class PictureSetSelect(SelectEntity, RestoreEntity):
    """Chooses the set a picture_set page shows; its options are the folders under /config/pixoo."""
    _attr_has_entity_name = True
    _attr_name = "Picture set"
    _attr_icon = "mdi:image-multiple"

    def __init__(self, config_entry: ConfigEntry):
        self._config_entry = config_entry
        self._attr_unique_id = "picture_set_" + str(config_entry.entry_id)
        self._attr_current_option = 'default'
        self._attr_options = ['default']

    @property
    def _entry_data(self):
        return self.hass.data[DOMAIN][self._config_entry.entry_id]

    async def async_added_to_hass(self):
        last = await self.async_get_last_state()
        if last and NAME.fullmatch(last.state):
            self._attr_current_option = last.state
        self._entry_data['picture_set'] = self._attr_current_option
        await self.async_update()

    async def async_update(self):
        sets = await self.hass.async_add_executor_job(library, self.hass.config.path("pixoo"))
        self._attr_options = sorted({*sets, self._attr_current_option})

    async def async_select_option(self, option: str):
        self._attr_current_option = option
        self._entry_data['picture_set'] = option
        self.async_write_ha_state()
        if 'sensor' in self._entry_data:
            await self._entry_data['sensor'].async_restart_rotation()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, str(self._config_entry.entry_id))},
            name=self._config_entry.title,
            manufacturer="Divoom",
            model="Pixoo",
            sw_version=VERSION,
        )
