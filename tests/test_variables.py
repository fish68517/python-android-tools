import unittest

from scenario_runner.errors import ScenarioValidationError
from scenario_runner.variables import VariableResolver


class VariableResolverTest(unittest.TestCase):
    def test_preserves_type_for_exact_expression(self) -> None:
        resolver = VariableResolver({"display_id": 4})

        resolved = resolver.resolve({"displayId": "${variables.display_id}"})

        self.assertEqual(4, resolved["displayId"])
        self.assertIsInstance(resolved["displayId"], int)

    def test_random_value_is_reproducible_with_seed(self) -> None:
        variables = {
            "random_seed": 20260718,
            "delay": {"random": {"min": 1, "max": 100}},
        }

        first = VariableResolver(variables).variables["delay"]
        second = VariableResolver(variables).variables["delay"]

        self.assertEqual(first, second)

    def test_override_supports_dotted_keys(self) -> None:
        resolver = VariableResolver(
            {"timing": {"delay_ms": 100}},
            overrides=["timing.delay_ms=250"],
        )

        self.assertEqual(250, resolver.variables["timing"]["delay_ms"])

    def test_unknown_variable_fails(self) -> None:
        resolver = VariableResolver({})

        with self.assertRaises(ScenarioValidationError):
            resolver.resolve("${variables.missing}")


if __name__ == "__main__":
    unittest.main()
