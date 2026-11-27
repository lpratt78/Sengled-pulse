from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .client import PulseClient
from .const import (CONF_CHANNEL, CONF_LINK, CONF_HOST, CONF_IDLE, CONF_MAC, CONF_POLL, CONF_PORT,
                    CONF_TRANSPORT, DEFAULT_CHANNEL, DEFAULT_IDLE, DEFAULT_POLL, TRANSPORT_BT)
from .coordinator import PulseCoordinator

PLATFORMS = [Platform.LIGHT, Platform.NUMBER, Platform.SWITCH]

type PulseConfigEntry = ConfigEntry[PulseCoordinator]


def make_client(data: dict, options: dict | None = None) -> PulseClient:
    opts = options or {}
    idle = opts.get(CONF_IDLE, DEFAULT_IDLE)
    if data[CONF_TRANSPORT] == TRANSPORT_BT:
        return PulseClient(mac=data[CONF_MAC], channel=int(data.get(CONF_CHANNEL, DEFAULT_CHANNEL)),
                           idle_disconnect=idle)
    return PulseClient(host=data[CONF_HOST], port=int(data[CONF_PORT]), idle_disconnect=idle)


async def async_setup_entry(hass: HomeAssistant, entry: PulseConfigEntry) -> bool:
    client = make_client(entry.data, entry.options)
    coordinator = PulseCoordinator(hass, entry, client, entry.options.get(CONF_POLL, DEFAULT_POLL),
                                   entry.options.get(CONF_LINK, "auto"))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: PulseConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PulseConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.client.close()
    return ok
