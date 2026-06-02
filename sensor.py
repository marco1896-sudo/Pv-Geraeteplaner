"""Sensor platform for PV Smart Start Planner."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    ATTR_BEST_START,
    ATTR_BEST_END,
    ATTR_SCORE,
    ATTR_PV_COVERAGE,
    ATTR_RECOMMENDATION,
    ATTR_ALL_RECOMMENDATIONS,
    ATTR_DEVICE_NAME,
    ATTR_PROGRAM_NAME,
)
from .coordinator import PVSmartStartCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PV Smart Start sensors from a config entry."""
    coordinator: PVSmartStartCoordinator = hass.data[DOMAIN][entry.entry_id]

    # We need at least one coordinator refresh to know which programs exist
    entities: list[SensorEntity] = []

    results: list[dict] = coordinator.data.get("results", []) if coordinator.data else []

    for idx, result in enumerate(results):
        device_type = result.get("device_type", "device")
        program_name = result.get("program_name", f"program_{idx}")
        slug = _slugify(f"{device_type}_{program_name}")

        entities.append(
            PVSmartStartSensor(
                coordinator=coordinator,
                entry=entry,
                result_index=idx,
                unique_suffix=slug,
                device_type=device_type,
                program_name=program_name,
            )
        )

    # One global sensor with full JSON
    entities.append(
        PVSmartStartJsonSensor(coordinator=coordinator, entry=entry)
    )

    async_add_entities(entities, True)


def _slugify(text: str) -> str:
    return text.lower().replace(" ", "_").replace("-", "_")


def _format_dt(iso_str: str | None) -> str | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%d.%m. %H:%M")
    except (ValueError, TypeError):
        return iso_str


class PVSmartStartSensor(CoordinatorEntity, SensorEntity):
    """Sensor for a single device program recommendation."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: PVSmartStartCoordinator,
        entry: ConfigEntry,
        result_index: int,
        unique_suffix: str,
        device_type: str,
        program_name: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._index = result_index
        self._device_type = device_type
        self._program_name = program_name
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_name = f"PV Start – {device_type} – {program_name}"
        self._attr_icon = "mdi:solar-power"

    @property
    def _result(self) -> dict[str, Any]:
        if not self.coordinator.data:
            return {}
        results = self.coordinator.data.get("results", [])
        if self._index < len(results):
            return results[self._index]
        return {}

    @property
    def native_value(self) -> str | None:
        """Best start time as human-readable string."""
        return _format_dt(self._result.get("best_start"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self._result
        return {
            ATTR_DEVICE_NAME: self._device_type,
            ATTR_PROGRAM_NAME: self._program_name,
            ATTR_BEST_START: r.get("best_start"),
            ATTR_BEST_END: r.get("best_end"),
            ATTR_SCORE: r.get("score"),
            ATTR_PV_COVERAGE: r.get("pv_coverage"),
            "available_pv_kwh": r.get("available_pv_kwh"),
            ATTR_RECOMMENDATION: r.get("recommendation"),
            "alternatives": r.get("alternatives", []),
        }


class PVSmartStartJsonSensor(CoordinatorEntity, SensorEntity):
    """Sensor that exposes the full JSON recommendations list."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:code-json"

    def __init__(
        self,
        coordinator: PVSmartStartCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_all_recommendations"
        self._attr_name = "PV Smart Start – Alle Empfehlungen"

    @property
    def native_value(self) -> str:
        if not self.coordinator.data:
            return "[]"
        results = self.coordinator.data.get("results", [])
        return json.dumps(results, ensure_ascii=False)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        return {
            "forecast_points": data.get("forecast_points", 0),
            "result_count": len(data.get("results", [])),
            **data.get("extra", {}),
        }
