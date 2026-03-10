"""Tesla API service for vehicle location monitoring."""

import asyncio
import logging
import math
import time
from typing import Callable, Optional

import httpx

from app.config import Config

logger = logging.getLogger("tesla_garage_butler.tesla")

# Tesla Auth endpoints
TESLA_AUTH_URL = "https://auth.tesla.com"
TESLA_API_URL = "https://fleet-api.prd.na.vn.cloud.tesla.com"

# Tesla OAuth client (public client for personal use)
TESLA_CLIENT_ID = "ownerapi"


class TeslaService:
    """Service to interact with Tesla Fleet API for vehicle location."""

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

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=30.0)
        return self._http_client

    async def refresh_access_token(self) -> bool:
        """Refresh the access token using the stored refresh token."""
        refresh_token = self.config.get("tesla", "refresh_token")
        if not refresh_token:
            logger.error("No Tesla refresh token configured")
            return False

        try:
            client = await self._get_client()
            response = await client.post(
                f"{TESLA_AUTH_URL}/oauth2/v3/token",
                json={
                    "grant_type": "refresh_token",
                    "client_id": TESLA_CLIENT_ID,
                    "refresh_token": refresh_token,
                    "scope": "openid vehicle_device_data offline_access",
                },
            )

            if response.status_code == 200:
                data = response.json()
                self._access_token = data["access_token"]
                self._token_expiry = time.time() + data.get("expires_in", 3600)
                # Store new refresh token if provided
                if "refresh_token" in data:
                    self.config.set("tesla", "refresh_token", data["refresh_token"])
                logger.info("Tesla access token refreshed successfully")
                return True
            else:
                logger.error(f"Failed to refresh Tesla token: {response.status_code} {response.text}")
                return False
        except Exception as e:
            logger.error(f"Error refreshing Tesla token: {e}")
            return False

    async def _ensure_token(self) -> bool:
        """Ensure we have a valid access token."""
        if self._access_token and time.time() < self._token_expiry - 60:
            return True
        return await self.refresh_access_token()

    async def get_vehicles(self) -> list:
        """Get list of vehicles on the account."""
        if not await self._ensure_token():
            return []

        try:
            client = await self._get_client()
            response = await client.get(
                f"{TESLA_API_URL}/api/1/vehicles",
                headers={"Authorization": f"Bearer {self._access_token}"},
            )

            if response.status_code == 200:
                data = response.json()
                return data.get("response", [])
            else:
                logger.error(f"Failed to get vehicles: {response.status_code}")
                return []
        except Exception as e:
            logger.error(f"Error getting vehicles: {e}")
            return []

    async def get_vehicle_location(self) -> Optional[dict]:
        """Get the current vehicle location."""
        vehicle_id = self.config.get("tesla", "vehicle_id")
        if not vehicle_id:
            logger.warning("No vehicle ID configured")
            return None

        if not await self._ensure_token():
            return None

        try:
            client = await self._get_client()
            response = await client.get(
                f"{TESLA_API_URL}/api/1/vehicles/{vehicle_id}/vehicle_data",
                params={"endpoints": "location_data;drive_state"},
                headers={"Authorization": f"Bearer {self._access_token}"},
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
                    "state": data.get("state", "unknown"),
                }
                return self._vehicle_data
            elif response.status_code == 408:
                logger.info("Vehicle is asleep")
                return {"state": "asleep"}
            else:
                logger.error(f"Failed to get vehicle data: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"Error getting vehicle location: {e}")
            return None

    def calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate distance between two GPS coordinates in meters using Haversine formula."""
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
        """Check if the vehicle is within the geofence radius of the garage."""
        garage_lat = self.config.get("garage", "latitude")
        garage_lon = self.config.get("garage", "longitude")
        radius = self.config.get("garage", "geofence_radius_meters")

        if not garage_lat or not garage_lon:
            return False

        distance = self.calculate_distance(vehicle_lat, vehicle_lon, garage_lat, garage_lon)
        logger.debug(f"Vehicle distance from garage: {distance:.1f}m (radius: {radius}m)")
        return distance <= radius

    def set_callbacks(
        self,
        on_enter: Optional[Callable] = None,
        on_exit: Optional[Callable] = None,
    ):
        """Set callback functions for geofence events."""
        self._on_geofence_enter = on_enter
        self._on_geofence_exit = on_exit

    async def monitor_loop(self):
        """Main monitoring loop that checks vehicle location periodically."""
        self._monitoring = True
        logger.info("Starting Tesla location monitoring loop")

        while self._monitoring:
            try:
                poll_interval = self.config.get("tesla", "poll_interval_seconds") or 30
                cooldown = (self.config.get("app", "cooldown_minutes") or 5) * 60

                location = await self.get_vehicle_location()

                if location and location.get("state") != "asleep":
                    lat = location.get("latitude")
                    lon = location.get("longitude")

                    if lat is not None and lon is not None:
                        in_geofence = self.is_in_geofence(lat, lon)

                        if in_geofence and not self._inside_geofence:
                            # Just entered geofence
                            now = time.time()
                            if now - self._last_trigger_time > cooldown:
                                self._inside_geofence = True
                                self._last_trigger_time = now
                                logger.info("Vehicle entered geofence!")
                                if self._on_geofence_enter:
                                    await self._on_geofence_enter()
                            else:
                                logger.info(
                                    f"Vehicle in geofence but cooldown active "
                                    f"({int(cooldown - (now - self._last_trigger_time))}s remaining)"
                                )

                        elif not in_geofence and self._inside_geofence:
                            # Just exited geofence
                            self._inside_geofence = False
                            logger.info("Vehicle exited geofence")
                            if self._on_geofence_exit:
                                await self._on_geofence_exit()

                await asyncio.sleep(poll_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
                await asyncio.sleep(60)

        logger.info("Tesla monitoring loop stopped")

    def stop_monitoring(self):
        """Stop the monitoring loop."""
        self._monitoring = False

    @property
    def is_monitoring(self) -> bool:
        return self._monitoring

    @property
    def last_vehicle_data(self) -> dict:
        return self._vehicle_data

    @property
    def inside_geofence(self) -> bool:
        return self._inside_geofence
