# __init__.py
import os

import requests
from aiohttp import web
from homeassistant.components import panel_custom
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
import logging

from homeassistant.exceptions import ConfigEntryNotReady

from .const import CURRENT_ENTRY_VERSION, DOMAIN, VERSION
from .library import download, find_picture, fitted_png, library
from .pixoo64 import Pixoo, FontManager

_LOGGER = logging.getLogger(__name__)


def setup_font_manager(hass: HomeAssistant) -> FontManager:
    """Initialize FontManager and scan font directories."""
    bundled_dir = os.path.join(os.path.dirname(__file__), "fonts")
    user_dir = hass.config.path("fonts") if hasattr(hass, "config") and hasattr(hass.config, "path") else "/config/fonts"
    esphome_dir = hass.config.path("esphome", "fonts") if hasattr(hass, "config") and hasattr(hass.config, "path") else "/config/esphome/fonts"

    font_manager = FontManager.get_instance([bundled_dir, user_dir, esphome_dir])
    return font_manager


class AdminView(HomeAssistantView):
    """A view for the sidebar page; only admins may fetch links or read the library."""

    def __init__(self, hass: HomeAssistant):
        self.hass = hass

    async def get(self, request, **kwargs):
        if not request["hass_user"].is_admin:
            return web.Response(status=403, text="Admin only")
        try:
            return await self.answer(request, **kwargs)
        except (KeyError, OSError, ValueError, requests.RequestException) as e:
            return web.Response(status=400, text=f"Cannot show that: {e}")


class PreviewView(AdminView):
    """Serve a linked picture as add_picture would store it."""
    url = "/api/divoom_pixoo/preview"
    name = "api:divoom_pixoo:preview"

    async def answer(self, request):
        query = request.query
        speed = float(query.get('speed', 1))
        if not 0.1 <= speed <= 10:
            raise ValueError("Speed must be between 0.1 and 10")
        png = await self.hass.async_add_executor_job(
            lambda: fitted_png(download(query['url']), bright=query.get('bright') == 'true', speed=speed, fit=query.get('fit', 'bars')))
        return web.Response(body=png, content_type='image/png')


class LibraryView(AdminView):
    """List the sets and their pictures."""
    url = "/api/divoom_pixoo/library"
    name = "api:divoom_pixoo:library"

    async def answer(self, request):
        root = self.hass.config.path("pixoo")
        return self.json({"root": root, "sets": await self.hass.async_add_executor_job(library, root)})


class PictureView(AdminView):
    """Serve one stored picture."""
    url = "/api/divoom_pixoo/picture/{set_name}/{name}"
    name = "api:divoom_pixoo:picture"

    async def answer(self, request, set_name, name):
        return web.FileResponse(await self.hass.async_add_executor_job(find_picture, self.hass.config.path("pixoo"), set_name, name))


async def async_setup_panel(hass: HomeAssistant):
    """Add the picture preview page to the sidebar, once."""
    if hass.data.setdefault(DOMAIN + '_panel', False):
        return
    hass.data[DOMAIN + '_panel'] = True
    panel_dir = os.path.join(os.path.dirname(__file__), "panel")
    for view in (PreviewView, LibraryView, PictureView):
        hass.http.register_view(view(hass))
    await hass.http.async_register_static_paths([StaticPathConfig("/divoom_pixoo_static", panel_dir, False)])
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="pixoo",
        webcomponent_name="pixoo-panel",
        sidebar_title="Pixoo",
        sidebar_icon="mdi:image-plus",
        # The file's timestamp in the URL makes browsers fetch an updated panel.
        module_url=f"/divoom_pixoo_static/pixoo-panel.js?v={int(os.path.getmtime(os.path.join(panel_dir, 'pixoo-panel.js')))}",
        require_admin=True,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up Divoom Pixoo from a config entry."""
    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = {}
    await async_setup_panel(hass)

    await async_detect_and_fix_old_entry(hass, entry)  # Tries to detect and fix old entries.
    _LOGGER.debug("Setting up entry %s.", entry.entry_id)

    try:
        pix = await hass.async_add_executor_job(load_pixoo, entry.options.get('ip_address'))
    except Exception as e:
        _LOGGER.error("Error setting up Pixoo: %s", e)
        raise ConfigEntryNotReady  # Raising not ready instead of false will make HA try again later

    try:
        font_manager = await hass.async_add_executor_job(setup_font_manager, hass)
    except Exception as e:
        _LOGGER.error("Error setting up Pixoo FontManager: %s", e)
        font_manager = FontManager.get_instance()

    hass.data[DOMAIN][entry.entry_id] = {}
    hass.data[DOMAIN][entry.entry_id]['pixoo'] = pix
    hass.data[DOMAIN][entry.entry_id]['font_manager'] = font_manager
    hass.data[DOMAIN][entry.entry_id]['entry_data'] = entry.options
    hass.data[DOMAIN][entry.entry_id]['available'] = True

    await hass.config_entries.async_forward_entry_setups(entry, ["light", "select", "sensor"])
    hass.data[DOMAIN][entry.entry_id]['update_listener'] = entry.add_update_listener(async_update_entry)

    return True


def load_pixoo(ip_address: str):
    """Load the Pixoo device. This is a blocking call."""
    return Pixoo(ip_address)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry. Called by HA."""
    _LOGGER.debug("Unload entry %s.", entry.entry_id)

    hass.data[DOMAIN][entry.entry_id]['update_listener']()  # Unlisten the update listener
    del hass.data[DOMAIN][entry.entry_id]

    return await hass.config_entries.async_unload_platforms(entry, ["light", "select", "sensor"])


