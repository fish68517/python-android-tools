import tempfile
import unittest
from pathlib import Path

from scenario_runner.errors import ScenarioValidationError
from scenario_runner.scenario import apply_profile, load_scenario, validate_scenario


class ScenarioValidationTest(unittest.TestCase):
    def test_default_profile_is_optional(self) -> None:
        scenario = {
            "version": 1,
            "name": "minimal",
            "adapters": {},
            "steps": [{"action": "wait", "ms": 1}],
        }
        validate_scenario(scenario)

        resolved = apply_profile(scenario, "default")

        self.assertEqual("default", resolved["_profile_name"])

    def test_undefined_adapter_is_rejected(self) -> None:
        scenario = {
            "version": 1,
            "name": "invalid",
            "adapters": {},
            "steps": [{"action": "adb", "adapter": "missing", "command": []}],
        }

        with self.assertRaises(ScenarioValidationError):
            validate_scenario(scenario)

    def test_invalid_yaml_reports_file_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.yaml"
            path.write_text("name: [", encoding="utf-8")

            with self.assertRaises(ScenarioValidationError):
                load_scenario(path)


if __name__ == "__main__":
    unittest.main()
