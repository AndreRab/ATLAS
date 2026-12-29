from atlas.core.contracts import DataSchema

SIGNALS = {
    "spindle_speed": "rpm",
    "spindle_active_power": "W",
    "spindle_torque": "N·m",
    "x_axis_feed": "mm/min",
    "y_axis_feed": "mm/min",
    "z_axis_feed": "mm/min",
}

SCHEMA = DataSchema(
    schema_id="cnc_milling",
    fields=dict.fromkeys(SIGNALS, "number")
    | {
        "tool_id": "string",
        "process_phase": "integer",
        "program_line_number": "integer",
        "program_status": "integer",
    },
    units=SIGNALS,
)
