import tempfile
import unittest
from pathlib import Path

from scenario_runner.adapters.adb import AndroidBroadcastAdapter


class AndroidBroadcastAdapterTest(unittest.TestCase):
    def test_dry_run_builds_typed_extras_and_payload(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            adapter = AndroidBroadcastAdapter(
                "bridge",
                {"type": "android_broadcast", "adb_path": "adb", "serial": "SERIAL"},
                run_dir=Path(directory),
                dry_run=True,
            )

            output = adapter.send(
                {
                    "action": "com.example.ACTION",
                    "extras": {"displayId": 4, "enabled": True},
                    "payload": {"owner": "Mirror"},
                }
            )

        self.assertIn("-s SERIAL", output)
        self.assertIn("--ei displayId 4", output)
        self.assertIn("--ez enabled true", output)
        self.assertIn("--es payload", output)


if __name__ == "__main__":
    unittest.main()
