from __future__ import annotations

import json
import os
import ipaddress
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Callable, Literal

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


Transport = Literal["wifi", "bluetooth"]

MAGIC = b"SGMFT01\n"
JSON_LIMIT_BYTES = 64 * 1024 * 1024
DEFAULT_CHUNK_SIZE = 1024 * 1024
SOCKET_BUFFER_SIZE = 4 * 1024 * 1024
DEFAULT_WIFI_PORT = 47831
DEFAULT_BLUETOOTH_CHANNEL = 8
DEFAULT_WIFI_PEERS = [
    {"name": "OA本", "address": "192.168.67.201", "port": DEFAULT_WIFI_PORT},
    {"name": "开发本", "address": "192.168.67.145", "port": DEFAULT_WIFI_PORT},
]
DEFAULT_BLUETOOTH_PEERS = [
    {"name": "OA本", "address": "C4:75:AB:F6:D8:1B"},
    {"name": "开发本", "address": "18:1D:EA:4B:76:B5"},
]

ConfigSaveCallback = Callable[[dict[str, object]], None]


class TransferCancelled(Exception):
    pass


@dataclass(frozen=True)
class PlannedEntry:
    source: Path | None
    relative_path: str
    size: int
    is_dir: bool = False


class ReceivedTextDialog(QDialog):
    def __init__(self, parent: QWidget | None, transport: Transport, text: str):
        super().__init__(parent)
        self.setWindowTitle(f"{'WiFi' if transport == 'wifi' else '蓝牙'}收到的内容")
        self.resize(560, 360)
        layout = QVBoxLayout(self)
        hint = QLabel("收到的内容如下，可全选复制。")
        layout.addWidget(hint)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setReadOnly(True)
        self.text_edit.setPlainText(text)
        layout.addWidget(self.text_edit, 1)
        buttons = QHBoxLayout()
        select_all = QPushButton("全选")
        select_all.clicked.connect(self.text_edit.selectAll)
        copy_button = QPushButton("复制")
        copy_button.clicked.connect(self.text_edit.copy)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(select_all)
        buttons.addWidget(copy_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)


def normalize_wifi_address(address: str) -> str:
    value = str(address).strip()
    ip_address = ipaddress.ip_address(value)
    if ip_address.version != 4:
        raise ValueError("WiFi 地址应为 IPv4，例如 192.168.67.201")
    return str(ip_address)


def normalize_wifi_port(port: object) -> int:
    value = int(port)
    if value < 1 or value > 65535:
        raise ValueError("端口范围应为 1-65535")
    return value


def parse_wifi_endpoint(value: str, default_port: int) -> tuple[str, int]:
    text = value.strip()
    if "(" in text and text.endswith(")"):
        text = text[text.rfind("(") + 1 : -1].strip()
    if ":" in text:
        address_text, port_text = text.rsplit(":", 1)
        return normalize_wifi_address(address_text), normalize_wifi_port(port_text)
    return normalize_wifi_address(text), normalize_wifi_port(default_port)


def wifi_peer_key(address: str, port: object) -> str:
    return f"{normalize_wifi_address(address)}:{normalize_wifi_port(port)}"


def wifi_peer_display(peer: dict[str, object]) -> str:
    name = str(peer.get("name", "")).strip()
    address = normalize_wifi_address(str(peer.get("address", "")))
    port = normalize_wifi_port(peer.get("port", DEFAULT_WIFI_PORT))
    endpoint = f"{address}:{port}"
    return f"{name} ({endpoint})" if name else endpoint


def wifi_peers_from_config(config_data: dict[str, object]) -> list[dict[str, object]]:
    raw_peers = config_data.get("file_transfer_wifi_peers", [])
    if not isinstance(raw_peers, list):
        raw_peers = []
    peers: list[dict[str, object]] = []
    seen: set[str] = set()
    for raw_peer in [*raw_peers, *DEFAULT_WIFI_PEERS]:
        if not isinstance(raw_peer, dict):
            continue
        try:
            address = normalize_wifi_address(str(raw_peer.get("address", "")))
            port = normalize_wifi_port(raw_peer.get("port", DEFAULT_WIFI_PORT))
        except (TypeError, ValueError):
            continue
        key = wifi_peer_key(address, port)
        if key in seen:
            continue
        name = str(raw_peer.get("name", "")).strip() or f"{address}:{port}"
        peers.append({"name": name, "address": address, "port": port})
        seen.add(key)
    return peers


def normalize_bluetooth_address(address: str) -> str:
    value = address.strip().replace("-", ":").upper()
    parts = value.split(":")
    if len(parts) != 6 or any(len(part) != 2 for part in parts):
        raise ValueError("蓝牙地址格式应为 AA:BB:CC:DD:EE:FF")
    for part in parts:
        int(part, 16)
    return ":".join(parts)


def bluetooth_address_key(address: str) -> str:
    return normalize_bluetooth_address(address).replace(":", "")


def bluetooth_peer_display(peer: dict[str, object]) -> str:
    name = str(peer.get("name", "")).strip()
    address = normalize_bluetooth_address(str(peer.get("address", "")))
    return f"{name} ({address})" if name else address


def bluetooth_peers_from_config(config_data: dict[str, object]) -> list[dict[str, str]]:
    raw_peers = config_data.get("file_transfer_bluetooth_peers", [])
    if not isinstance(raw_peers, list):
        raw_peers = []
    peers: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw_peer in [*raw_peers, *DEFAULT_BLUETOOTH_PEERS]:
        if not isinstance(raw_peer, dict):
            continue
        try:
            address = normalize_bluetooth_address(str(raw_peer.get("address", "")))
        except ValueError:
            continue
        key = bluetooth_address_key(address)
        if key in seen:
            continue
        name = str(raw_peer.get("name", "")).strip() or address
        peers.append({"name": name, "address": address})
        seen.add(key)
    return peers


def bluetooth_supported() -> bool:
    return hasattr(socket, "AF_BLUETOOTH") and hasattr(socket, "BTPROTO_RFCOMM")


def local_ipv4_addresses() -> list[str]:
    addresses: set[str] = set()
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = item[4][0]
            if address:
                addresses.add(address)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            addresses.add(probe.getsockname()[0])
    except OSError:
        pass
    addresses.discard("0.0.0.0")
    if not addresses:
        addresses.add("127.0.0.1")
    return sorted(addresses)


