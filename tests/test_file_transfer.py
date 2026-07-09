from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from workbench.file_transfer import (
    _manifest_from_plan,
    build_transfer_plan,
    bluetooth_peer_display,
    bluetooth_peers_from_config,
    normalize_bluetooth_address,
    parse_wifi_endpoint,
    safe_destination_path,
    wifi_network_diagnostics,
    wifi_peer_display,
    wifi_peers_from_config,
)


class FileTransferHelpersTest(unittest.TestCase):
    def test_build_transfer_plan_preserves_selected_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = root / "first"
            second = root / "second"
            first.mkdir()
            second.mkdir()
            (first / "data.bin").write_bytes(b"abc")
            (second / "data.bin").write_bytes(b"defg")

            plan = build_transfer_plan([first / "data.bin", second / "data.bin"])

        file_entries = [entry for entry in plan if not entry.is_dir]
        self.assertEqual(
            [entry.relative_path for entry in file_entries],
            ["data.bin", "data.bin (2)"],
        )
        self.assertEqual([entry.size for entry in file_entries], [3, 4])

    def test_safe_destination_rejects_parent_escape(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(ValueError):
                safe_destination_path(Path(temp_dir), "../escape.txt")

    def test_normalize_bluetooth_address(self) -> None:
        self.assertEqual(
            normalize_bluetooth_address("aa-bb-cc-dd-ee-ff"),
            "AA:BB:CC:DD:EE:FF",
        )

    def test_bluetooth_peers_include_configured_mnemonics(self) -> None:
        peers = bluetooth_peers_from_config(
            {
                "file_transfer_bluetooth_peers": [
                    {"name": "OA本", "address": "c4-75-ab-f6-d8-1b"},
                    {"name": "开发本", "address": "18:1d:ea:4b:76:b5"},
                ]
            }
        )

        self.assertEqual(peers[0], {"name": "OA本", "address": "C4:75:AB:F6:D8:1B"})
        self.assertEqual(bluetooth_peer_display(peers[1]), "开发本 (18:1D:EA:4B:76:B5)")

    def test_wifi_peers_include_configured_mnemonics(self) -> None:
        peers = wifi_peers_from_config(
            {
                "file_transfer_wifi_peers": [
                    {"name": "OA本", "address": "192.168.67.201", "port": 47831},
                    {"name": "开发本", "address": "192.168.67.145", "port": 47831},
                ]
            }
        )

        self.assertEqual(
            peers[0],
            {"name": "OA本", "address": "192.168.67.201", "port": 47831},
        )
        self.assertEqual(
            wifi_peer_display(peers[1]),
            "开发本 (192.168.67.145:47831)",
        )
        self.assertEqual(
            parse_wifi_endpoint("OA本 (192.168.67.201:47831)", 1),
            ("192.168.67.201", 47831),
        )

    def test_wifi_network_diagnostics_rejects_invalid_ip(self) -> None:
        same_lan, message = wifi_network_diagnostics("not-an-ip")

        self.assertFalse(same_lan)
        self.assertIn("不是有效 IPv4", message)

    def test_manifest_can_carry_text_without_files(self) -> None:
        manifest = _manifest_from_plan([], "wifi", False, "hello\nworld")

        self.assertEqual(manifest["file_count"], 0)
        self.assertEqual(manifest["text_message"], "hello\nworld")
        self.assertEqual(manifest["text_length"], 11)


if __name__ == "__main__":
    unittest.main()
