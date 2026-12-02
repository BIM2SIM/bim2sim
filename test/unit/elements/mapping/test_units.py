"""Test conversion of IFC unit entities into pint units"""

import unittest

import ifcopenshell

from bim2sim.elements.mapping.units import parse_ifc, ureg


class TestParseIfcUnits(unittest.TestCase):

    def setUp(self):
        self.file = ifcopenshell.file(schema='IFC4')

    def si(self, unit_type, name, prefix=None):
        return self.file.create_entity(
            'IfcSIUnit', UnitType=unit_type, Prefix=prefix, Name=name)

    def conversion(self, name, unit_type, measure, factor, base, offset=None):
        exponents = self.file.create_entity(
            'IfcDimensionalExponents', 0, 0, 0, 0, 0, 0, 0)
        attrs = dict(
            Dimensions=exponents, UnitType=unit_type, Name=name,
            ConversionFactor=self.file.create_entity(
                'IfcMeasureWithUnit',
                self.file.create_entity(measure, factor), base))
        if offset is None:
            return self.file.create_entity('IfcConversionBasedUnit', **attrs)
        return self.file.create_entity(
            'IfcConversionBasedUnitWithOffset', ConversionOffset=offset,
            **attrs)

    def assertSameUnit(self, unit, expected):
        actual = (1 * unit).to_base_units()
        expected = (1 * ureg.parse_units(expected)).to_base_units()
        self.assertEqual(actual.units, expected.units)
        self.assertAlmostEqual(actual.magnitude, expected.magnitude,
                               delta=1e-9 * abs(expected.magnitude))

    def test_si_units(self):
        self.assertSameUnit(parse_ifc(self.si('LENGTHUNIT', 'METRE')), 'm')
        self.assertSameUnit(
            parse_ifc(self.si('LENGTHUNIT', 'METRE', 'MILLI')), 'mm')
        self.assertSameUnit(
            parse_ifc(self.si('AREAUNIT', 'SQUARE_METRE')), 'm**2')

    def test_conversion_based_length_units(self):
        metre = self.si('LENGTHUNIT', 'METRE')
        foot = self.conversion(
            'FOOT', 'LENGTHUNIT', 'IfcLengthMeasure', 0.3048, metre)
        inch = self.conversion(
            'INCH', 'LENGTHUNIT', 'IfcLengthMeasure', 0.0254, metre)
        self.assertSameUnit(parse_ifc(foot), 'foot')
        self.assertSameUnit(parse_ifc(inch), 'inch')
        self.assertAlmostEqual(
            (10 * parse_ifc(foot)).to(ureg.meter).magnitude, 3.048)

    def test_conversion_based_area_unit(self):
        square_metre = self.si('AREAUNIT', 'SQUARE_METRE')
        square_foot = self.conversion(
            'SQUARE FOOT', 'AREAUNIT', 'IfcAreaMeasure', 0.09290304,
            square_metre)
        self.assertSameUnit(parse_ifc(square_foot), 'foot**2')

    def test_degree(self):
        radian = self.si('PLANEANGLEUNIT', 'RADIAN')
        degree = self.conversion(
            'DEGREE', 'PLANEANGLEUNIT', 'IfcPlaneAngleMeasure',
            0.0174532925199433, radian)
        self.assertSameUnit(parse_ifc(degree), 'degree')

    def test_unknown_name_uses_conversion_factor(self):
        metre = self.si('LENGTHUNIT', 'METRE')
        unit = self.conversion(
            'SURVEYOR UNIT', 'LENGTHUNIT', 'IfcLengthMeasure', 0.3048, metre)
        self.assertSameUnit(parse_ifc(unit), 'foot')

    def test_name_that_disagrees_with_factor_uses_factor(self):
        # the file says 1 FOOT = 0.5 m: trust the file, not the name
        metre = self.si('LENGTHUNIT', 'METRE')
        unit = self.conversion(
            'FOOT', 'LENGTHUNIT', 'IfcLengthMeasure', 0.5, metre)
        self.assertAlmostEqual(
            (1 * parse_ifc(unit)).to(ureg.meter).magnitude, 0.5)

    def test_fahrenheit_with_offset(self):
        kelvin = self.si('THERMODYNAMICTEMPERATUREUNIT', 'KELVIN')
        fahrenheit = self.conversion(
            'FAHRENHEIT', 'THERMODYNAMICTEMPERATUREUNIT',
            'IfcThermodynamicTemperatureMeasure', 5 / 9, kelvin, -459.67)
        unit = parse_ifc(fahrenheit)
        for f_value, c_value in ((32, 0), (212, 100), (-40, -40)):
            self.assertAlmostEqual(
                ureg.Quantity(f_value, unit).to('degree_Celsius').magnitude,
                c_value)

    def test_derived_units(self):
        watt = self.si('POWERUNIT', 'WATT')
        kelvin = self.si('THERMODYNAMICTEMPERATUREUNIT', 'KELVIN')
        metre = self.si('LENGTHUNIT', 'METRE')
        kilogram = self.si('MASSUNIT', 'GRAM', 'KILO')
        joule = self.si('ENERGYUNIT', 'JOULE')

        def derived(unit_type, *elements):
            return self.file.create_entity(
                'IfcDerivedUnit', UnitType=unit_type, Elements=[
                    self.file.create_entity('IfcDerivedUnitElement', u, e)
                    for u, e in elements])

        conductivity = derived(
            'THERMALCONDUCTANCEUNIT', (watt, 1), (metre, -1), (kelvin, -1))
        heat_capacity = derived(
            'SPECIFICHEATCAPACITYUNIT', (joule, 1), (kilogram, -1),
            (kelvin, -1))
        density = derived('MASSDENSITYUNIT', (kilogram, 1), (metre, -3))
        self.assertSameUnit(parse_ifc(conductivity), 'W/(m*K)')
        self.assertSameUnit(parse_ifc(heat_capacity), 'J/(kg*K)')
        self.assertSameUnit(parse_ifc(density), 'kg/m**3')
        self.assertSameUnit(parse_ifc(conductivity.Elements[0]), 'W')


if __name__ == '__main__':
    unittest.main()
