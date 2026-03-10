"""Push notification service supporting ntfy and Pushover."""

import logging
import secrets
from typing import Optional

import httpx

from app.config import Config

logger = logging.getLogger("tesla_garage_butler.notifications")


class NotificationService:
    """Service for sending push notifications with action buttons."""

    def __init__(self):
        self.config = Config()
        self._http_client: Optional[httpx.AsyncClient] = None
        self._pending_actions: dict = {}

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=15.0)
        return self._http_client

    def _get_base_url(self) -> str:
        """Get the app's base URL for action callbacks."""
        return self.config.get("app", "base_url") or "http://localhost:8555"

    def generate_action_token(self) -> str:
        """Generate a one-time token for a notification action."""
        token = secrets.token_urlsafe(32)
        self._pending_actions[token] = {"used": False}
        return token

    def validate_action_token(self, token: str) -> bool:
        """Validate and consume a one-time action token."""
        action = self._pending_actions.get(token)
        if action and not action["used"]:
            action["used"] = True
            return True
        return False

    async def send_garage_notification(self) -> bool:
        """Send a 'garage door detected' notification with action buttons."""
        provider = self.config.get("notifications", "provider") or "ntfy"

        if provider == "ntfy":
            return await self._send_ntfy_notification()
        elif provider == "pushover":
            return await self._send_pushover_notification()
        else:
            logger.error(f"Unknown notification provider: {provider}")
            return False

    async def _send_ntfy_notification(self) -> bool:
        """Send notification via ntfy with action buttons."""
        server = self.config.get("notifications", "ntfy_server") or "https://ntfy.sh"
        topic = self.config.get("notifications", "ntfy_topic") or "tesla-garage-butler"
        base_url = self._get_base_url()
        action_token = self.generate_action_token()

        try:
            client = await self._get_client()
            response = await client.post(
                f"{server}/{topic}",
                headers={
                    "Title": "🏠 Tesla at Garage",
                    "Priority": "high",
                    "Tags": "car,house",
                    "Actions": (
                        f"http, Open Garage, {base_url}/api/action/open?token={action_token}, "
                        f"method=POST, clear=true; "
                        f"http, Dismiss, {base_url}/api/action/dismiss?token={action_token}, "
                        f"method=POST, clear=true"
                    ),
                    "Click": f"{base_url}/dashboard",
                },
                content="Your Tesla has arrived at the garage. Tap to open the garage door.",
            )

            if response.status_code == 200:
                logger.info("ntfy notification sent successfully")
                return True
            else:
                logger.error(f"ntfy notification failed: {response.status_code} {response.text}")
                return False
        except Exception as e:
            logger.error(f"ntfy notification error: {e}")
            return False

    async def _send_pushover_notification(self) -> bool:
        """Send notification via Pushover with supplementary URL."""
        user_key = self.config.get("notifications", "pushover_user_key")
        api_token = self.config.get("notifications", "pushover_api_token")
        base_url = self._get_base_url()
        action_token = self.generate_action_token()

        if not user_key or not api_token:
            logger.error("Pushover credentials not configured")
            return False

        try:
            client = await self._get_client()
            response = await client.post(
                "https://api.pushover.net/1/messages.json",
                data={
                    "token": api_token,
                    "user": user_key,
                    "title": "Tesla at Garage",
                    "message": "Your Tesla has arrived at the garage. Tap to open the garage door.",
                    "priority": 1,
                    "url": f"{base_url}/api/action/open?token={action_token}",
                    "url_title": "Open Garage Door",
                    "sound": "bike",
                },
            )

            if response.status_code == 200:
                logger.info("Pushover notification sent successfully")
                return True
            else:
                logger.error(f"Pushover notification failed: {response.status_code}")
                return False
        except Exception as e:
            logger.error(f"Pushover notification error: {e}")
            return False

    async def send_status_notification(self, title: str, message: str) -> bool:
        """Send a simple status notification (no action buttons)."""
        provider = self.config.get("notifications", "provider") or "ntfy"

        try:
            client = await self._get_client()

            if provider == "ntfy":
                server = self.config.get("notifications", "ntfy_server") or "https://ntfy.sh"
                topic = self.config.get("notifications", "ntfy_topic") or "tesla-garage-butler"
                response = await client.post(
                    f"{server}/{topic}",
                    headers={"Title": title, "Priority": "default", "Tags": "house"},
                    content=message,
                )
                return response.status_code == 200

            elif provider == "pushover":
                user_key = self.config.get("notifications", "pushover_user_key")
                api_token = self.config.get("notifications", "pushover_api_token")
                response = await client.post(
                    "https://api.pushover.net/1/messages.json",
                    data={
                        "token": api_token,
                        "user": user_key,
                        "title": title,
                        "message": message,
                    },
                )
                return response.status_code == 200

        except Exception as e:
            logger.error(f"Status notification error: {e}")
            return False
