from atlas.core.contracts import DataSchema

SIGNALS = {
    "TP2": "bar",
    "TP3": "bar",
    "H1": "bar",
    "DV_pressure": "bar",
    "Reservoirs": "bar",
    "Oil_temperature": "°C",
    "Motor_current": "A",
}

DIGITAL = (
    "COMP",
    "DV_eletric",
    "Towers",
    "MPG",
    "LPS",
    "Pressure_switch",
    "Oil_level",
    "Caudal_impulses",
)

FEATURE_UNITS = {
    "pressure_change_60s": "bar",
    "motor_current_mean_60s": "A",
    "duty_cycle_10min": "%",
}

SCHEMA = DataSchema(
    schema_id="metropt3",
    fields=dict.fromkeys(SIGNALS, "number")
    | dict.fromkeys(DIGITAL, "integer")
    | dict.fromkeys(FEATURE_UNITS, "number")
    | {"loaded_seconds": "integer"},
    units=SIGNALS | FEATURE_UNITS | {"loaded_seconds": "s"},
)
