"""DataUpdateCoordinator for PV Smart Start Planner."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    CONF_FORECAST_SENSORS,
    CONF_POWER_SENSOR,
    CONF_CONSUMPTION_SENSOR,
    CONF_GRID_SENSOR,
    CONF_BATTERY_SOC_SENSOR,
    CONF_DEVICES,
    CONF_PLANNING_DAYS,
    CONF_TIME_STEP,
    DEFAULT_PLANNING_DAYS,
    DEFAULT_TIME_STEP,
)
from .optimizer import ForecastPoint, optimize_all_programs

_LOGGER = logging.getLogger(__name__)


def _get_cfg(entry: ConfigEntry, key: str, default=None):
    """Read from options first, then data."""
    return entry.options.get(key, entry.data.get(key, default))


def _parse_forecast_from_state(state) -> list[ForecastPoint]:
    """
    Try to extract a time-series forecast from a sensor state / attributes.

    Supports common formats:
    - attribute 'forecast': list of {datetime/period, pv_estimate/watts/power_w}
    - attribute 'detailedForecast': same
    - plain numeric state as a single current-power point
    """
    if state is None or state.state in ("unavailable", "unknown", ""):
        return []

    points: list[ForecastPoint] = []

    # Try structured forecast attributes first
    for attr_key in ("forecast", "detailedForecast", "hourly_forecast", "forecasts"):
        forecast_list = state.attributes.get(attr_key)
        if isinstance(forecast_list, list):
            for entry in forecast_list:
                if not isinstance(entry, dict):
                    continue
                # Find datetime
                dt_val = (
                    entry.get("datetime")
                    or entry.get("period_start")
                    or entry.get("period")
                    or entry.get("time")
                )
                # Find power
                power_val = (
                    entry.get("pv_estimate")   # Forecast.Solar (kW)
                    or entry.get("pv_estimate10")
                    or entry.get("power_w")    # generic W
                    or entry.get("watts")
                    or entry.get("value")
                    or 0
                )
                if dt_val is None:
                    continue
                try:
                    if isinstance(dt_val, str):
                        dt = datetime.fromisoformat(dt_val.replace("Z", "+00:00"))
                    elif isinstance(dt_val, datetime):
                        dt = dt_val
                    else:
                        continue

                    power_w = float(power_val)
                    # Forecast.Solar returns kW → convert
                    if attr_key in ("forecast", "detailedForecast") and power_w < 50:
                        power_w *= 1000  # kW → W

                    points.append(ForecastPoint(dt=dt.replace(tzinfo=None), power_w=power_w))
                except (ValueError, TypeError):
                    continue

            if points:
                return points

    # Fallback: treat current state as a single power point
    try:
        power_w = float(state.state)
        points.append(ForecastPoint(dt=datetime.now(), power_w=power_w))
    except (ValueError, TypeError):
        pass

    return points


class PVSmartStartCoordinator(DataUpdateCoordinator):
    """Coordinator that fetches sensor data and runs the optimizer."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=update_interval,
        )
        self.entry = entry

    def _state(self, entity_id: str | None):
        if not entity_id:
            return None
        return self.hass.states.get(entity_id)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data and run optimizer."""
        forecast_sensor_ids: list[str] = _get_cfg(
            self.entry, CONF_FORECAST_SENSORS, []
        )
        planning_days: int = int(
            _get_cfg(self.entry, CONF_PLANNING_DAYS, DEFAULT_PLANNING_DAYS)
        )
        time_step: int = int(
            _get_cfg(self.entry, CONF_TIME_STEP, DEFAULT_TIME_STEP)
        )
        devices_raw: str = _get_cfg(self.entry, CONF_DEVICES, "[]")

        # Parse devices JSON
        try:
            devices: list[dict] = json.loads(devices_raw)
        except (json.JSONDecodeError, TypeError):
            _LOGGER.warning("Could not parse devices JSON, using empty list")
            devices = []

        if not devices:
            return {"results": [], "forecast_points": 0, "error": "no_devices"}

        # Collect forecast data from all configured forecast sensors
        all_forecast_points: list[ForecastPoint] = []
        for sensor_id in forecast_sensor_ids:
            state = self._state(sensor_id)
            points = _parse_forecast_from_state(state)
            all_forecast_points.extend(points)
            if not points:
                _LOGGER.debug("No forecast points from sensor %s", sensor_id)

        # Deduplicate by datetime and sort
        seen: set = set()
        unique_points: list[ForecastPoint] = []
        for p in sorted(all_forecast_points, key=lambda x: x.dt):
            if p.dt not in seen:
                seen.add(p.dt)
                unique_points.append(p)

        if not unique_points:
            _LOGGER.warning(
                "No forecast data available. Optimizer will score all slots equally."
            )

        # Optional sensor readings (stored for sensor attributes)
        extra: dict[str, Any] = {}
        for key, conf_key in (
            ("power_w", CONF_POWER_SENSOR),
            ("consumption_w", CONF_CONSUMPTION_SENSOR),
            ("grid_w", CONF_GRID_SENSOR),
            ("battery_soc", CONF_BATTERY_SOC_SENSOR),
        ):
            state = self._state(_get_cfg(self.entry, conf_key))
            if state and state.state not in ("unavailable", "unknown"):
                try:
                    extra[key] = float(state.state)
                except (ValueError, TypeError):
                    pass

        # Run optimizer
        try:
            results = await self.hass.async_add_executor_job(
                optimize_all_programs,
                devices,
                unique_points,
                planning_days,
                time_step,
                None,  # now – let optimizer use datetime.now()
            )
        except Exception as exc:  # noqa: BLE001
            raise UpdateFailed(f"Optimizer error: {exc}") from exc

        return {
            "results": results,
            "forecast_points": len(unique_points),
            "extra": extra,
        }
