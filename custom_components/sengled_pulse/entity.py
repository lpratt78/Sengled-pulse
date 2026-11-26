from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PulseCoordinator


class PulseEntity(CoordinatorEntity[PulseCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PulseCoordinator, key: str, node: int | None = None, link: bool = False,
                 device_name: str | None = None) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        base = entry.unique_id or entry.entry_id
        self.node = node
        self._attr_unique_id = f"{base}_{key}"
        link = link or bool(coordinator.data and coordinator.data.links)
        if node is None or node == 0:
            ident, name = base, entry.title
            model = "Pulse Link (C01-BR30NA LINK)" if link else "Pulse BR30 (C01-BR30)"
        else:
            ident, name = f"{base}_{node:08x}", device_name or f"Pulse bulb {node:08x}"
            model = "Pulse BR30 (C01-BR30)"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, ident)}, name=name, manufacturer="Sengled",
            model=model,
            via_device=(DOMAIN, base) if ident != base else None,
        )
