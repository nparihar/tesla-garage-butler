"""Tesla Fleet API service for vehicle location monitoring.

Uses the official Tesla Fleet API with OAuth 2.0 authorization_code flow.
- Authorization: auth.tesla.com/oauth2/v3/authorize
- Token exchange: fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token
- API calls: fleet-api.prd.{region}.vn.cloud.tesla.com

The user must register a free developer app at developer.tesla.com to get
a client_id and client_secret. Tesla provides $10/month free credit.
"""

import asyncio
import hashlib
import logging
import math
import os
import secrets
import time
from typing import Callable, Optional
from urllib.parse import urlencode

import httpx

from app.config import Config

logger = logging.getLogger("tesla_garage_butler.tesla")

# Tesla Fleet API endpoints
TESLA_AUTH_URL = "https://auth.tesla.com"
TESLA_AUTH_CN_URL = "https://auth.tesla.cn"
TESLA_FLEET_AUTH_URL = "https://fleet-auth.prd.vn.cloud.tesla.com"

# Fleet API base URLs by region
FLEET_API_URLS = {
    "na": "https://fleet-api.prd.na.vn.cloud.tesla.com",
    "eu": "https://fleet-api.prd.eu.vn.cloud.tesla.com",
    "cn": "https://fleet-api.prd.cn.vn.cloud.tesla.cn",
}

