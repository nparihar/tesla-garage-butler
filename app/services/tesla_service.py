"""Tesla API service for vehicle location monitoring.

Uses the Tesla Owner API (same approach as TeslaPy and TeslaMate).
- Token refresh: auth.tesla.com/oauth2/v3/token (client_id=ownerapi)
- API calls: owner-api.teslamotors.com/api/1/vehicles
"""

import asyncio
import logging
import math
import time
from typing import Callable, Optional

import httpx

from app.config import Config

logger = logging.getLogger("tesla_garage_butler.tesla")

# Tesla Owner API endpoints (proven working - same as TeslaPy/TeslaMate)
TESLA_AUTH_URL = "https://auth.tesla.com"
TESLA_AUTH_CN_URL = "https://auth.tesla.cn"
TESLA_OWNER_API_URL = "https://owner-api.teslamotors.com"

# Client ID for the Owner API
OWNER_API_CLIENT_ID = "ownerapi"

# User-Agent to mimic the Tesla app (required for some endpoints)
TESLA_APP_USER_AGENT = "TeslaApp/4.10.0"


class TeslaService:
    """Service to interact with Tesla Owner API for vehicle location."""

    def __init__(self):
        self.config = Config()
        self._access_token: Optional[str] = None
        self._token_expiry: float = 0
        self._vehicle_data: dict = {}
        self._monitoring = False
        self._on_geofence_enter: Optional[Callable] = None
        self._on_geofence_exit: Optional[Callable] = None
        self._inside_geofence = False
        self._last_trigger_time: float = 0
        self._http_client: Optional[httpx.AsyncClient] = None
        self._last_error: Optional[str] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=30.0,
                headers={
                    "User-Agent": f"tesla-garage-butler/1.0",
                    "X-Tesla-User-Agent": TESLA_APP_USER_AGENT,
                },
            )
        return self._http_client

    def _get_auth_url(self) -> str:
        """Get the auth URL based on region (China uses a different URL)."""
        region = self.config.get("tesla", "region") or "na"
        if region == "cn":
            return TESLA_AUTH_CN_URL
        return TESLA_AUTH_URL

    async def refresh_access_token(self, refresh_token: str = None, region: str = None) -> bool:
        """Refresh the access token using the Tesla Owner API auth flow.

        This matches the approach used by TeslaPy and TeslaMate:
        - POST to auth.tesla.com/oauth2/v3/token
        - client_id = 'ownerapi'
        - grant_type = 'refresh_token'
        """
        if not refresh_token:
            refresh_token = self.config.get("tesla", "refresh_token")
        if not refresh_token:
            self._last_error = "No Tesla refresh token configured"
            logger.error(self._last_error)
            return False

        # Determine auth URL based on region
        if region == "cn":
            auth_url = TESLA_AUTH_CN_URL
        else:
            auth_url = self._get_auth_url()

        client = await self._get_client()

        try:
            logger.info(f"Refreshing Tesla token via {auth_url}")

            response = await client.post(
                f"{auth_url}/oauth2/v3/token",
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "grant_type": "refresh_token",
                    "client_id": OWNER_API_CLIENT_ID,
                    "refresh_token": refresh_token,
                    "scope": "openid email offline_access",
                },
            )

            if response.status_code == 200:
                data = response.json()
                self._access_token = data.get("access_token")
                self._token_expiry = time.time() + data.get("expires_in", 3600)

                # Store new refresh token if provided (important: tokens rotate!)
                new_refresh = data.get("refresh_token")
                if new_refresh and new_refresh != refresh_token:
                    self.config.set("tesla", "refresh_token", new_refresh)
                    logger.info("New refresh token saved (token rotation)")

                self._last_error = None
                logger.info("Tesla access token refreshed successfully")
                return True
            else:
                error_detail = response.text[:500]
                self._last_error = (
                    f"Token refresh failed (HTTP {response.status_code}): {error_detail}"
                )
                logger.error(self._last_error)
                return False

        except Exception as e:
            self._last_error = f"Token refresh error: {str(e)}"
            logger.error(self._last_error)
            return False

    async def _ensure_token(self) -> bool:
        """Ensure we have a valid access token."""
        if self._access_token and time.time() < self._token_expiry - 60:
            return True
        return await self.refresh_access_token()

    async def get_vehicles(self, refresh_token: str = None, region: str = None) -> dict:
        """Get list of vehicles on the account.

        Uses the Owner API endpoint: owner-api.teslamotors.com/api/1/vehicles
        This is the same endpoint used by TeslaPy and TeslaMate.

        Returns a dict with 'vehicles' list and optional 'error' message.
        """
        # If a refresh token is provided directly, use it (setup flow)
        if refresh_token:
            success = await self.refresh_access_token(
                refresh_token=refresh_token, region=region
            )
            if not success:
                return {
                    "vehicles": [],
                    "error": self._last_error or "Failed to authenticate with Tesla",
                }
        else:
            if not await self._ensure_token():
                return {
                    "vehicles": [],
                    "error": self._last_error or "Failed to authenticate with Tesla",
                }

        try:
            client = await self._get_client()

            # Use the Owner API endpoint (NOT Fleet API)
            response = await client.get(
                f"{TESLA_OWNER_API_URL}/api/1/vehicles",
                headers={
                    "Authorization": f"Bearer {self._access_token}",
                    "Content-Type": "application/json",
                },
            )

            if response.status_code == 200:
                data = response.json()
                vehicles = data.get("response", [])
                self._last_error = None
                logger.info(f"Found {len(vehicles)} vehicle(s)")
                return {"vehicles": vehicles, "error": None}
            elif response.status_code == 401:
                self._last_error = (
                    f"Unauthorized (HTTP 401). Your token may be expired or invalid. "
                    f"Try generating a new refresh token. Response: {response.text[:300]}"
                )
                logger.error(self._last_error)
                return {"vehicles": [], "error": self._last_error}
            elif response.status_code == 403:
                self._last_error = (
                    f"Forbidden (HTTP 403). Your account may not have API access. "
                    f"Make sure you've logged into the Tesla mobile app at least once. "
                    f"Response: {response.text[:300]}"
                )
                logger.error(self._last_error)
                return {"vehicles": [], "error": self._last_error}
            else:
                self._last_error = (
                    f"Failed to get vehicles: HTTP {response.status_code} - "
                    f"{response.text[:300]}"
                )
                logger.error(self._last_error)
                return {"vehicles": [], "error": self._last_error}

        except Exception as e:
            self._last_error = f"Error getting vehicles: {str(e)}"
            logger.error(self._last_error)
            return {"vehicles": [], "error": self._last_error}

    async def get_vehicle_location(self) -> Optional[dict]:
        """Get the current vehicle location via the Owner API."""
        vehicle_id = self.config.get("tesla", "vehicle_id")
        if not vehicle_id:
            logger.warning("No vehicle ID configured")
            return None

        if not await self._ensure_token():
            return None

        try:
            client = await self._get_client()

            # Use Owner API for vehicle data
            response = await client.get(
                f"{TESLA_OWNER_API_URL}/api/1/vehicles/{vehicle_id}/vehicle_data",
                params={"endpoints": "location_data;drive_state"},
                headers={
                    "Authorization": f"Bearer {self._access_token}",
                    "Content-Type": "application/json",
                },
            )

            if response.status_code == 200:
                data = response.json().get("response", {})
                drive_state = data.get("drive_state", {})
                self._vehicle_data = {
                    "latitude": drive_state.get("latitude"),
                    "longitude": drive_state.get("longitude"),
                    "heading": drive_state.get("heading"),
                    "speed": drive_state.get("speed"),
                    "shift_state": drive_state.get("shift_state"),
                    "timestamp": drive_state.get("timestamp"),
                    "vehicle_name": data.get("vehicle_config", {}).get("car_type", "Tesla"),
                    "display_name": data.get("display_name", "Tesla"),
                    "state": data.get("state", "unknown"),
                }
                return self._vehicle_data
            elif response.status_code == 408:
                logger.info("Vehicle is asleep")
                return {"state": "asleep"}
            else:
                logger.error(
                    f"Failed to get vehicle data: {response.status_code} "
                    f"{response.text[:200]}"
                )
                return None
        except Exception as e:
            logger.error(f"Error getting vehicle location: {e}")
            return None

    def calculate_distance(
        self, lat1: float, lon1: float, lat2: float, lon2: float
    ) -> float:
        """Calculate distance between two GPS coordinates in meters (Haversine)."""
        R = 6371000  # Earth's radius in meters

        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)

        a = (
            math.sin(delta_phi / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
        )
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

        return R * c

    def is_in_geofence(self, vehicle_lat: float, vehicle_lon: float) -> bool:
        """Check if the vehicle is within the configured geofence."""
        garage_lat = self.config.get("garage", "latitude")
        garage_lon = self.config.get("garage", "longitude")
        radius = self.config.get("garage", "geofence_radius_meters") or 50

        if not garage_lat or not garage_lon:
            return False

        distance = self.calculate_distance(
            vehicle_lat, vehicle_lon, garage_lat, garage_lon
        )
        logger.debug(f"Distance to garage: {distance:.1f}m (radius: {radius}m)")
        return distance <= radius

    async def start_monitoring(
        self,
        on_geofence_enter: Callable = None,
        on_geofence_exit: Callable = None,
    ):
        """Start monitoring vehicle location in the background."""
        self._monitoring = True
        self._on_geofence_enter = on_geofence_enter
        self._on_geofence_exit = on_geofence_exit

        poll_interval = self.config.get("tesla", "poll_interval_seconds") or 30

        logger.info(f"Starting location monitoring (poll interval: {poll_interval}s)")

        while self._monitoring:
            try:
                location = await self.get_vehicle_location()

                if location and location.get("state") != "asleep":
                    lat = location.get("latitude")
                    lon = location.get("longitude")

                    if lat and lon:
                        in_geofence = self.is_in_geofence(lat, lon)

                        if in_geofence and not self._inside_geofence:
                            # Just entered geofence
                            self._inside_geofence = True
                            cooldown = (
                                self.config.get("app", "cooldown_minutes") or 5
                            ) * 60
                            now = time.time()

                            if now - self._last_trigger_time > cooldown:
                                self._last_trigger_time = now
                                if self._on_geofence_enter:
                                    await self._on_geofence_enter(location)
                                logger.info("Vehicle entered geofence!")

                        elif not in_geofence and self._inside_geofence:
                            # Just exited geofence
                            self._inside_geofence = False
                            if self._on_geofence_exit:
                                await self._on_geofence_exit(location)
                            logger.info("Vehicle exited geofence")

            except Exception as e:
                logger.error(f"Monitoring error: {e}")

            await asyncio.sleep(poll_interval)

    def stop_monitoring(self):
        """Stop the location monitoring loop."""
        self._monitoring = False
        logger.info("Location monitoring stopped")

    def set_callbacks(self, on_enter: Callable = None, on_exit: Callable = None):
        """Set geofence enter/exit callbacks."""
        self._on_geofence_enter = on_enter
        self._on_geofence_exit = on_exit

    async def monitor_loop(self):
        """Main monitoring loop - wraps start_monitoring with stored callbacks."""
        await self.start_monitoring(
            on_geofence_enter=self._on_geofence_enter,
            on_geofence_exit=self._on_geofence_exit,
        )

    @property
    def inside_geofence(self) -> bool:
        """Check if vehicle is currently inside the geofence."""
        return self._inside_geofence

    @property
    def last_vehicle_data(self) -> dict:
        """Get the last known vehicle data."""
        return self._vehicle_data

    @property
    def is_monitoring(self) -> bool:
        """Check if monitoring is active."""
        return self._monitoring

    @property
    def last_error(self) -> Optional[str]:
        """Get the last error message."""
        return self._last_error
