"""API routes for Tesla Garage Butler."""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from app.config import Config

logger = logging.getLogger("tesla_garage_butler.api")

router = APIRouter(prefix="/api")


# --- Pydantic models ---

class TeslaConfig(BaseModel):
    email: Optional[str] = None
    refresh_token: Optional[str] = None
    vehicle_id: Optional[str] = None
    poll_interval_seconds: Optional[int] = None
    region: Optional[str] = None
    client_id: Optional[str] = None


class GarageConfig(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    geofence_radius_meters: Optional[int] = None


class AladdinConfig(BaseModel):
    email: Optional[str] = None
    password: Optional[str] = None
    device_id: Optional[str] = None
    door_number: Optional[int] = None


class NotificationConfig(BaseModel):
    provider: Optional[str] = None
    ntfy_server: Optional[str] = None
    ntfy_topic: Optional[str] = None
    pushover_user_key: Optional[str] = None
    pushover_api_token: Optional[str] = None


class AppConfig(BaseModel):
    cooldown_minutes: Optional[int] = None
    auto_close_minutes: Optional[int] = None
    require_confirmation: Optional[bool] = None
    base_url: Optional[str] = None


class DetectVehiclesRequest(BaseModel):
    """Request body for vehicle detection - allows passing token directly."""
    refresh_token: Optional[str] = None
    region: Optional[str] = None


# --- Status endpoint ---

@router.get("/status")
async def get_status(request: Request):
    """Get the current status of all services."""
    app = request.app
    tesla = app.state.tesla_service
    aladdin = app.state.aladdin_service
    config = Config()

    door_status = aladdin.door_status
    vehicle_data = tesla.last_vehicle_data

    return {
        "monitoring": tesla.is_monitoring,
        "vehicle": {
            "data": vehicle_data,
            "in_geofence": tesla.inside_geofence,
        },
        "garage": {
            "door_status": door_status,
            "aladdin_connected": aladdin.is_authenticated,
        },
        "config": {
            "geofence_radius": config.get("garage", "geofence_radius_meters"),
            "cooldown_minutes": config.get("app", "cooldown_minutes"),
            "notification_provider": config.get("notifications", "provider"),
        },
    }


# --- Action endpoints (called from notifications) ---

@router.post("/action/open")
async def action_open_garage(request: Request, token: str = Query(...)):
    """Open the garage door (called from notification action button)."""
    app = request.app
    notification_service = app.state.notification_service
    aladdin = app.state.aladdin_service

    if not notification_service.validate_action_token(token):
        raise HTTPException(status_code=403, detail="Invalid or expired action token")

    success = await aladdin.open_door()

    if success:
        await notification_service.send_status_notification(
            "Garage Door Opened",
            "Your garage door has been opened successfully."
        )
        return {"status": "success", "message": "Garage door opening"}
    else:
        raise HTTPException(status_code=500, detail="Failed to open garage door")


@router.post("/action/close")
async def action_close_garage(request: Request, token: str = Query(None)):
    """Close the garage door."""
    app = request.app
    aladdin = app.state.aladdin_service

    success = await aladdin.close_door()

    if success:
        return {"status": "success", "message": "Garage door closing"}
    else:
        raise HTTPException(status_code=500, detail="Failed to close garage door")


@router.post("/action/dismiss")
async def action_dismiss(request: Request, token: str = Query(...)):
    """Dismiss the notification (consume the token)."""
    app = request.app
    notification_service = app.state.notification_service
    notification_service.validate_action_token(token)
    return {"status": "dismissed"}


@router.post("/action/toggle")
async def action_toggle_garage(request: Request):
    """Toggle the garage door."""
    app = request.app
    aladdin = app.state.aladdin_service

    success = await aladdin.toggle_door()

    if success:
        return {"status": "success", "message": "Garage door toggled"}
    else:
        raise HTTPException(status_code=500, detail="Failed to toggle garage door")


# --- Door status ---

@router.get("/door/status")
async def get_door_status(request: Request):
    """Get current garage door status."""
    app = request.app
    aladdin = app.state.aladdin_service
    status = await aladdin.get_door_status()
    return {"status": status}


# --- Configuration endpoints ---

@router.get("/config")
async def get_config():
    """Get current configuration (sensitive fields masked)."""
    config = Config()
    data = config.get_all()

    # Mask sensitive fields
    masked = {}
    for section, values in data.items():
        masked[section] = {}
        for key, value in values.items():
            if any(s in key for s in ["password", "token", "secret", "api_token", "user_key"]):
                masked[section][key] = "••••••••" if value else ""
            else:
                masked[section][key] = value

    return masked


@router.get("/config/raw")
async def get_config_raw():
    """Get raw configuration (for internal use only)."""
    config = Config()
    return config.get_all_raw()


@router.post("/config/tesla")
async def update_tesla_config(data: TeslaConfig):
    """Update Tesla configuration."""
    config = Config()
    update = {k: v for k, v in data.dict().items() if v is not None}
    config.update_section("tesla", update)
    return {"status": "updated", "section": "tesla"}


@router.post("/config/garage")
async def update_garage_config(data: GarageConfig):
    """Update garage/geofence configuration."""
    config = Config()
    update = {k: v for k, v in data.dict().items() if v is not None}
    config.update_section("garage", update)
    return {"status": "updated", "section": "garage"}


@router.post("/config/aladdin")
async def update_aladdin_config(data: AladdinConfig):
    """Update Aladdin Connect configuration."""
    config = Config()
    update = {k: v for k, v in data.dict().items() if v is not None}
    config.update_section("aladdin", update)
    return {"status": "updated", "section": "aladdin"}


@router.post("/config/notifications")
async def update_notification_config(data: NotificationConfig):
    """Update notification configuration."""
    config = Config()
    update = {k: v for k, v in data.dict().items() if v is not None}
    config.update_section("notifications", update)
    return {"status": "updated", "section": "notifications"}


@router.post("/config/app")
async def update_app_config(data: AppConfig):
    """Update app configuration."""
    config = Config()
    update = {k: v for k, v in data.dict().items() if v is not None}
    config.update_section("app", update)
    return {"status": "updated", "section": "app"}


# --- Tesla endpoints ---

@router.get("/tesla/vehicles")
async def get_tesla_vehicles(request: Request):
    """Get list of Tesla vehicles (uses saved config token)."""
    app = request.app
    tesla = app.state.tesla_service
    result = await tesla.get_vehicles()
    return result


@router.post("/tesla/vehicles/detect")
async def detect_tesla_vehicles(request: Request, body: DetectVehiclesRequest):
    """Detect Tesla vehicles using a provided refresh token.
    
    This endpoint is used during setup - it accepts the refresh token directly
    so the user doesn't have to save first, then detect separately.
    It also saves the token to config if detection succeeds.
    """
    app = request.app
    tesla = app.state.tesla_service
    config = Config()

    refresh_token = body.refresh_token or config.get("tesla", "refresh_token")

    if not refresh_token:
        return {
            "vehicles": [],
            "error": "No refresh token provided. Please enter your Tesla refresh token first.",
        }

    # Save the region if provided
    if body.region:
        config.set("tesla", "region", body.region)

    # Try to detect vehicles with the provided token
    result = await tesla.get_vehicles(refresh_token=refresh_token)

    # If successful, save the refresh token to config
    if result.get("vehicles"):
        config.set("tesla", "refresh_token", refresh_token)
        logger.info(f"Saved refresh token after successful vehicle detection")

    return result


@router.get("/tesla/location")
async def get_tesla_location(request: Request):
    """Get current Tesla location."""
    app = request.app
    tesla = app.state.tesla_service
    location = await tesla.get_vehicle_location()
    return {"location": location}


# --- Test endpoints ---

@router.post("/test/notification")
async def test_notification(request: Request):
    """Send a test notification."""
    app = request.app
    notification_service = app.state.notification_service
    success = await notification_service.send_garage_notification()
    return {"status": "sent" if success else "failed"}


@router.post("/test/aladdin")
async def test_aladdin(request: Request):
    """Test Aladdin Connect connection."""
    app = request.app
    aladdin = app.state.aladdin_service
    success = await aladdin.login()
    if success:
        status = await aladdin.get_door_status()
        return {"status": "connected", "door_status": status}
    return {"status": "failed"}


# --- Monitoring control ---

@router.post("/monitoring/start")
async def start_monitoring(request: Request):
    """Start the Tesla location monitoring."""
    import asyncio
    app = request.app
    tesla = app.state.tesla_service

    if not tesla.is_monitoring:
        asyncio.create_task(tesla.monitor_loop())
        return {"status": "started"}
    return {"status": "already_running"}


@router.post("/monitoring/stop")
async def stop_monitoring(request: Request):
    """Stop the Tesla location monitoring."""
    app = request.app
    tesla = app.state.tesla_service
    tesla.stop_monitoring()
    return {"status": "stopped"}
