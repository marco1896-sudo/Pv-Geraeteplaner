"""Config Flow for PV Smart Start Planner."""
from __future__ import annotations

import json
import logging
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector

from .const import (
    DOMAIN,
    CONF_FORECAST_SENSORS,
    CONF_POWER_SENSOR,
    CONF_CONSUMPTION_SENSOR,
    CONF_GRID_SENSOR,
    CONF_BATTERY_SOC_SENSOR,
    CONF_DEVICES,
    CONF_SCAN_INTERVAL,
    CONF_PLANNING_DAYS,
    CONF_TIME_STEP,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_PLANNING_DAYS,
    DEFAULT_TIME_STEP,
)

_LOGGER = logging.getLogger(__name__)

# Default device configuration shown in UI
DEFAULT_DEVICES_JSON = json.dumps(
    [
        {
            "device_type": "washing_machine",
            "programs": [
                {
                    "name": "60°C Baumwolle",
                    "duration": 120,
                    "energy": 1.0,
                    "earliest_start": "06:00",
                    "latest_end": "22:00",
                    "priority": 2,
                },
            ],
        },
        {
            "device_type": "dishwasher",
            "programs": [
                {
                    "name": "Eco 50°",
                    "duration": 90,
                    "energy": 0.8,
                    "earliest_start": "07:00",
                    "latest_end": "22:00",
                    "priority": 3,
                },
            ],
        },
    ],
    indent=2,
    ensure_ascii=False,
)


def _sensor_selector(multiple: bool = False):
    return selector.selector(
        {
            "entity": {
                "domain": "sensor",
                "multiple": multiple,
            }
        }
    )


def _optional_sensor_selector():
    return selector.selector(
        {
            "entity": {
                "domain": "sensor",
                "multiple": False,
            }
        }
    )


def _build_base_schema(defaults: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_FORECAST_SENSORS,
                default=defaults.get(CONF_FORECAST_SENSORS, []),
            ): _sensor_selector(multiple=True),
            vol.Optional(
                CONF_POWER_SENSOR,
                default=defaults.get(CONF_POWER_SENSOR, ""),
            ): selector.selector({"entity": {"domain": "sensor"}}),
            vol.Optional(
                CONF_CONSUMPTION_SENSOR,
                default=defaults.get(CONF_CONSUMPTION_SENSOR, ""),
            ): selector.selector({"entity": {"domain": "sensor"}}),
            vol.Optional(
                CONF_GRID_SENSOR,
                default=defaults.get(CONF_GRID_SENSOR, ""),
            ): selector.selector({"entity": {"domain": "sensor"}}),
            vol.Optional(
                CONF_BATTERY_SOC_SENSOR,
                default=defaults.get(CONF_BATTERY_SOC_SENSOR, ""),
            ): selector.selector({"entity": {"domain": "sensor"}}),
            vol.Required(
                CONF_PLANNING_DAYS,
                default=defaults.get(CONF_PLANNING_DAYS, DEFAULT_PLANNING_DAYS),
            ): selector.selector({"number": {"min": 1, "max": 7, "step": 1, "mode": "box"}}),
            vol.Required(
                CONF_TIME_STEP,
                default=defaults.get(CONF_TIME_STEP, DEFAULT_TIME_STEP),
            ): selector.selector(
                {"number": {"min": 5, "max": 60, "step": 5, "mode": "box"}}
            ),
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): selector.selector(
                {"number": {"min": 5, "max": 120, "step": 5, "mode": "box"}}
            ),
        }
    )


def _build_devices_schema(defaults: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_DEVICES,
                default=defaults.get(CONF_DEVICES, DEFAULT_DEVICES_JSON),
            ): selector.selector({"text": {"multiline": True}}),
        }
    )


def _validate_devices_json(raw: str) -> list | None:
    """Return parsed list or None on error."""
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            return None
        return data
    except (json.JSONDecodeError, TypeError):
        return None


def _clean_optional(value: str) -> str | None:
    """Return None for empty strings (optional selectors)."""
    return value if value else None


class PVSmartStartConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for PV Smart Start Planner."""

    VERSION = 1

    def __init__(self) -> None:
        self._base_data: dict = {}

    async def async_step_user(self, user_input=None):
        errors = {}

        if user_input is not None:
            if not user_input.get(CONF_FORECAST_SENSORS):
                errors[CONF_FORECAST_SENSORS] = "no_forecast_sensor"
            else:
                # Normalise optional fields
                for key in (
                    CONF_POWER_SENSOR,
                    CONF_CONSUMPTION_SENSOR,
                    CONF_GRID_SENSOR,
                    CONF_BATTERY_SOC_SENSOR,
                ):
                    user_input[key] = _clean_optional(user_input.get(key, ""))

                self._base_data = user_input
                return await self.async_step_devices()

        return self.async_show_form(
            step_id="user",
            data_schema=_build_base_schema({}),
            errors=errors,
        )

    async def async_step_devices(self, user_input=None):
        errors = {}

        if user_input is not None:
            raw = user_input.get(CONF_DEVICES, "[]")
            parsed = _validate_devices_json(raw)
            if parsed is None:
                errors[CONF_DEVICES] = "invalid_devices_json"
            else:
                # Store raw JSON string; coordinator will parse it
                data = {**self._base_data, CONF_DEVICES: raw}
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="PV Smart Start Planner", data=data
                )

        return self.async_show_form(
            step_id="devices",
            data_schema=_build_devices_schema({}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PVSmartStartOptionsFlow(config_entry)


class PVSmartStartOptionsFlow(config_entries.OptionsFlow):
    """Options flow for PV Smart Start Planner."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry
        self._base_data: dict = {}

    def _current(self, key, fallback=None):
        return self._config_entry.options.get(
            key, self._config_entry.data.get(key, fallback)
        )

    async def async_step_init(self, user_input=None):
        errors = {}

        if user_input is not None:
            if not user_input.get(CONF_FORECAST_SENSORS):
                errors[CONF_FORECAST_SENSORS] = "no_forecast_sensor"
            else:
                for key in (
                    CONF_POWER_SENSOR,
                    CONF_CONSUMPTION_SENSOR,
                    CONF_GRID_SENSOR,
                    CONF_BATTERY_SOC_SENSOR,
                ):
                    user_input[key] = _clean_optional(user_input.get(key, ""))

                self._base_data = user_input
                return await self.async_step_devices()

        defaults = {
            CONF_FORECAST_SENSORS: self._current(CONF_FORECAST_SENSORS, []),
            CONF_POWER_SENSOR: self._current(CONF_POWER_SENSOR, ""),
            CONF_CONSUMPTION_SENSOR: self._current(CONF_CONSUMPTION_SENSOR, ""),
            CONF_GRID_SENSOR: self._current(CONF_GRID_SENSOR, ""),
            CONF_BATTERY_SOC_SENSOR: self._current(CONF_BATTERY_SOC_SENSOR, ""),
            CONF_PLANNING_DAYS: self._current(CONF_PLANNING_DAYS, DEFAULT_PLANNING_DAYS),
            CONF_TIME_STEP: self._current(CONF_TIME_STEP, DEFAULT_TIME_STEP),
            CONF_SCAN_INTERVAL: self._current(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        }

        return self.async_show_form(
            step_id="init",
            data_schema=_build_base_schema(defaults),
            errors=errors,
        )

    async def async_step_devices(self, user_input=None):
        errors = {}

        if user_input is not None:
            raw = user_input.get(CONF_DEVICES, "[]")
            parsed = _validate_devices_json(raw)
            if parsed is None:
                errors[CONF_DEVICES] = "invalid_devices_json"
            else:
                options = {**self._base_data, CONF_DEVICES: raw}
                return self.async_create_entry(title="", data=options)

        current_devices = self._current(CONF_DEVICES, DEFAULT_DEVICES_JSON)

        return self.async_show_form(
            step_id="devices",
            data_schema=_build_devices_schema({CONF_DEVICES: current_devices}),
            errors=errors,
        )