async def async_update_entry(hass: HomeAssistant, entry: ConfigEntry):
    # Called by HA when the config entry is updated. Reloads don't count!
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)
    _LOGGER.debug("Updated entry %s.", entry.entry_id)


async def async_detect_and_fix_old_entry(hass: HomeAssistant, config_entry: ConfigEntry):
    """Detect old entry. Called for every entry when HA find the versions don't match."""
    if config_entry.options["pages_data"] and "page" in config_entry.options["pages_data"][0]:
        # Detected a v1 entry
        config_entry.version = 1
        await async_migrate_entry(hass, config_entry)


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry):
    """Migrate old entry. Called for every entry when HA find the versions don't match."""
    _LOGGER.debug("Migrating from version %s", config_entry.version)

    if config_entry.version > CURRENT_ENTRY_VERSION:
        # This means the user has downgraded from a future version
        return False

    if config_entry.version == 1:
        old = {**config_entry.options}
        new = {}
        new["ip_address"] = old.get("ip_address")
        new["scan_interval"] = old.get("scan_interval")
        new["pages_data"] = []

        for old_page in old.get("pages_data"):
            if "PV" in old_page:
                new["pages_data"].append({"page_type": "PV", **old_page["PV"][0]})
            elif "texts" in old_page or "images" in old_page:
                new_page = {"page_type": "components", "components": []}

                for text in old_page.get("texts", []):
                    old_font = text.get("font", "FONT_PICO_8")
                    new_font = "PICO_8" if old_font == "FONT_PICO_8" else "GICKO" if old_font == "FONT_GICKO" else old_font

                    new_page["components"].append(
                        {"type": "text", "content": text.get("text", ""), "position": text.get("position", [0, 0]),
                         "font": new_font, "color": text.get("font_color", [255, 255, 255]), "align": text.get("align", "")})
                for image in old_page.get("images", []):
                    new_page["components"].append({"type": "image", "image_path": image.get("image", ""),
                                                   "position": image.get("position", [0, 0])})
                new["pages_data"].append(new_page)
            elif "channel" in old_page:
                new["pages_data"].append({"page_type": "channel", "id": old_page["channel"][0]["number"]})
            elif "clockId" in old_page:
                new["pages_data"].append({"page_type": "clock", "id": old_page["clockId"][0]["number"]})
            elif "Fuel" in old_page:
                new["pages_data"].append({"page_type": "fuel", **old_page["Fuel"][0]})
        hass.config_entries.async_update_entry(config_entry, options=new)
        config_entry.version = 2
        _LOGGER.debug("Migrated config to version 2. New config: %s", config_entry.options)

    if config_entry.version != CURRENT_ENTRY_VERSION:
        _LOGGER.error("Migration failed for entry %s.", config_entry.entry_id)
        return False

    _LOGGER.debug("Migration to version %s successful", config_entry.version)
    return True