def local_ipv4_networks() -> list[dict[str, str | int | bool]]:
    command = [
        "powershell",
        "-NoProfile",
        "-Command",
        (
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
            "$OutputEncoding=[System.Text.Encoding]::UTF8; "
            "$items=Get-NetIPAddress -AddressFamily IPv4 | "
            "Where-Object {$_.IPAddress -ne '127.0.0.1' -and $_.IPAddress -notlike '169.254*'} | "
            "Select-Object InterfaceAlias,IPAddress,PrefixLength; "
            "$items | ConvertTo-Json -Compress"
        ),
    ]
    networks: list[dict[str, str | int | bool]] = []
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        raw_output = result.stdout.strip()
        parsed = json.loads(raw_output) if raw_output else []
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if not isinstance(item, dict):
                continue
            address = str(item.get("IPAddress", "")).strip()
            prefix = int(item.get("PrefixLength", 24))
            alias = str(item.get("InterfaceAlias", "")).strip()
            network = ipaddress.ip_network(f"{address}/{prefix}", strict=False)
            networks.append(
                {
                    "alias": alias,
                    "address": address,
                    "prefix": prefix,
                    "network": str(network),
                    "is_wifi": alias.lower() in ("wlan", "wi-fi", "wifi")
                    or "wlan" in alias.lower()
                    or "wi-fi" in alias.lower()
                    or "wireless" in alias.lower(),
                }
            )
    except Exception:
        for address in local_ipv4_addresses():
            try:
                network = ipaddress.ip_network(f"{address}/24", strict=False)
            except ValueError:
                continue
            networks.append(
                {
                    "alias": "",
                    "address": address,
                    "prefix": 24,
                    "network": str(network),
                    "is_wifi": False,
                }
            )
    return networks


def wifi_network_diagnostics(peer_address: str) -> tuple[bool, str]:
    try:
        peer_ip = ipaddress.ip_address(peer_address)
    except ValueError:
        return False, f"对端地址不是有效 IPv4：{peer_address}"
    if peer_ip.version != 4:
        return False, f"对端地址不是 IPv4：{peer_address}"

    networks = local_ipv4_networks()
    if not networks:
        return False, "本机未发现可用 IPv4 地址"

    matched: list[str] = []
    local_lines: list[str] = []
    for item in networks:
        network = ipaddress.ip_network(str(item["network"]), strict=False)
        alias = str(item.get("alias", ""))
        address = str(item["address"])
        prefix = int(item["prefix"])
        label = f"{alias} {address}/{prefix}".strip()
        local_lines.append(label)
        if peer_ip in network:
            matched.append(label)

    if matched:
        return (
            True,
            "局域网网段匹配："
            f"{peer_address} 与本机 {', '.join(matched)} 在同一网段\n"
            f"本机 IPv4：{'; '.join(local_lines)}",
        )
    return (
        False,
        f"局域网网段不匹配：{peer_address} 不在本机任一 IPv4 网段内\n"
        f"本机 IPv4：{'; '.join(local_lines)}",
    )


