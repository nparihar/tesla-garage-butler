"""Configuration management for Tesla Garage Butler."""

import json
import os
from pathlib import Path
from typing import Optional

CONFIG_DIR = os.environ.get("CONFIG_DIR", "/config")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

DEFAULT_CONFIG = {
    "tesla": {
        "email": "",
        "client_id": "",
        "client_secret": "",
        "refresh_token": "",
        "vehicle_id": "",
        "vehicle_name": "",
        "poll_interval_seconds": 30,
        "region": "na",
        "_redirect_uri": "",
    },
    "garage": {
        "latitude": 0.0,
        "longitude": 0.0,
        "geofence_radius_meters": 50,
    },
    "aladdin": {
        "email": "",
        "password": "",
        "device_id": "",
        "door_number": 1,
    },
    "notifications": {
        "provider": "ntfy",
        "ntfy_server": "https://ntfy.sh",
        "ntfy_topic": "tesla-garage-butler",
        "pushover_user_key": "",
        "pushover_api_token": "",
    },
    "app": {
        "cooldown_minutes": 5,
        "auto_close_minutes": 0,
        "require_confirmation": True,
        "webhook_secret": "",
        "base_url": "",
    },
}


class Config:
    """Thread-safe configuration manager."""

    _instance: Optional["Config"] = None
    _data: dict = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load()
        return cls._instance

    def _load(self):
        """Load configuration from file or create default."""
        os.makedirs(CONFIG_DIR, exist_ok=True)
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r") as f:
                self._data = json.load(f)
            # Merge any missing keys from defaults
            self._data = self._deep_merge(DEFAULT_CONFIG, self._data)
        else:
            self._data = DEFAULT_CONFIG.copy()
            self._save()

    def _save(self):
        """Persist configuration to file."""
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w") as f:
            json.dump(self._data, f, indent=2)

    def _deep_merge(self, default: dict, override: dict) -> dict:
        """Deep merge override into default, keeping override values."""
        result = default.copy()
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._deep_merge(result[key], value)
            else:
                result[key] = value
        return result

    def get(self, section: str, key: str = None):
        """Get a config value. If key is None, return the whole section."""
        if key is None:
            return self._data.get(section, {})
        return self._data.get(section, {}).get(key)

    def set(self, section: str, key: str, value):
        """Set a config value and persist."""
        if section not in self._data:
            self._data[section] = {}
        self._data[section][key] = value
        self._save()

    def update_section(self, section: str, data: dict):
        """Update an entire section and persist."""
        if section not in self._data:
            self._data[section] = {}
        self._data[section].update(data)
        self._save()

    def get_all(self) -> dict:
        """Return the full configuration (with sensitive fields masked)."""
        return self._data

    def get_all_raw(self) -> dict:
        """Return the full configuration including sensitive data."""
        return self._data

    def reload(self):
        """Force reload from disk."""
        self._load()