# Scopes needed for our app (location monitoring only, no commands)
TESLA_SCOPES = "openid offline_access vehicle_device_data vehicle_location"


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
        self._last_error: Optional[str] = None
        # OAuth state for CSRF protection
        self._oauth_state: Optional[str] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=30.0,
                headers={"User-Agent": "tesla-garage-butler/2.0"},
            )
        return self._http_client

    def _get_auth_url(self) -> str:
        """Get the auth URL based on region."""
        region = self.config.get("tesla", "region") or "na"
        if region == "cn":
            return TESLA_AUTH_CN_URL
        return TESLA_AUTH_URL

    def _get_fleet_api_url(self, region: str = None) -> str:
        """Get the Fleet API base URL for the configured region."""
        if not region:
            region = self.config.get("tesla", "region") or "na"
        return FLEET_API_URLS.get(region, FLEET_API_URLS["na"])

    def generate_oauth_url(self, redirect_uri: str) -> dict:
        """Generate the Tesla OAuth authorization URL.

        Returns dict with 'url' and 'state' for CSRF validation.
        """
        client_id = self.config.get("tesla", "client_id")
        if not client_id:
            return {"error": "Tesla client_id not configured. Register at developer.tesla.com first."}

        # Generate CSRF state token
        self._oauth_state = secrets.token_urlsafe(32)

        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": TESLA_SCOPES,
            "state": self._oauth_state,
            "prompt": "login",
        }

        auth_url = self._get_auth_url()
        url = f"{auth_url}/oauth2/v3/authorize?{urlencode(params)}"

        return {"url": url, "state": self._oauth_state}

    def validate_oauth_state(self, state: str) -> bool:
        """Validate the OAuth state parameter to prevent CSRF."""
        if not self._oauth_state:
            return False
        return secrets.compare_digest(self._oauth_state, state)

    async def exchange_code_for_tokens(self, code: str, redirect_uri: str) -> dict:
        """Exchange authorization code for access and refresh tokens.

        Uses fleet-auth.prd.vn.cloud.tesla.com for token exchange as required
        by Tesla's Fleet API.
        """
        client_id = self.config.get("tesla", "client_id")
        client_secret = self.config.get("tesla", "client_secret")
        region = self.config.get("tesla", "region") or "na"

        if not client_id or not client_secret:
            return {"error": "Tesla client_id and client_secret not configured."}

        audience = self._get_fleet_api_url(region)
        client = await self._get_client()

        try:
            logger.info("Exchanging authorization code for tokens...")

            response = await client.post(
                f"{TESLA_FLEET_AUTH_URL}/oauth2/v3/token",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "grant_type": "authorization_code",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "audience": audience,
                    "redirect_uri": redirect_uri,
                    "scope": TESLA_SCOPES,
                },
            )

            if response.status_code == 200:
                data = response.json()
                self._access_token = data.get("access_token")
                self._token_expiry = time.time() + data.get("expires_in", 3600)

                # Save refresh token
                refresh_token = data.get("refresh_token")
                if refresh_token:
                    self.config.set("tesla", "refresh_token", refresh_token)
                    logger.info("Refresh token saved from code exchange")

                self._last_error = None
                logger.info("Token exchange successful!")
                return {"success": True}
            else:
                error_detail = response.text[:500]
                self._last_error = f"Token exchange failed (HTTP {response.status_code}): {error_detail}"
                logger.error(self._last_error)
                return {"error": self._last_error}

        except Exception as e:
            self._last_error = f"Token exchange error: {str(e)}"
            logger.error(self._last_error)
            return {"error": self._last_error}

    async def refresh_access_token(self, refresh_token: str = None) -> bool:
        """Refresh the access token using the Fleet API auth endpoint.

        Uses fleet-auth.prd.vn.cloud.tesla.com for token refresh.
        """
        if not refresh_token:
            refresh_token = self.config.get("tesla", "refresh_token")
        if not refresh_token:
            self._last_error = "No Tesla refresh token configured. Please complete the OAuth login."
            logger.error(self._last_error)
            return False

        client_id = self.config.get("tesla", "client_id")
        if not client_id:
            self._last_error = "No Tesla client_id configured."
            logger.error(self._last_error)
            return False

        client = await self._get_client()

        try:
            logger.info("Refreshing Tesla Fleet API token...")

            response = await client.post(
                f"{TESLA_FLEET_AUTH_URL}/oauth2/v3/token",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "refresh_token": refresh_token,
                },
            )

            if response.status_code == 200:
                data = response.json()
                self._access_token = data.get("access_token")
                self._token_expiry = time.time() + data.get("expires_in", 3600)

                # IMPORTANT: Refresh tokens are single-use in Fleet API!
                # Always save the new refresh token.
                new_refresh = data.get("refresh_token")
                if new_refresh:
                    self.config.set("tesla", "refresh_token", new_refresh)
                    logger.info("New refresh token saved (single-use rotation)")

                self._last_error = None
                logger.info("Tesla access token refreshed successfully")
                return True
            else:
                error_detail = response.text[:500]
                self._last_error = f"Token refresh failed (HTTP {response.status_code}): {error_detail}"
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

    async def get_vehicles(self) -> dict:
        """Get list of vehicles on the account via Fleet API.

        Returns a dict with 'vehicles' list and optional 'error' message.
        """
        if not await self._ensure_token():
            return {
                "vehicles": [],
                "error": self._last_error or "Failed to authenticate with Tesla Fleet API",
            }

        try:
            client = await self._get_client()
            fleet_url = self._get_fleet_api_url()

            response = await client.get(
                f"{fleet_url}/api/1/vehicles",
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
                # Token might be expired, try refreshing
                self._access_token = None
                if await self._ensure_token():
                    return await self.get_vehicles()
                self._last_error = (
                    f"Unauthorized (HTTP 401). Your token may be expired. "
                    f"Try re-authenticating with Tesla. Response: {response.text[:300]}"
                )
                return {"vehicles": [], "error": self._last_error}
            elif response.status_code == 412:
                self._last_error = (
                    "HTTP 412: Your account requires the Fleet API. "
                    "Please complete the OAuth setup with your Fleet API credentials."
                )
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
        """Get the current vehicle location via the Fleet API."""
        vehicle_id = self.config.get("tesla", "vehicle_id")
        if not vehicle_id:
            logger.warning("No vehicle ID configured")
            return None

        if not await self._ensure_token():
            return None

        try:
            client = await self._get_client()
            fleet_url = self._get_fleet_api_url()

            response = await client.get(
                f"{fleet_url}/api/1/vehicles/{vehicle_id}/vehicle_data",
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
            elif response.status_code == 401:
                # Token expired, clear and retry on next poll
                self._access_token = None
                logger.warning("Token expired during location fetch, will retry")
                return None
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

    @property
    def is_authenticated(self) -> bool:
        """Check if we have a valid refresh token."""
        return bool(self.config.get("tesla", "refresh_token"))
