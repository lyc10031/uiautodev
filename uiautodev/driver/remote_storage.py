import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)

DEFAULT_STORAGE_FILE = Path.home() / ".uiautodev" / "remote_devices.json"


def normalize_url(url: str) -> str:
    """Return a WDA URL with a scheme and without trailing slashes."""
    normalized = url.strip()
    if not normalized.startswith(("http://", "https://")):
        normalized = f"http://{normalized}"
    return normalized.rstrip("/")


def url_to_serial(url: str) -> str:
    """Convert a WDA URL into a stable device serial identifier."""
    normalized = normalize_url(url)
    host_path = re.sub(r"^https?://", "", normalized)
    serial_path = host_path.replace(".", "_").replace(":", "_").replace("/", "_")
    return f"wda-{serial_path}"


class RemoteDeviceInfo(BaseModel):
    serial: str
    wda_url: str
    alias: Optional[str] = None
    model: Optional[str] = None
    version: Optional[str] = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    last_seen: Optional[str] = None


class RemoteDeviceManager:
    def __init__(self, storage_file: Optional[Path] = None):
        self.storage_file = storage_file or DEFAULT_STORAGE_FILE

    def _ensure_dir(self) -> None:
        self.storage_file.parent.mkdir(parents=True, exist_ok=True)

    def _read_data(self) -> Dict[str, dict]:
        if not self.storage_file.exists():
            return {}

        try:
            with self.storage_file.open("r", encoding="utf-8") as file:
                data = json.load(file)
            devices = data.get("devices", {})
            if not isinstance(devices, dict):
                raise ValueError("devices must be an object")
            return devices
        except Exception as error:
            logger.warning("Failed to read %s: %s. Backing up.", self.storage_file, error)
            backup_file = self.storage_file.with_suffix(".json.bak")
            try:
                shutil.copyfile(self.storage_file, backup_file)
            except OSError as backup_error:
                logger.warning("Failed to back up %s: %s", self.storage_file, backup_error)
            return {}

    def _write_data(self, devices: Dict[str, dict]) -> None:
        self._ensure_dir()
        temporary_file = self.storage_file.with_suffix(".tmp")
        payload = {"version": 1, "devices": devices}
        with temporary_file.open("w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2, ensure_ascii=False)
            file.flush()
        temporary_file.replace(self.storage_file)

    def list_all(self) -> List[RemoteDeviceInfo]:
        devices: List[RemoteDeviceInfo] = []
        for item in self._read_data().values():
            try:
                devices.append(RemoteDeviceInfo.model_validate(item))
            except Exception as error:
                logger.warning("Invalid remote device data %s: %s", item, error)
        return devices

    def get(self, serial: str) -> Optional[RemoteDeviceInfo]:
        item = self._read_data().get(serial)
        if item is None:
            return None
        return RemoteDeviceInfo.model_validate(item)

    def save(self, device: RemoteDeviceInfo) -> None:
        devices = self._read_data()
        devices[device.serial] = device.model_dump()
        self._write_data(devices)

    def remove(self, serial: str) -> bool:
        devices = self._read_data()
        if serial not in devices:
            return False
        del devices[serial]
        self._write_data(devices)
        return True
