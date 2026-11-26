from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .entity import PulseEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    bulbs = coord.data.bulbs
    has_link = bool(coord.data.links)
    ents: list[LightEntity] = []
    if len(bulbs) > 1:
        ents.append(PulseLight(coord, None, "All lights"))  # broadcast group
    for i, n in enumerate(bulbs, 1):
        if n == 0 and not has_link:
            ents.append(PulseLight(coord, n, "Light"))
        else:
            ents.append(PulseLight(coord, n, None, f"Pulse Bulb {i}"))
    async_add_entities(ents)


def _pct_to_ha(p: int) -> int:
    return max(1, round(p * 255 / 100)) if p else 0


def _ha_to_pct(b: int) -> int:
    return max(1, round(b * 100 / 255))


class PulseLight(PulseEntity, LightEntity):
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coord, node: int | None, name: str | None, device_name: str | None = None) -> None:
        super().__init__(coord, "light_all" if node is None else f"light_{node:08x}", node,
                         link=bool(coord.data.links), device_name=device_name)
        self._attr_name = name
        self._dest = P.BROADCAST if node is None else node

    def _state(self) -> P.LampState | None:
        data = self.coordinator.data
        if self.node is not None:
            return data.lamps.get(self.node)
        states = [data.lamps[n] for n in data.bulbs if n in data.lamps]
        if not states:
            return None
        first = states[0]
        return P.LampState(first.node, any(s.on for s in states), first.brightness1, first.brightness2)

    @property
    def available(self) -> bool:
        return super().available and self._state() is not None

    @property
    def is_on(self) -> bool | None:
        s = self._state()
        return None if s is None else s.on

    @property
    def brightness(self) -> int | None:
        s = self._state()
        if s is None:
            return None
        raw = s.brightness2 if s.brightness2 <= 100 else s.brightness1
        return _pct_to_ha(raw) if raw <= 100 else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        c = self.coordinator.client
        await c.set_power(True, self._dest)
        pct = None
        if ATTR_BRIGHTNESS in kwargs:
            pct = _ha_to_pct(kwargs[ATTR_BRIGHTNESS])
            await c.set_brightness(pct, self._dest)
        self._optimistic(True, pct)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.client.set_power(False, self._dest)
        self._optimistic(False, None)
        await self.coordinator.async_request_refresh()

    def _optimistic(self, on: bool, pct: int | None) -> None:
        lamps = self.coordinator.data.lamps
        targets = self.coordinator.data.bulbs if self.node is None else [self.node]
        for n in targets:
            s = lamps.get(n)
            if s is None:
                continue
            s.on = on
            if pct is not None:
                if self.node is None:
                    s.brightness1 = s.brightness2 = pct
                else:
                    s.brightness2 = pct
        self.coordinator.async_update_listeners()
