"""Explicit unit conversions for previously decoded, offline measurements.

No DDT formula inference, raw response decoding or vehicle communication.
"""
from decimal import Decimal, localcontext, DecimalException
import math

UNITS = {
    "engine_speed": "rpm", "vehicle_speed": "km/h", "coolant_temperature": "°C",
    "intake_air_temperature": "°C", "manifold_pressure": "kPa",
    "battery_voltage": "V", "fuel_trim_short": "%",
    "fuel_trim_long": "%", "throttle_position": "%",
    "pedal_position": "%", "lambda_upstream_voltage": "V",
    "lambda_downstream_voltage": "V",
}
# (multiplier, offset, divisor), expressed exactly in decimal notation.
CONVERSIONS = {
    "°C": {"°F": ("5", "-160", "9"), "K": ("1", "-273.15", "1")},
    "kPa": {"Pa": ("1", "0", "1000"), "hPa": ("1", "0", "10"),
            "mbar": ("1", "0", "10"), "bar": ("100", "0", "1")},
    "V": {"mV": ("1", "0", "1000")},
    "rpm": {"r/min": ("1", "0", "1"), "rev/min": ("1", "0", "1")},
}
# Prevent overflow in descriptive statistics even for hostile JSON integers.
MAX_MAGNITUDE = 1e100

def numeric(value):
    return type(value) in (float, int) and -MAX_MAGNITUDE <= value <= MAX_MAGNITUDE

def supported_unit(key, unit):
    canonical = UNITS.get(key)
    return isinstance(unit, str) and canonical is not None and (
        unit == canonical or unit in CONVERSIONS.get(canonical, {}))

def normalize_value(key, unit, value):
    if not supported_unit(key, unit):
        raise ValueError("Unsupported unit")
    if not numeric(value):
        raise ValueError("Invalid numeric value")
    if unit == UNITS[key]:
        return value
    try:
        with localcontext() as ctx:
            ctx.prec = 40
            multiplier, offset, divisor = map(Decimal, CONVERSIONS[UNITS[key]][unit])
            result = float((Decimal(str(value))*multiplier + offset)/divisor)
    except (DecimalException, OverflowError) as exc:
        raise ValueError("Conversion failed") from exc
    if not math.isfinite(result) or not numeric(result):
        raise ValueError("Converted value outside numeric limits")
    return result
