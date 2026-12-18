from atlas.core.contracts import DataSchema

SIGNALS = {
    "x_position": "mm",
    "y_position": "mm",
    "laser_power": "W",
    "scan_speed": "mm/s",
}
SCHEMA = DataSchema(
    schema_id="nist_ams_100_69",
    fields={"build_time_us": "integer"} | dict.fromkeys(SIGNALS, "command_measured"),
    units={"build_time_us": "µs"} | SIGNALS,
)
