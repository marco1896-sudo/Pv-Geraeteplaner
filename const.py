"""Constants for PV Smart Start Planner."""

DOMAIN = "pv_smart_start"
PLATFORMS = ["sensor"]

# Config keys
CONF_FORECAST_SENSORS = "forecast_sensors"
CONF_POWER_SENSOR = "power_sensor"
CONF_CONSUMPTION_SENSOR = "consumption_sensor"
CONF_GRID_SENSOR = "grid_sensor"
CONF_BATTERY_SOC_SENSOR = "battery_soc_sensor"
CONF_DEVICES = "devices"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_PLANNING_DAYS = "planning_days"
CONF_TIME_STEP = "time_step"

# Defaults
DEFAULT_SCAN_INTERVAL = 30  # minutes
DEFAULT_PLANNING_DAYS = 3
DEFAULT_TIME_STEP = 15  # minutes

# Device types
DEVICE_WASHING_MACHINE = "washing_machine"
DEVICE_DISHWASHER = "dishwasher"
DEVICE_DRYER = "dryer"
DEVICE_CUSTOM = "custom"

DEVICE_TYPES = [
    DEVICE_WASHING_MACHINE,
    DEVICE_DISHWASHER,
    DEVICE_DRYER,
    DEVICE_CUSTOM,
]

# Preset device profiles (name, duration_min, energy_kwh)
DEVICE_PRESETS = {
    DEVICE_WASHING_MACHINE: {"duration": 120, "energy": 1.0},
    DEVICE_DISHWASHER: {"duration": 90, "energy": 0.8},
    DEVICE_DRYER: {"duration": 100, "energy": 2.5},
}

# Program keys
PROG_NAME = "name"
PROG_DURATION = "duration"        # minutes
PROG_ENERGY = "energy"            # kWh
PROG_EARLIEST_START = "earliest_start"  # "HH:MM"
PROG_LATEST_END = "latest_end"          # "HH:MM"
PROG_PRIORITY = "priority"        # 1 (high) – 5 (low)

# Sensor attribute keys
ATTR_BEST_START = "best_start"
ATTR_BEST_END = "best_end"
ATTR_SCORE = "score"
ATTR_PV_COVERAGE = "pv_coverage"
ATTR_RECOMMENDATION = "recommendation"
ATTR_ALL_RECOMMENDATIONS = "all_recommendations"
ATTR_DEVICE_NAME = "device_name"
ATTR_PROGRAM_NAME = "program_name"

# Coordinator update key
UPDATE_LISTENER = "update_listener"
