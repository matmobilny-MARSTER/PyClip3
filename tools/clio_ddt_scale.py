"""Offline arithmetic for already extracted integer values; no ECU I/O."""
from decimal import Decimal, DecimalException, localcontext
import re

NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?', re.ASCII)
LIMIT = Decimal('1e100')

def coefficient(value):
    if not isinstance(value, str) or len(value) > 64 or not NUMBER.fullmatch(value.strip()):
        raise ValueError('Invalid coefficient')
    result = Decimal(value.strip())
    if not result.is_finite() or abs(result) > LIMIT:
        raise ValueError('Coefficient outside limits')
    return result

def scale_definition(attributes):
    if not isinstance(attributes, dict) or set(attributes) - {'Step','Offset','DivideBy','Unit','Format'}:
        raise ValueError('Unsupported scaling attributes')
    step = coefficient(attributes.get('Step','1'))
    offset = coefficient(attributes.get('Offset','0'))
    divisor = coefficient(attributes.get('DivideBy','1'))
    if divisor == 0:
        raise ValueError('Zero divisor')
    unit = attributes.get('Unit')
    if unit is not None and (not isinstance(unit,str) or len(unit)>128):
        raise ValueError('Invalid unit')
    return step,offset,divisor,unit.strip() or None if unit is not None else None

def scale_integer(raw, attributes):
    if type(raw) is not int or abs(raw) > (2**64-1):
        raise ValueError('Expected previously decoded integer')
    step,offset,divisor,unit = scale_definition(attributes)
    try:
        with localcontext() as ctx:
            ctx.prec = 50
            value = (Decimal(raw)*step+offset)/divisor
    except DecimalException as exc:
        raise ValueError('Scaling failed') from exc
    if not value.is_finite() or abs(value)>LIMIT:
        raise ValueError('Scaled value outside limits')
    return {'value': str(value), 'unit': unit, 'status': 'arithmetic_only'}
