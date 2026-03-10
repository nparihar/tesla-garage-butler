"""Aladdin Connect garage door control service.

Supports multiple methods:
1. Direct Aladdin Connect API (new OAuth-based)
2. Legacy Exosite API (may still work for some users)
3. Webhook fallback (for use with Home Assistant, SmartThings, etc.)
"""

import asyncio
import base64
import logging
import time
from typing import Optional

import httpx

from app.config import Config

logger = logging.getLogger("tesla_garage_butler.aladdin")

# Legacy Exosite API endpoints
EXOSITE_AUTH_URL = "https://genie.exosite.com/api/portals/v1/users/_this/token"
EXOSITE_USER_URL = "https://genie.exosite.com/api/portals/v1/users/_this"
EXOSITE_PORTALS_URL = "https://genie.exosite.com/api/portals/v1/users/{user_id}/portals"
EXOSITE_PORTAL_URL = "https://genie.exosite.com/api/portals/v1/portals/{portal_id}"
EXOSITE_RPC_URL = "https://genie.m2.exosite.com/onep:v1/rpc/process"

# Common headers for Aladdin Connect API
ALADDIN_HEADERS = {
    "AppVersion": "2.10.1",
    "BundleName": "com.geniecompany.AladdinConnect",
    "User-Agent": "Aladdin Connect Android v2.10.1",
    "BuildVersion": "131",
}

# Door status codes
DOOR_STATUS = {
    0: "unknown",
    1: "open",
    2: "opening",
    3: "timeout_opening",
    4: "closed",
    5: "closing",
    6: "timeout_closing",
    7: "not_configured",
}