def ping_status(peer_address: str) -> str:
    command = [
        "powershell",
        "-NoProfile",
        "-Command",
        f"Test-Connection -ComputerName '{peer_address}' -Count 1 -Quiet",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception:
        return "Ping：无法执行"
    return "Ping：可达" if result.stdout.strip().lower() == "true" else "Ping：不可达"


def wifi_failure_hint(exc: Exception, same_lan: bool) -> str:
    if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
        if same_lan:
            return (
                "可能原因：对端没有点击“开始接收”、Windows 防火墙拦截了入站端口，"
                "或手机热点启用了客户端隔离。"
            )
        return "可能原因：两台机器不在同一局域网，或对端 IP 填错。"
    if isinstance(exc, ConnectionRefusedError):
        return "可能原因：对端机器可达，但端口没有程序在监听。请先在对端点击“开始接收”。"
    if isinstance(exc, OSError):
        return "可能原因：网络路由、防火墙或热点客户端隔离阻止了 TCP 连接。"
    return "请确认对端 IP、端口、接收状态和 Windows 防火墙规则。"


def bluetooth_device_status(address: str) -> str:
    key = bluetooth_address_key(address)
    command = [
        "powershell",
        "-NoProfile",
        "-Command",
        (
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
            "$OutputEncoding=[System.Text.Encoding]::UTF8; "
            "$ErrorActionPreference='SilentlyContinue'; "
            f"$items=Get-PnpDevice -Class Bluetooth | Where-Object {{$_.InstanceId -match '{key}'}} | "
            "Select-Object -First 5 FriendlyName,Status; "
            "$items | ConvertTo-Json -Compress"
        ),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception:
        return "Windows 设备状态：无法读取"
    output = result.stdout.strip()
    if not output:
        return "Windows 设备状态：未找到该蓝牙地址，请先在系统蓝牙设置中配对"
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return "Windows 设备状态：已查询到设备，但结果无法解析"
    items = parsed if isinstance(parsed, list) else [parsed]
    summaries: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("FriendlyName", "")).strip() or "<unknown>"
        status = str(item.get("Status", "")).strip() or "<unknown>"
        summaries.append(f"{name}:{status}")
    if not summaries:
        return "Windows 设备状态：未找到该蓝牙地址，请先在系统蓝牙设置中配对"
    return "Windows 设备状态：" + "，".join(summaries)


def build_transfer_plan(source_paths: list[Path]) -> list[PlannedEntry]:
    sources = [Path(path).resolve() for path in source_paths]
    if not sources:
        raise ValueError("请先选择要传输的文件或文件夹")

    labels = _unique_source_labels(sources)
    entries: list[PlannedEntry] = []
    for source, label in zip(sources, labels, strict=True):
        if not source.exists():
            raise FileNotFoundError(f"路径不存在：{source}")
        if source.is_file():
            entries.append(
                PlannedEntry(source, _as_posix(label), source.stat().st_size)
            )
            continue
        if not source.is_dir():
            raise ValueError(f"不支持的路径类型：{source}")

        entries.append(PlannedEntry(None, _as_posix(label), 0, True))
        for child in source.rglob("*"):
            relative = _as_posix(PurePosixPath(label, child.relative_to(source).as_posix()))
            if child.is_dir():
                entries.append(PlannedEntry(None, relative, 0, True))
            elif child.is_file():
                entries.append(PlannedEntry(child, relative, child.stat().st_size))
    return entries


def safe_destination_path(base_dir: Path, relative_path: str) -> Path:
    parts = _safe_relative_parts(relative_path)
    base = base_dir.resolve()
    target = base.joinpath(*parts)
    parent = target.parent.resolve()
    if os.path.commonpath([str(base), str(parent)]) != str(base):
        raise ValueError(f"非法保存路径：{relative_path}")
    return target


def _unique_source_labels(sources: list[Path]) -> list[str]:
    used: dict[str, int] = {}
    labels: list[str] = []
    for source in sources:
        base = source.name or source.drive.rstrip(":") or "root"
        count = used.get(base, 0) + 1
        used[base] = count
        if count == 1:
            labels.append(base)
        else:
            labels.append(f"{base} ({count})")
    return labels


def _as_posix(path: str | PurePosixPath) -> str:
    return PurePosixPath(path).as_posix()


def _safe_relative_parts(relative_path: str) -> list[str]:
    rel = PurePosixPath(relative_path)
    if rel.is_absolute():
        raise ValueError(f"非法保存路径：{relative_path}")
    parts = list(rel.parts)
    if not parts:
        raise ValueError("收到空文件路径")
    for part in parts:
        if part in ("", ".", ".."):
            raise ValueError(f"非法保存路径：{relative_path}")
    return parts


def _unique_file_path(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(1, 10000):
        candidate = path.with_name(f"{path.stem} ({index}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"无法生成不冲突的文件名：{path}")


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{size} B"
        value /= 1024
    return f"{size} B"


def _configure_transfer_socket(sock: socket.socket) -> None:
    for option in (socket.SO_SNDBUF, socket.SO_RCVBUF):
        try:
            sock.setsockopt(socket.SOL_SOCKET, option, SOCKET_BUFFER_SIZE)
        except OSError:
            pass
    if sock.family == socket.AF_INET:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass


def _check_cancelled(stop_event: threading.Event) -> None:
    if stop_event.is_set():
        raise TransferCancelled()


def _send_all(sock: socket.socket, data: bytes, stop_event: threading.Event) -> None:
    view = memoryview(data)
    while view:
        _check_cancelled(stop_event)
        sent = sock.send(view)
        if sent == 0:
            raise ConnectionError("连接已断开")
        view = view[sent:]


def _recv_exact(sock: socket.socket, size: int, stop_event: threading.Event) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        _check_cancelled(stop_event)
        chunk = sock.recv(min(DEFAULT_CHUNK_SIZE, remaining))
        if not chunk:
            raise ConnectionError("连接已断开")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _send_manifest(
    sock: socket.socket,
    manifest: dict[str, object],
    stop_event: threading.Event,
) -> None:
    payload = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    header = MAGIC + struct.pack("!Q", len(payload))
    _send_all(sock, header, stop_event)
    _send_all(sock, payload, stop_event)


def _recv_manifest(
    sock: socket.socket,
    stop_event: threading.Event,
) -> dict[str, object]:
    magic = _recv_exact(sock, len(MAGIC), stop_event)
    if magic != MAGIC:
        raise ValueError("对端协议不匹配")
    payload_size = struct.unpack("!Q", _recv_exact(sock, 8, stop_event))[0]
    if payload_size > JSON_LIMIT_BYTES:
        raise ValueError("文件清单过大，拒绝接收")
    payload = _recv_exact(sock, payload_size, stop_event)
    manifest = json.loads(payload.decode("utf-8"))
    if manifest.get("protocol") != "SGMFT1":
        raise ValueError("对端协议版本不匹配")
    return manifest


def _manifest_from_plan(
    plan: list[PlannedEntry],
    transport: Transport,
    compressed: bool,
    text_message: str,
) -> dict[str, object]:
    entries = [
        {
            "path": entry.relative_path,
            "size": entry.size,
            "type": "dir" if entry.is_dir else "file",
        }
        for entry in plan
    ]
    return {
        "protocol": "SGMFT1",
        "transport": transport,
        "compressed": compressed,
        "text_message": text_message,
        "text_length": len(text_message),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "entry_count": len(entries),
        "file_count": sum(1 for entry in plan if not entry.is_dir),
        "total_bytes": sum(entry.size for entry in plan if not entry.is_dir),
        "entries": entries,
    }


def _make_zip_archive(
    source_paths: list[Path],
    stop_event: threading.Event,
    message_callback,
) -> tuple[Path, Path]:
    plan = build_transfer_plan(source_paths)
    temp_dir = Path(tempfile.mkdtemp(prefix="sgm_transfer_"))
    archive = temp_dir / f"sgm_transfer_{datetime.now():%Y%m%d_%H%M%S}.zip"
    try:
        with zipfile.ZipFile(
            archive,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            allowZip64=True,
        ) as zip_file:
            for index, entry in enumerate(plan, start=1):
                _check_cancelled(stop_event)
                if entry.is_dir:
                    zip_file.writestr(entry.relative_path.rstrip("/") + "/", "")
                    continue
                if entry.source is None:
                    continue
                message_callback(
                    f"正在写入压缩包 ({index}/{len(plan)})：{entry.relative_path}"
                )
                zip_file.write(entry.source, entry.relative_path)
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    return archive, temp_dir


def _send_plan(
    sock: socket.socket,
    plan: list[PlannedEntry],
    chunk_size: int,
    stop_event: threading.Event,
    message_callback,
    progress_callback,
) -> None:
    total_bytes = sum(entry.size for entry in plan if not entry.is_dir)
    sent_bytes = 0
    progress_callback(sent_bytes, total_bytes)
    for entry in plan:
        _check_cancelled(stop_event)
        if entry.is_dir:
            continue
        if entry.source is None:
            raise ValueError(f"文件来源为空：{entry.relative_path}")
        message_callback(f"正在发送：{entry.relative_path}")
        with entry.source.open("rb") as file:
            while True:
                _check_cancelled(stop_event)
                chunk = file.read(chunk_size)
                if not chunk:
                    break
                _send_all(sock, chunk, stop_event)
                sent_bytes += len(chunk)
                progress_callback(sent_bytes, total_bytes)


def _receive_payload(
    sock: socket.socket,
    manifest: dict[str, object],
    destination_dir: Path,
    chunk_size: int,
    stop_event: threading.Event,
    message_callback,
    progress_callback,
) -> tuple[int, int]:
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        raise ValueError("文件清单格式错误")

    total_bytes = int(manifest.get("total_bytes", 0))
    received_bytes = 0
    file_count = 0
    progress_callback(received_bytes, total_bytes)
    destination_dir.mkdir(parents=True, exist_ok=True)

    for raw_entry in entries:
        if not isinstance(raw_entry, dict):
            raise ValueError("文件清单格式错误")
        relative_path = str(raw_entry.get("path", ""))
        entry_type = str(raw_entry.get("type", "file"))
        size = int(raw_entry.get("size", 0))
        target = safe_destination_path(destination_dir, relative_path)
        if entry_type == "dir":
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target = _unique_file_path(target)
        part_path = _unique_file_path(target.with_name(target.name + ".part"))
        message_callback(f"正在接收：{relative_path}")
        remaining = size
        try:
            with part_path.open("wb") as file:
                while remaining > 0:
                    _check_cancelled(stop_event)
                    chunk = sock.recv(min(chunk_size, remaining))
                    if not chunk:
                        raise ConnectionError("连接已断开")
                    file.write(chunk)
                    remaining -= len(chunk)
                    received_bytes += len(chunk)
                    progress_callback(received_bytes, total_bytes)
            part_path.replace(target)
            file_count += 1
        except Exception:
            part_path.unlink(missing_ok=True)
            raise
    return file_count, received_bytes


class TransferSendWorker(QThread):
    message = pyqtSignal(str)
    progress = pyqtSignal(int)
    completed = pyqtSignal(bool, str)

    def __init__(
        self,
        transport: Transport,
        peer_address: str,
        port_or_channel: int,
        source_paths: list[Path],
        text_message: str,
        compress_to_zip: bool,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ):
        super().__init__()
        self.transport = transport
        self.peer_address = peer_address
        self.port_or_channel = port_or_channel
        self.source_paths = source_paths
        self.text_message = text_message
        self.compress_to_zip = compress_to_zip
        self.chunk_size = chunk_size
        self.stop_event = threading.Event()
        self.sock: socket.socket | None = None

    def run(self) -> None:
        temp_dir: Path | None = None
        try:
            plan: list[PlannedEntry] = []
            if self.source_paths and self.compress_to_zip:
                self.message.emit("正在生成 ZIP 压缩包")
                archive, temp_dir = _make_zip_archive(
                    self.source_paths,
                    self.stop_event,
                    self.message.emit,
                )
                plan = [
                    PlannedEntry(
                        archive,
                        archive.name,
                        archive.stat().st_size,
                    )
                ]
            elif self.source_paths:
                plan = build_transfer_plan(self.source_paths)

            manifest = _manifest_from_plan(
                plan,
                self.transport,
                self.compress_to_zip,
                self.text_message,
            )
            summary_parts: list[str] = []
            if int(manifest["file_count"]) > 0:
                summary_parts.append(
                    f"{manifest['file_count']} 个文件，总大小 {_format_size(int(manifest['total_bytes']))}"
                )
            if self.text_message:
                summary_parts.append(f"{len(self.text_message)} 个字符的文本内容")
            self.message.emit("准备发送 " + "，".join(summary_parts))

            with self._connect() as sock:
                self.sock = sock
                _send_manifest(sock, manifest, self.stop_event)
                if self.text_message:
                    self.message.emit("正在发送文本内容")
                _send_plan(
                    sock,
                    plan,
                    self.chunk_size,
                    self.stop_event,
                    self.message.emit,
                    self._emit_progress,
                )
            self.completed.emit(True, "发送完成")
        except TransferCancelled:
            self.completed.emit(False, "已取消发送")
        except Exception as exc:
            if self.transport == "wifi":
                same_lan, network_message = wifi_network_diagnostics(
                    self.peer_address
                )
                hint = wifi_failure_hint(exc, same_lan)
                self.completed.emit(
                    False,
                    f"发送失败：{exc}\n{network_message}\n"
                    f"{ping_status(self.peer_address)}\n{hint}",
                )
            else:
                self.completed.emit(False, f"发送失败：{exc}")
        finally:
            self.sock = None
            if temp_dir is not None:
                shutil.rmtree(temp_dir, ignore_errors=True)

    def stop(self) -> None:
        self.stop_event.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass

    def _connect(self) -> socket.socket:
        if self.transport == "wifi":
            self.message.emit(f"正在连接 {self.peer_address}:{self.port_or_channel}")
            sock = socket.create_connection(
                (self.peer_address, self.port_or_channel),
                timeout=15,
            )
            _configure_transfer_socket(sock)
            sock.settimeout(None)
            return sock

        if not bluetooth_supported():
            raise RuntimeError("当前 Python/Windows 环境不支持蓝牙 RFCOMM socket")
        peer = normalize_bluetooth_address(self.peer_address)
        self.message.emit(f"正在连接蓝牙 {peer} / 通道 {self.port_or_channel}")
        sock = socket.socket(
            socket.AF_BLUETOOTH,
            socket.SOCK_STREAM,
            socket.BTPROTO_RFCOMM,
        )
        try:
            sock.settimeout(30)
            sock.connect((peer, self.port_or_channel))
            _configure_transfer_socket(sock)
            sock.settimeout(None)
            return sock
        except Exception:
            sock.close()
            raise

    def _emit_progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.progress.emit(100)
        else:
            self.progress.emit(min(100, int(done * 100 / total)))


class TransferReceiveWorker(QThread):
    listening = pyqtSignal(str)
    message = pyqtSignal(str)
    progress = pyqtSignal(int)
    text_received = pyqtSignal(str)
    completed = pyqtSignal(bool, str)

    def __init__(
        self,
        transport: Transport,
        port_or_channel: int,
        destination_dir: Path,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ):
        super().__init__()
        self.transport = transport
        self.port_or_channel = port_or_channel
        self.destination_dir = destination_dir
        self.chunk_size = chunk_size
        self.stop_event = threading.Event()
        self.server_sock: socket.socket | None = None
        self.client_sock: socket.socket | None = None

    def run(self) -> None:
        try:
            file_count = 0
            received_bytes = 0
            with self._listen() as server:
                self.server_sock = server
                while not self.stop_event.is_set():
                    self.client_sock, address = self._accept(server)
                    with self.client_sock:
                        self.message.emit(f"已连接：{address}")
                        manifest = _recv_manifest(self.client_sock, self.stop_event)
                        if manifest.get("probe") is True:
                            self.message.emit(f"收到连接检测：{address}")
                            self.client_sock = None
                            continue
                        text_message = str(manifest.get("text_message", ""))
                        if text_message:
                            self.message.emit(
                                f"收到文本内容：{len(text_message)} 个字符"
                            )
                            self.text_received.emit(text_message)
                        file_count, received_bytes = _receive_payload(
                            self.client_sock,
                            manifest,
                            self.destination_dir,
                            self.chunk_size,
                            self.stop_event,
                            self.message.emit,
                            self._emit_progress,
                        )
                    break
                else:
                    raise TransferCancelled()
            self.completed.emit(
                True,
                self._completion_message(
                    file_count,
                    received_bytes,
                    str(manifest.get("text_message", "")),
                ),
            )
        except TransferCancelled:
            self.completed.emit(False, "已停止接收")
        except Exception as exc:
            self.completed.emit(False, f"接收失败：{exc}")
        finally:
            self.server_sock = None
            self.client_sock = None

    def _completion_message(
        self,
        file_count: int,
        received_bytes: int,
        text_message: str,
    ) -> str:
        summary_parts: list[str] = []
        if file_count > 0:
            summary_parts.append(
                f"{file_count} 个文件，{_format_size(received_bytes)}，保存到 {self.destination_dir}"
            )
        if text_message:
            summary_parts.append(f"{len(text_message)} 个字符的文本内容")
        return "接收完成：" + "；".join(summary_parts)

    def stop(self) -> None:
        self.stop_event.set()
        for sock in (self.client_sock, self.server_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def _listen(self) -> socket.socket:
        if self.transport == "wifi":
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", self.port_or_channel))
            sock.listen(1)
            _configure_transfer_socket(sock)
            endpoints = "\n".join(
                f"{address}:{self.port_or_channel}"
                for address in local_ipv4_addresses()
            )
            self.listening.emit(f"接收端地址：\n{endpoints}")
            return sock

        if not bluetooth_supported():
            raise RuntimeError("当前 Python/Windows 环境不支持蓝牙 RFCOMM socket")
        sock = socket.socket(
            socket.AF_BLUETOOTH,
            socket.SOCK_STREAM,
            socket.BTPROTO_RFCOMM,
        )
        sock.bind((socket.BDADDR_ANY, self.port_or_channel))
        sock.listen(1)
        _configure_transfer_socket(sock)
        local_address, channel = sock.getsockname()
        self.listening.emit(f"本机蓝牙地址：{local_address}\n通道：{channel}")
        return sock

    def _accept(self, server: socket.socket) -> tuple[socket.socket, object]:
        server.settimeout(1.0)
        self.message.emit("等待对端连接")
        while not self.stop_event.is_set():
            try:
                client, address = server.accept()
                _configure_transfer_socket(client)
                client.settimeout(None)
                return client, address
            except socket.timeout:
                continue
            except OSError:
                if self.stop_event.is_set():
                    break
                raise
        raise TransferCancelled()

    def _emit_progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.progress.emit(100)
        else:
            self.progress.emit(min(100, int(done * 100 / total)))


class BluetoothConnectionCheckWorker(QThread):
    completed = pyqtSignal(bool, str)

    def __init__(self, peer_address: str, channel: int):
        super().__init__()
        self.peer_address = peer_address
        self.channel = channel
        self.stop_event = threading.Event()
        self.sock: socket.socket | None = None

    def run(self) -> None:
        try:
            if not bluetooth_supported():
                raise RuntimeError("当前 Python/Windows 环境不支持蓝牙 RFCOMM socket")
            peer = normalize_bluetooth_address(self.peer_address)
            device_status = bluetooth_device_status(peer)
            with socket.socket(
                socket.AF_BLUETOOTH,
                socket.SOCK_STREAM,
                socket.BTPROTO_RFCOMM,
            ) as sock:
                self.sock = sock
                sock.settimeout(10)
                sock.connect((peer, self.channel))
                _configure_transfer_socket(sock)
                _send_manifest(
                    sock,
                    {
                        "protocol": "SGMFT1",
                        "probe": True,
                        "created_at": datetime.now().isoformat(timespec="seconds"),
                    },
                    self.stop_event,
                )
            self.completed.emit(
                True,
                f"蓝牙通道可用：{peer} / 通道 {self.channel}\n{device_status}",
            )
        except Exception as exc:
            status = ""
            try:
                status = "\n" + bluetooth_device_status(self.peer_address)
            except Exception:
                pass
            self.completed.emit(
                False,
                "蓝牙连接检测失败："
                f"{exc}\n请确认对端已打开本工具并点击“开始接收”，"
                f"蓝牙地址和通道一致，且 Windows 已完成配对。{status}",
            )
        finally:
            self.sock = None

    def stop(self) -> None:
        self.stop_event.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass


class WifiConnectionCheckWorker(QThread):
    completed = pyqtSignal(bool, str)

    def __init__(self, peer_address: str, port: int):
        super().__init__()
        self.peer_address = peer_address
        self.port = port
        self.stop_event = threading.Event()
        self.sock: socket.socket | None = None

    def run(self) -> None:
        same_lan, network_message = wifi_network_diagnostics(self.peer_address)
        ping_message = ping_status(self.peer_address)
        try:
            with socket.create_connection(
                (self.peer_address, self.port),
                timeout=6,
            ) as sock:
                self.sock = sock
                _configure_transfer_socket(sock)
                _send_manifest(
                    sock,
                    {
                        "protocol": "SGMFT1",
                        "transport": "wifi",
                        "probe": True,
                        "created_at": datetime.now().isoformat(timespec="seconds"),
                    },
                    self.stop_event,
                )
            self.completed.emit(
                True,
                f"WiFi 传输通道可用：{self.peer_address}:{self.port}\n"
                f"{network_message}\n{ping_message}",
            )
        except Exception as exc:
            reason = wifi_failure_hint(exc, same_lan)
            self.completed.emit(
                False,
                f"WiFi 连接检测失败：{exc}\n"
                f"{network_message}\n{ping_message}\n{reason}",
            )
        finally:
            self.sock = None

    def stop(self) -> None:
        self.stop_event.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass

class FileTransferDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        transport: Transport,
        config_data: dict[str, object],
        save_config: ConfigSaveCallback | None = None,
    ):
        super().__init__(parent)
        self.transport = transport
        self.config_data = config_data
        self.save_config = save_config
        self.send_worker: TransferSendWorker | None = None
        self.receive_worker: TransferReceiveWorker | None = None
        self.wifi_check_worker: WifiConnectionCheckWorker | None = None
        self.bluetooth_check_worker: BluetoothConnectionCheckWorker | None = None
        self.setWindowTitle(f"{self._transport_label()}文件传输")
        self.resize(720, 560)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        hint = QLabel(self._hint_text())
        hint.setWordWrap(True)
        layout.addWidget(hint)
        if self.transport == "bluetooth":
            speed_hint = QLabel(self._bluetooth_speed_hint_text())
            speed_hint.setWordWrap(True)
            layout.addWidget(speed_hint)

        tabs = QTabWidget()
        tabs.addTab(self._build_send_tab(), "发送")
        tabs.addTab(self._build_receive_tab(), "接收")
        layout.addWidget(tabs, 1)

    def _build_send_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        target_group = QGroupBox("接收端")
        target_layout = QFormLayout(target_group)
        if self.transport == "bluetooth":
            self.peer_address = QComboBox()
            self.peer_address.setEditable(True)
            self.peer_address.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            self._populate_bluetooth_peers()
            self.peer_address.currentIndexChanged.connect(
                self.on_bluetooth_peer_selected
            )
        else:
            self.peer_address = QComboBox()
            self.peer_address.setEditable(True)
            self.peer_address.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            self._populate_wifi_peers()
            self.peer_address.currentIndexChanged.connect(self.on_wifi_peer_selected)
        self.peer_port = QSpinBox()
        self.peer_port.setRange(1, 65535)
        self.peer_port.setValue(self._default_port_or_channel())
        target_layout.addRow(
            "IP 地址" if self.transport == "wifi" else "蓝牙地址",
            self.peer_address,
        )
        if self.transport == "bluetooth":
            self.peer_name = QLineEdit()
            self.peer_name.setPlaceholderText("例如：OA本")
            self.on_bluetooth_peer_selected(self.peer_address.currentIndex())
            self.save_peer_button = QPushButton("保存地址")
            self.save_peer_button.clicked.connect(self.save_current_bluetooth_peer)
            self.check_bluetooth_button = QPushButton("检测连接")
            self.check_bluetooth_button.clicked.connect(self.start_bluetooth_check)
            peer_buttons = QHBoxLayout()
            peer_buttons.addWidget(self.peer_name, 1)
            peer_buttons.addWidget(self.save_peer_button)
            peer_buttons.addWidget(self.check_bluetooth_button)
            target_layout.addRow("助记名", peer_buttons)
        elif self.transport == "wifi":
            self.peer_name = QLineEdit()
            self.peer_name.setPlaceholderText("例如：OA本")
            self.on_wifi_peer_selected(self.peer_address.currentIndex())
            self.save_peer_button = QPushButton("保存地址")
            self.save_peer_button.clicked.connect(self.save_current_wifi_peer)
            self.check_wifi_button = QPushButton("检测局域网/端口")
            self.check_wifi_button.clicked.connect(self.start_wifi_check)
            peer_buttons = QHBoxLayout()
            peer_buttons.addWidget(self.peer_name, 1)
            peer_buttons.addWidget(self.save_peer_button)
            peer_buttons.addWidget(self.check_wifi_button)
            target_layout.addRow("助记名", peer_buttons)
        target_layout.addRow(
            "端口" if self.transport == "wifi" else "通道",
            self.peer_port,
        )
        layout.addWidget(target_group)

        source_group = QGroupBox("发送内容")
        source_layout = QVBoxLayout(source_group)
        self.source_list = QListWidget()
        self.source_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        source_layout.addWidget(self.source_list, 1)
        buttons = QHBoxLayout()
        self.add_files_button = QPushButton("添加文件")
        self.add_files_button.clicked.connect(self.add_files)
        self.add_folder_button = QPushButton("添加文件夹")
        self.add_folder_button.clicked.connect(self.add_folder)
        self.remove_source_button = QPushButton("移除")
        self.remove_source_button.clicked.connect(self.remove_selected_sources)
        self.clear_sources_button = QPushButton("清空")
        self.clear_sources_button.clicked.connect(self.source_list.clear)
        for button in (
            self.add_files_button,
            self.add_folder_button,
            self.remove_source_button,
            self.clear_sources_button,
        ):
            buttons.addWidget(button)
        source_layout.addLayout(buttons)
        self.compress_checkbox = QCheckBox("先打包为 ZIP 压缩包再传输")
        source_layout.addWidget(self.compress_checkbox)
        layout.addWidget(source_group, 1)

        text_group = QGroupBox("发送文本内容")
        text_layout = QVBoxLayout(text_group)
        self.send_text_input = QPlainTextEdit()
        self.send_text_input.setPlaceholderText("可直接输入或粘贴要发送的文本内容")
        self.send_text_input.setMaximumHeight(120)
        text_layout.addWidget(self.send_text_input)
        text_buttons = QHBoxLayout()
        self.clear_send_text_button = QPushButton("清空文本")
        self.clear_send_text_button.clicked.connect(self.send_text_input.clear)
        text_buttons.addStretch(1)
        text_buttons.addWidget(self.clear_send_text_button)
        text_layout.addLayout(text_buttons)
        layout.addWidget(text_group)

        send_controls = QGridLayout()
        self.send_progress = QProgressBar()
        self.send_progress.setRange(0, 100)
        self.start_send_button = QPushButton("开始发送")
        self.start_send_button.clicked.connect(self.start_send)
        self.cancel_send_button = QPushButton("取消发送")
        self.cancel_send_button.clicked.connect(self.cancel_send)
        self.cancel_send_button.setEnabled(False)
        send_controls.addWidget(self.send_progress, 0, 0, 1, 2)
        send_controls.addWidget(self.start_send_button, 1, 0)
        send_controls.addWidget(self.cancel_send_button, 1, 1)
        layout.addLayout(send_controls)

        self.send_log = QPlainTextEdit()
        self.send_log.setReadOnly(True)
        self.send_log.setMaximumHeight(120)
        layout.addWidget(self.send_log)
        return tab

    def _build_receive_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        receive_group = QGroupBox("接收设置")
        receive_layout = QFormLayout(receive_group)
        self.save_dir = QLineEdit(str(Path.home() / "Downloads"))
        browse_save_dir = QPushButton("选择目录")
        browse_save_dir.clicked.connect(self.browse_save_dir)
        save_row = QHBoxLayout()
        save_row.addWidget(self.save_dir, 1)
        save_row.addWidget(browse_save_dir)
        self.listen_port = QSpinBox()
        self.listen_port.setRange(1, 65535)
        self.listen_port.setValue(self._default_port_or_channel())
        receive_layout.addRow("保存目录", save_row)
        receive_layout.addRow(
            "监听端口" if self.transport == "wifi" else "监听通道",
            self.listen_port,
        )
        layout.addWidget(receive_group)

        self.listen_info = QLabel("尚未启动接收")
        self.listen_info.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.listen_info.setWordWrap(True)
        layout.addWidget(self.listen_info)

        receive_controls = QGridLayout()
        self.receive_progress = QProgressBar()
        self.receive_progress.setRange(0, 100)
        self.start_receive_button = QPushButton("开始接收")
        self.start_receive_button.clicked.connect(self.start_receive)
        self.stop_receive_button = QPushButton("停止接收")
        self.stop_receive_button.clicked.connect(self.stop_receive)
        self.stop_receive_button.setEnabled(False)
        receive_controls.addWidget(self.receive_progress, 0, 0, 1, 2)
        receive_controls.addWidget(self.start_receive_button, 1, 0)
        receive_controls.addWidget(self.stop_receive_button, 1, 1)
        layout.addLayout(receive_controls)

        text_group = QGroupBox("收到的文本内容")
        text_layout = QVBoxLayout(text_group)
        self.last_received_text = QPlainTextEdit()
        self.last_received_text.setReadOnly(True)
        self.last_received_text.setPlaceholderText("收到文本后会显示在这里，并弹出可复制窗口")
        self.last_received_text.setMaximumHeight(120)
        text_layout.addWidget(self.last_received_text)
        layout.addWidget(text_group)

        self.receive_log = QPlainTextEdit()
        self.receive_log.setReadOnly(True)
        layout.addWidget(self.receive_log, 1)
        return tab

    def add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择要发送的文件",
            str(Path.home()),
            "All files (*.*)",
        )
        for file_path in files:
            self._add_source(Path(file_path))

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "选择要发送的文件夹",
            str(Path.home()),
        )
        if folder:
            self._add_source(Path(folder))

    def remove_selected_sources(self) -> None:
        for item in self.source_list.selectedItems():
            self.source_list.takeItem(self.source_list.row(item))

    def browse_save_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "选择接收保存目录",
            self.save_dir.text().strip() or str(Path.home()),
        )
        if folder:
            self.save_dir.setText(folder)

    def on_bluetooth_peer_selected(self, index: int) -> None:
        if not hasattr(self, "peer_name") or index < 0:
            return
        peers = bluetooth_peers_from_config(self.config_data)
        if index >= len(peers):
            return
        self.peer_name.setText(peers[index]["name"])

    def on_wifi_peer_selected(self, index: int) -> None:
        if not hasattr(self, "peer_name") or index < 0:
            return
        peers = wifi_peers_from_config(self.config_data)
        if index >= len(peers):
            return
        peer = peers[index]
        self.peer_name.setText(str(peer["name"]))
        self.peer_port.setValue(int(peer["port"]))

    def start_wifi_check(self) -> None:
        if self.wifi_check_worker is not None:
            return
        try:
            peer_address, peer_port = self._peer_endpoint()
        except Exception as exc:
            QMessageBox.warning(self, "无法检测", str(exc))
            return
        if not peer_address:
            QMessageBox.warning(self, "无法检测", "请填写接收端 IP 地址")
            return
        self._append_send_log(
            f"正在检测 WiFi 连接：{peer_address}:{peer_port}"
        )
        self.check_wifi_button.setEnabled(False)
        self.wifi_check_worker = WifiConnectionCheckWorker(
            peer_address,
            peer_port,
        )
        self.wifi_check_worker.completed.connect(self.on_wifi_check_completed)
        self.wifi_check_worker.finished.connect(self.on_wifi_check_finished)
        self.wifi_check_worker.start()

    def on_wifi_check_completed(self, success: bool, message: str) -> None:
        self._append_send_log(message)
        if success:
            QMessageBox.information(self, "检测通过", message)
        else:
            QMessageBox.warning(self, "检测失败", message)

    def on_wifi_check_finished(self) -> None:
        self.wifi_check_worker = None
        self.check_wifi_button.setEnabled(True)

    def save_current_wifi_peer(self) -> None:
        try:
            address, port = self._peer_endpoint()
        except Exception as exc:
            QMessageBox.warning(self, "无法保存", str(exc))
            return
        name = self.peer_name.text().strip() if hasattr(self, "peer_name") else ""
        if not name:
            QMessageBox.warning(self, "无法保存", "请填写 WiFi 地址助记名")
            return

        peers = wifi_peers_from_config(self.config_data)
        endpoint_key = wifi_peer_key(address, port)
        updated = [
            peer
            for peer in peers
            if wifi_peer_key(str(peer["address"]), peer["port"]) != endpoint_key
        ]
        updated.append({"name": name, "address": address, "port": port})
        data = dict(self.config_data)
        data["file_transfer_wifi_peers"] = updated
        self.config_data = data
        if self.save_config is not None:
            self.save_config(data)
        self._populate_wifi_peers(address, port)
        QMessageBox.information(self, "已保存", f"{name}：{address}:{port}")

    def save_current_bluetooth_peer(self) -> None:
        try:
            address = normalize_bluetooth_address(self._peer_address_text())
        except ValueError as exc:
            QMessageBox.warning(self, "无法保存", str(exc))
            return
        name = self.peer_name.text().strip() if hasattr(self, "peer_name") else ""
        if not name:
            QMessageBox.warning(self, "无法保存", "请填写蓝牙地址助记名")
            return

        peers = bluetooth_peers_from_config(self.config_data)
        address_key = bluetooth_address_key(address)
        updated = [
            peer for peer in peers if bluetooth_address_key(peer["address"]) != address_key
        ]
        updated.append({"name": name, "address": address})
        data = dict(self.config_data)
        data["file_transfer_bluetooth_peers"] = updated
        self.config_data = data
        if self.save_config is not None:
            self.save_config(data)
        self._populate_bluetooth_peers(address)
        QMessageBox.information(self, "已保存", f"{name}：{address}")

    def start_bluetooth_check(self) -> None:
        if self.bluetooth_check_worker is not None:
            return
        try:
            peer_address = normalize_bluetooth_address(self._peer_address_text())
        except ValueError as exc:
            QMessageBox.warning(self, "无法检测", str(exc))
            return
        self._append_send_log(
            f"正在检测蓝牙连接：{peer_address} / 通道 {self.peer_port.value()}"
        )
        self.check_bluetooth_button.setEnabled(False)
        self.bluetooth_check_worker = BluetoothConnectionCheckWorker(
            peer_address,
            self.peer_port.value(),
        )
        self.bluetooth_check_worker.completed.connect(
            self.on_bluetooth_check_completed
        )
        self.bluetooth_check_worker.finished.connect(
            self.on_bluetooth_check_finished
        )
        self.bluetooth_check_worker.start()

    def on_bluetooth_check_completed(self, success: bool, message: str) -> None:
        self._append_send_log(message)
        if success:
            QMessageBox.information(self, "检测通过", message)
        else:
            QMessageBox.warning(self, "检测失败", message)

    def on_bluetooth_check_finished(self) -> None:
        self.bluetooth_check_worker = None
        self.check_bluetooth_button.setEnabled(True)

    def start_send(self) -> None:
        if self.send_worker is not None:
            return
        try:
            peer_address, peer_port = self._peer_endpoint()
            if not peer_address:
                raise ValueError("请填写接收端地址")
            if self.transport == "bluetooth":
                peer_address = normalize_bluetooth_address(peer_address)
            source_paths = self._source_paths()
            text_message = self.send_text_input.toPlainText()
            if not source_paths and not text_message.strip():
                raise ValueError("请先添加文件/文件夹，或输入要发送的文本内容")
        except Exception as exc:
            QMessageBox.warning(self, "无法发送", str(exc))
            return

        self.send_progress.setValue(0)
        self.send_log.clear()
        self._set_send_enabled(False)
        self.send_worker = TransferSendWorker(
            self.transport,
            peer_address,
            peer_port,
            source_paths,
            text_message,
            self.compress_checkbox.isChecked(),
        )
        self.send_worker.message.connect(self._append_send_log)
        self.send_worker.progress.connect(self.send_progress.setValue)
        self.send_worker.completed.connect(self.on_send_completed)
        self.send_worker.finished.connect(self.on_send_finished)
        self.send_worker.start()

    def cancel_send(self) -> None:
        if self.send_worker is not None:
            self.send_worker.stop()

    def start_receive(self) -> None:
        if self.receive_worker is not None:
            return
        destination = Path(self.save_dir.text().strip())
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "无法接收", f"保存目录不可用：{exc}")
            return

        self.receive_progress.setValue(0)
        self.receive_log.clear()
        self.last_received_text.clear()
        self.listen_info.setText("正在启动接收")
        self._set_receive_enabled(False)
        self.receive_worker = TransferReceiveWorker(
            self.transport,
            self.listen_port.value(),
            destination,
        )
        self.receive_worker.listening.connect(self.listen_info.setText)
        self.receive_worker.message.connect(self._append_receive_log)
        self.receive_worker.text_received.connect(self.on_text_received)
        self.receive_worker.progress.connect(self.receive_progress.setValue)
        self.receive_worker.completed.connect(self.on_receive_completed)
        self.receive_worker.finished.connect(self.on_receive_finished)
        self.receive_worker.start()

    def stop_receive(self) -> None:
        if self.receive_worker is not None:
            self.receive_worker.stop()

    def on_send_completed(self, success: bool, message: str) -> None:
        self._append_send_log(message)
        if success:
            QMessageBox.information(self, "发送完成", message)
        elif message.startswith("已取消"):
            QMessageBox.information(self, "发送已取消", message)
        else:
            QMessageBox.critical(self, "发送未完成", message)

    def on_send_finished(self) -> None:
        self.send_worker = None
        self._set_send_enabled(True)

    def on_receive_completed(self, success: bool, message: str) -> None:
        self._append_receive_log(message)
        if success:
            QMessageBox.information(self, "接收完成", message)
        elif message.startswith("已停止"):
            QMessageBox.information(self, "接收已停止", message)
        else:
            QMessageBox.critical(self, "接收未完成", message)

    def on_receive_finished(self) -> None:
        self.receive_worker = None
        self._set_receive_enabled(True)

    def on_text_received(self, text: str) -> None:
        self.last_received_text.setPlainText(text)
        dialog = ReceivedTextDialog(self, self.transport, text)
        dialog.exec()

    def closeEvent(self, event) -> None:
        if self.send_worker is not None:
            self.send_worker.stop()
            self.send_worker.wait(3000)
        if self.receive_worker is not None:
            self.receive_worker.stop()
            self.receive_worker.wait(3000)
        if self.wifi_check_worker is not None:
            self.wifi_check_worker.stop()
            self.wifi_check_worker.wait(3000)
        if self.bluetooth_check_worker is not None:
            self.bluetooth_check_worker.stop()
            self.bluetooth_check_worker.wait(3000)
        super().closeEvent(event)

    def _add_source(self, path: Path) -> None:
        resolved = str(path.resolve())
        for index in range(self.source_list.count()):
            item = self.source_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == resolved:
                return
        item = QListWidgetItem(resolved)
        item.setToolTip(resolved)
        item.setData(Qt.ItemDataRole.UserRole, resolved)
        self.source_list.addItem(item)

    def _source_paths(self) -> list[Path]:
        return [
            Path(self.source_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.source_list.count())
        ]

    def _peer_address_text(self) -> str:
        if isinstance(self.peer_address, QComboBox):
            current_text = self.peer_address.currentText().strip()
            current_index = self.peer_address.currentIndex()
            if current_index >= 0 and current_text == self.peer_address.itemText(
                current_index
            ):
                current_data = self.peer_address.currentData(
                    Qt.ItemDataRole.UserRole
                )
                if self.transport == "wifi" and isinstance(current_data, dict):
                    return str(current_data.get("address", "")).strip()
                if current_data:
                    return str(current_data).strip()
            if "(" in current_text and current_text.endswith(")"):
                return current_text[current_text.rfind("(") + 1 : -1].strip()
            return current_text
        return self.peer_address.text().strip()

    def _peer_endpoint(self) -> tuple[str, int]:
        if self.transport == "wifi":
            address, port = parse_wifi_endpoint(
                self._peer_address_text(),
                self.peer_port.value(),
            )
            self.peer_port.setValue(port)
            return address, port
        return self._peer_address_text(), self.peer_port.value()

    def _populate_wifi_peers(
        self,
        selected_address: str | None = None,
        selected_port: int | None = None,
    ) -> None:
        if not hasattr(self, "peer_address") or not isinstance(
            self.peer_address,
            QComboBox,
        ):
            return
        self.peer_address.blockSignals(True)
        self.peer_address.clear()
        selected_index = 0
        selected_key = (
            wifi_peer_key(selected_address, selected_port)
            if selected_address and selected_port
            else ""
        )
        for index, peer in enumerate(wifi_peers_from_config(self.config_data)):
            display = wifi_peer_display(peer)
            self.peer_address.addItem(display, peer)
            if selected_key and wifi_peer_key(
                str(peer["address"]),
                peer["port"],
            ) == selected_key:
                selected_index = index
        if self.peer_address.count():
            self.peer_address.setCurrentIndex(selected_index)
        self.peer_address.blockSignals(False)

    def _populate_bluetooth_peers(self, selected_address: str | None = None) -> None:
        if not hasattr(self, "peer_address") or not isinstance(
            self.peer_address,
            QComboBox,
        ):
            return
        self.peer_address.blockSignals(True)
        self.peer_address.clear()
        selected_index = 0
        selected_key = (
            bluetooth_address_key(selected_address) if selected_address else ""
        )
        for index, peer in enumerate(bluetooth_peers_from_config(self.config_data)):
            display = bluetooth_peer_display(peer)
            address = peer["address"]
            self.peer_address.addItem(display, address)
            if selected_key and bluetooth_address_key(address) == selected_key:
                selected_index = index
        if self.peer_address.count():
            self.peer_address.setCurrentIndex(selected_index)
        self.peer_address.blockSignals(False)

    def _set_send_enabled(self, enabled: bool) -> None:
        for widget in (
            self.peer_address,
            self.peer_port,
            self.source_list,
            self.add_files_button,
            self.add_folder_button,
            self.remove_source_button,
            self.clear_sources_button,
            self.compress_checkbox,
            self.send_text_input,
            self.clear_send_text_button,
            self.start_send_button,
        ):
            widget.setEnabled(enabled)
        if self.transport == "bluetooth":
            self.peer_name.setEnabled(enabled)
            self.save_peer_button.setEnabled(enabled)
            self.check_bluetooth_button.setEnabled(
                enabled and self.bluetooth_check_worker is None
            )
        if self.transport == "wifi":
            self.peer_name.setEnabled(enabled)
            self.save_peer_button.setEnabled(enabled)
            self.check_wifi_button.setEnabled(
                enabled and self.wifi_check_worker is None
            )
        self.cancel_send_button.setEnabled(not enabled)

    def _set_receive_enabled(self, enabled: bool) -> None:
        self.save_dir.setEnabled(enabled)
        self.listen_port.setEnabled(enabled)
        self.start_receive_button.setEnabled(enabled)
        self.stop_receive_button.setEnabled(not enabled)

    def _append_send_log(self, text: str) -> None:
        self.send_log.appendPlainText(text)

    def _append_receive_log(self, text: str) -> None:
        self.receive_log.appendPlainText(text)

    def _default_port_or_channel(self) -> int:
        key = (
            "file_transfer_wifi_port"
            if self.transport == "wifi"
            else "file_transfer_bluetooth_channel"
        )
        fallback = (
            DEFAULT_WIFI_PORT
            if self.transport == "wifi"
            else DEFAULT_BLUETOOTH_CHANNEL
        )
        try:
            return int(self.config_data.get(key, fallback))
        except (TypeError, ValueError):
            return fallback

    def _transport_label(self) -> str:
        return "WiFi" if self.transport == "wifi" else "蓝牙"

    def _hint_text(self) -> str:
        if self.transport == "wifi":
            return (
                "两台 Windows 连接同一个 WiFi 后，接收端先开始接收，"
                "发送端填写接收端显示的 IP 和端口。"
            )
        return (
            "两台 Windows 先完成蓝牙配对；接收端开始接收后，"
            "发送端填写接收端显示的蓝牙地址和通道。"
        )

    def _bluetooth_speed_hint_text(self) -> str:
        return (
            "蓝牙速度建议：500 MB 以上文件优先使用 WiFi 传输；蓝牙适合小文件或无网络场景。"
            "ZIP 压缩只建议用于文本、日志、源码等可压缩内容，APK、视频、图片、已有压缩包通常不会明显变快。"
            "传输时让两台电脑靠近，减少蓝牙耳机等占用，接收目录尽量选择本机 SSD。"
        )
