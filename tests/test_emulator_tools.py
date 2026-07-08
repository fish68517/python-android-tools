from __future__ import annotations

import unittest
from pathlib import Path

from workbench.emulator_tools import (
    DEFAULT_AVD_HOME,
    DEFAULT_EMULATOR_PATH,
    guess_avd_names,
)


class EmulatorToolsTest(unittest.TestCase):
    def test_guess_avd_names_prefers_automotive_for_aaos(self) -> None:
        aaos_name, phone_name = guess_avd_names(
            ["Small_Phone", "automotive_API_33"]
        )

        self.assertEqual(aaos_name, "automotive_API_33")
        self.assertEqual(phone_name, "Small_Phone")

    def test_guess_avd_names_prefers_automotive_api_33_over_ultrawide(self) -> None:
        aaos_name, phone_name = guess_avd_names(
            ["Automotive_Ultrawide", "automotive_API_33", "Small_Phone"]
        )

        self.assertEqual(aaos_name, "automotive_API_33")
        self.assertEqual(phone_name, "Automotive_Ultrawide")

    def test_default_avd_home_is_expected_drive(self) -> None:
        self.assertEqual(DEFAULT_AVD_HOME, Path(r"E:\AndroidCache\AVD"))

    def test_default_emulator_path_is_expected_drive(self) -> None:
        self.assertEqual(
            DEFAULT_EMULATOR_PATH,
            Path(r"E:\AndroidCache\AVD\emulator\emulator.exe"),
        )


if __name__ == "__main__":
    unittest.main()
