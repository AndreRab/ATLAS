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

SCHEMA = DataSchema(
    schema_id="metropt3",
    fields=dict.fromkeys(SIGNALS, "number")
    | dict.fromkeys(DIGITAL, "integer")
    | {"loaded_seconds": "integer"},
    units=SIGNALS | {"loaded_seconds": "s"},
)
