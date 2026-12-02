"""Module contains the unit registry for all params

To handle different unit definitions in IFC files and get accurate values when
exporting later to simulation models, we use pint to maintain and check correct
unit definitions throughout the whole bim2sim chain. To get the correct units
when loading the IFC we convert IFC units to pint units.
"""

import re

from pint import UnitRegistry, set_application_registry

# to avoid temperature problems
ureg = UnitRegistry(autoconvert_offset_to_baseunit=True)
set_application_registry(ureg)
ureg.define('watthour = watt * hour = Wh')
ureg.define('percent = 0.01*count = %')
ureg.define('EUR = currency')
ureg.define('USD = currency')
ureg.define('GBP  = currency')

# TODO:multiple ifc files
# ifc units are up2date to ifc 4.3
ifc_pint_unitmap = {
    'AMPERE': 'ampere',
    'BECQUEREL': 'becquerel',
    'CANDELA': 'candela',
    'COULOMB': 'coulomb',
    'CUBIC_METRE': 'cubic metre',
    'DEGREE_CELSIUS': 'degree_Celsius',
    'FARAD': 'farad',
    'GRAM': 'gram',
    'GRAY': 'gray',
    'HENRY': 'henry',
    'HERTZ': 'hertz',
    'JOULE': 'joule',
    'KELVIN': 'kelvin',
    'LUMEN': 'lumen',
    'LUX': 'lux',
    'METRE': 'metre',
    'MOLE': 'mole',
    'NEWTON': 'newton',
    'OHM': 'ohm',
    'PASCAL': 'pascal',
    'RADIAN': 'radian',
    'SECOND': 'second',
    'SIEMENS': 'siemens',
    'SIEVERT': 'sievert',
    'SQUARE_METRE': 'square metre',
    'STERADIAN': 'steradian',
    'TESLA': 'tesla',
    'VOLT': 'volt',
    'WATT': 'watt',
    'WEBER': 'weber',
}


def _parse_conversion_based_unit(unit_entity):
    """Convert an IfcConversionBasedUnit(WithOffset) such as FOOT or DEGREE.

    The pint unit with the same name is used when pint knows it and it agrees
    with the IFC conversion factor (FOOT -> foot, DEGREE -> degree). Otherwise
    a unit is defined from the IFC conversion factor itself, so the value in
    the file is never read in the wrong unit.
    """
    factor = unit_entity.ConversionFactor.ValueComponent.wrappedValue
    base_unit = parse_ifc(unit_entity.ConversionFactor.UnitComponent)
    expected = (factor * base_unit).to_base_units()
    offset = getattr(unit_entity, 'ConversionOffset', None) or 0
    name = unit_entity.Name.strip().lower()
    candidates = (name, name.replace(' ', '_'), 'degree_' + name)
    if offset:
        # Exporters disagree on how factor and offset combine (for FAHRENHEIT
        # some write 5/9, others 1.8), so only trust a temperature unit that
        # pint knows by name, where the offset is built in.
        for candidate in candidates:
            try:
                unit = ureg.parse_units(candidate)
            except Exception:
                continue
            if (1 * unit).dimensionality == expected.dimensionality:
                return unit
        raise NotImplementedError(
            f"Unknown unit with conversion offset: {unit_entity.Name}")
    for candidate in candidates:
        try:
            unit = ureg.parse_units(candidate)
        except Exception:
            continue
        actual = (1 * unit).to_base_units()
        if actual.units == expected.units and \
                abs(actual.magnitude - expected.magnitude) <= \
                1e-6 * abs(expected.magnitude):
            return unit
    pint_name = 'ifc_' + re.sub(r'\W+', '_', name).strip('_')
    if pint_name not in ureg:
        ureg.define(f'{pint_name} = {factor!r} * {base_unit}')
    return ureg.parse_units(pint_name)


def parse_ifc(unit_entity):
    """Convert an IFC unit entity into a pint unit."""
    unit_type = unit_entity.is_a()
    if unit_type == 'IfcDerivedUnit':
        unit = ureg.dimensionless
        for element in unit_entity.Elements:
            unit = unit * parse_ifc(element)
        return unit
    elif unit_type == 'IfcSIUnit':
        prefix_string = unit_entity.Prefix.lower() if unit_entity.Prefix else ''
        unit = ureg.parse_units(
            '{}{}'.format(prefix_string, ifc_pint_unitmap[unit_entity.Name]))
        return unit
    elif unit_type in [
        'IfcConversionBasedUnit',
        'IfcConversionBasedUnitWithOffset'
    ]:
        return _parse_conversion_based_unit(unit_entity)
    elif unit_type == 'IfcMonetaryUnit':
        currency = unit_entity.Currency
        try:
            unit = ureg.parse_units(currency)
        except:
            unit = ureg.dimensionless
        return unit
    elif unit_type == 'IfcDerivedUnitElement':
        return parse_ifc(unit_entity.Unit) ** unit_entity.Exponent
    elif unit_type == 'IfcMeasureWithUnit':
        return parse_ifc(unit_entity.UnitComponent)
    else:
        raise NotImplementedError(f"Found {unit_type} and can't convert it to"
                                  f"Pint unit in Python.")
    # TODO: IfcDimensionalExponents,IfcContextDependentUnit