class AladdinService:
    """Service to control Aladdin Connect garage doors."""

    def __init__(self):
        self.config = Config()
        self._auth_token: Optional[str] = None
        self._user_id: Optional[str] = None
        self._portal_id: Optional[str] = None
        self._portal_key: Optional[str] = None
        self._device_id: Optional[str] = None
        self._door_status: str = "unknown"
        self._last_status_check: float = 0
        self._http_client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=30.0)
        return self._http_client

    async def login(self) -> bool:
        """Authenticate with Aladdin Connect API."""
        email = self.config.get("aladdin", "email")
        password = self.config.get("aladdin", "password")

        if not email or not password:
            logger.error("Aladdin Connect credentials not configured")
            return False

        try:
            # Generate login token (base64 of email:password)
            login_token = base64.b64encode(f"{email}:{password}".encode()).decode()

            client = await self._get_client()
            headers = {**ALADDIN_HEADERS, "Authorization": f"Basic {login_token}"}

            response = await client.get(EXOSITE_AUTH_URL, headers=headers)

            if response.status_code == 200:
                self._auth_token = response.text.strip('"')
                logger.info("Aladdin Connect login successful")
                return await self._setup_device()
            else:
                logger.error(f"Aladdin Connect login failed: {response.status_code}")
                return False
        except Exception as e:
            logger.error(f"Aladdin Connect login error: {e}")
            return False

    async def _setup_device(self) -> bool:
        """Set up device info after login (get user, portal, device IDs)."""
        try:
            client = await self._get_client()
            auth_headers = {**ALADDIN_HEADERS, "Authorization": f"Token: {self._auth_token}"}

            # Get user info
            response = await client.get(EXOSITE_USER_URL, headers=auth_headers)
            if response.status_code != 200:
                logger.error("Failed to get user info")
                return False
            user_data = response.json()
            self._user_id = str(user_data.get("id"))

            # Get portals
            response = await client.get(
                EXOSITE_PORTALS_URL.format(user_id=self._user_id),
                headers=auth_headers,
            )
            if response.status_code != 200:
                logger.error("Failed to get portals")
                return False
            portals = response.json()
            if not portals:
                logger.error("No portals found")
                return False
            self._portal_id = str(portals[0].get("PortalID"))

            # Get portal details
            response = await client.get(
                EXOSITE_PORTAL_URL.format(portal_id=self._portal_id),
                headers=auth_headers,
            )
            if response.status_code != 200:
                logger.error("Failed to get portal details")
                return False
            portal_data = response.json()
            self._portal_key = portal_data.get("info", {}).get("key")
            devices = portal_data.get("devices", [])

            # Use configured device_id or first device
            configured_device = self.config.get("aladdin", "device_id")
            if configured_device and configured_device in devices:
                self._device_id = configured_device
            elif devices:
                self._device_id = devices[0]
                self.config.set("aladdin", "device_id", self._device_id)

            logger.info(f"Aladdin device setup complete: device={self._device_id}")
            return True

        except Exception as e:
            logger.error(f"Aladdin device setup error: {e}")
            return False

    async def get_door_status(self) -> str:
        """Get the current door status."""
        if not self._auth_token or not self._portal_key or not self._device_id:
            if not await self.login():
                return "error"

        door_number = self.config.get("aladdin", "door_number") or 1

        try:
            client = await self._get_client()
            headers = {
                **ALADDIN_HEADERS,
                "Authorization": f"Token: {self._auth_token}",
                "Content-Type": "application/json",
            }

            body = {
                "auth": {
                    "cik": self._portal_key,
                    "client_id": self._device_id,
                },
                "calls": [
                    {
                        "arguments": [{"alias": f"dps{door_number}.door_status"}, {}],
                        "id": 1,
                        "procedure": "read",
                    },
                    {
                        "arguments": [{"alias": f"dps{door_number}.name"}, {}],
                        "id": 2,
                        "procedure": "read",
                    },
                ],
            }

            response = await client.post(EXOSITE_RPC_URL, headers=headers, json=body)

            if response.status_code == 200:
                data = response.json()
                if data and len(data) > 0:
                    status_result = data[0].get("result", [[0, 0]])
                    if status_result and len(status_result) > 0:
                        status_code = status_result[0][1] if isinstance(status_result[0], list) else status_result[0]
                        self._door_status = DOOR_STATUS.get(int(status_code), "unknown")
                        self._last_status_check = time.time()
                        return self._door_status

            return "unknown"
        except Exception as e:
            logger.error(f"Error getting door status: {e}")
            return "error"

    async def open_door(self) -> bool:
        """Open the garage door."""
        return await self._set_door_state("1")

    async def close_door(self) -> bool:
        """Close the garage door."""
        return await self._set_door_state("0")

    async def toggle_door(self) -> bool:
        """Toggle the garage door (open if closed, close if open)."""
        status = await self.get_door_status()
        if status == "closed":
            return await self.open_door()
        elif status == "open":
            return await self.close_door()
        else:
            logger.warning(f"Cannot toggle door in state: {status}")
            return False

    async def _set_door_state(self, desired_state: str) -> bool:
        """Set the door to desired state (1=open, 0=close)."""
        if not self._auth_token or not self._portal_key or not self._device_id:
            if not await self.login():
                return False

        door_number = self.config.get("aladdin", "door_number") or 1
        action = "open" if desired_state == "1" else "close"

        try:
            client = await self._get_client()
            headers = {
                **ALADDIN_HEADERS,
                "Authorization": f"Token: {self._auth_token}",
                "Content-Type": "application/json",
            }

            body = {
                "auth": {
                    "cik": self._portal_key,
                    "client_id": self._device_id,
                },
                "calls": [
                    {
                        "arguments": [
                            {"alias": f"dps{door_number}.desired_status"},
                            desired_state,
                        ],
                        "id": 1,
                        "procedure": "write",
                    }
                ],
            }

            response = await client.post(EXOSITE_RPC_URL, headers=headers, json=body)

            if response.status_code == 200:
                data = response.json()
                if data and data[0].get("status") == "ok":
                    logger.info(f"Garage door {action} command sent successfully")
                    return True

            logger.error(f"Failed to {action} door: {response.status_code}")
            return False
        except Exception as e:
            logger.error(f"Error setting door state: {e}")
            return False

    async def open_door_via_webhook(self) -> bool:
        """Open the garage door via a configured webhook (fallback method)."""
        webhook_url = self.config.get("app", "webhook_open_url")
        if not webhook_url:
            logger.error("No webhook URL configured for garage open")
            return False

        try:
            client = await self._get_client()
            response = await client.post(webhook_url, timeout=10.0)
            if response.status_code in (200, 201, 204):
                logger.info("Garage door opened via webhook")
                return True
            else:
                logger.error(f"Webhook failed: {response.status_code}")
                return False
        except Exception as e:
            logger.error(f"Webhook error: {e}")
            return False

    @property
    def door_status(self) -> str:
        return self._door_status

    @property
    def is_authenticated(self) -> bool:
        return self._auth_token is not None
