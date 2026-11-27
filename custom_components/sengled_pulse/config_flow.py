from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .client import PulseError
from .const import (CONF_CHANNEL, CONF_LINK, CONF_HOST, CONF_IDLE, CONF_MAC, CONF_POLL, CONF_PORT, CONF_TRANSPORT,
                    DEFAULT_CHANNEL, DEFAULT_IDLE, DEFAULT_POLL, DEFAULT_PORT, DOMAIN, TRANSPORT_BT,
                    TRANSPORT_TCP)

MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
CONF_SKIP = "skip_test"


async def _test(data: dict) -> None:
    from . import make_client

    client = make_client(data, {CONF_IDLE: 0})
    try:
        try:
            await client.lamp_state(0)
        except PulseError:
            await client.speaker_state(0)
    finally:
        await client.close()


class PulseConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=[TRANSPORT_BT, TRANSPORT_TCP])

    async def _finish(self, data: dict, uid: str, title: str, skip: bool, step: str, schema) -> ConfigFlowResult:
        await self.async_set_unique_id(uid)
        self._abort_if_unique_id_configured()
        if not skip:
            try:
                await _test(data)
            except PulseError as err:
                msg = str(err)
                key = "no_bt_sockets" if "Bluetooth socket" in msg else "cannot_connect"
                return self.async_show_form(step_id=step, data_schema=schema, errors={"base": key},
                                            description_placeholders={"error": msg})
        return self.async_create_entry(title=title, data=data)

    async def async_step_bluetooth(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        schema = vol.Schema({
            vol.Required(CONF_MAC): str,
            vol.Required(CONF_CHANNEL, default=DEFAULT_CHANNEL): vol.All(int, vol.Range(1, 30)),
            vol.Optional(CONF_SKIP, default=False): bool,
        })
        if user_input is None:
            return self.async_show_form(step_id="bluetooth", data_schema=schema,
                                        description_placeholders={"error": ""})
        mac = user_input[CONF_MAC].strip().upper().replace("-", ":")
        if not MAC_RE.match(mac):
            return self.async_show_form(step_id="bluetooth", data_schema=schema, errors={CONF_MAC: "bad_mac"},
                                        description_placeholders={"error": ""})
        data = {CONF_TRANSPORT: TRANSPORT_BT, CONF_MAC: mac, CONF_CHANNEL: user_input[CONF_CHANNEL]}
        return await self._finish(data, mac, f"Sengled Pulse {mac[-5:]}", user_input[CONF_SKIP],
                                  "bluetooth", schema)

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        schema = vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(int, vol.Range(1, 65535)),
            vol.Optional(CONF_SKIP, default=False): bool,
        })
        if user_input is None:
            return self.async_show_form(step_id="tcp", data_schema=schema, description_placeholders={"error": ""})
        data = {CONF_TRANSPORT: TRANSPORT_TCP, CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_PORT: user_input[CONF_PORT]}
        uid = f"{data[CONF_HOST]}:{data[CONF_PORT]}"
        return await self._finish(data, uid, f"Sengled Pulse {uid}", user_input[CONF_SKIP], "tcp", schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PulseOptionsFlow()


class PulseOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_POLL, default=o.get(CONF_POLL, DEFAULT_POLL)): vol.All(int, vol.Range(10, 3600)),
            vol.Required(CONF_IDLE, default=o.get(CONF_IDLE, DEFAULT_IDLE)): vol.All(int, vol.Range(0, 3600)),
            vol.Required(CONF_LINK, default=o.get(CONF_LINK, "auto")): vol.In(["auto", "on", "off"]),
        }))
