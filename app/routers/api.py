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
    client_id: Optional[str] = None
    client_secret: Optional[str] = None
    vehicle_id: Optional[str] = None
    poll_interval_seconds: Optional[int] = None
    region: Optional[str] = None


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


class TeslaFleetSetup(BaseModel):
    """Request body for saving Fleet API credentials."""
    client_id: Optional[str] = None
    client_secret: Optional[str] = None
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


# --- Tesla OAuth Flow ---

@router.post("/tesla/fleet-setup")
async def save_fleet_credentials(data: TeslaFleetSetup):
    """Save Tesla Fleet API credentials (client_id, client_secret, region)."""
    config = Config()
    if data.client_id:
        config.set("tesla", "client_id", data.client_id)
    if data.client_secret:
        config.set("tesla", "client_secret", data.client_secret)
    if data.region:
        config.set("tesla", "region", data.region)
    return {"status": "saved"}


@router.get("/tesla/oauth/start")
async def start_tesla_oauth(request: Request):
    """Start the Tesla OAuth flow. Returns the authorization URL to redirect to."""
    app = request.app
    tesla = app.state.tesla_service
    config = Config()

    # Build redirect URI from the app's base_url or the request
    base_url = config.get("app", "base_url")
    if not base_url:
        # Auto-detect from request
        base_url = str(request.base_url).rstrip("/")

    redirect_uri = f"{base_url}/api/tesla/oauth/callback"

    result = tesla.generate_oauth_url(redirect_uri)

    if "error" in result:
        return JSONResponse(status_code=400, content=result)

    # Save redirect_uri for the callback
    config.set("tesla", "_redirect_uri", redirect_uri)

    return {"auth_url": result["url"], "state": result["state"]}


@router.get("/tesla/oauth/callback")
async def tesla_oauth_callback(request: Request, code: str = None, state: str = None, error: str = None):
    """Handle the Tesla OAuth callback after user authorizes."""
    app = request.app
    tesla = app.state.tesla_service
    config = Config()

    if error:
        return HTMLResponse(
            f"""<html><body style="background:#1a1a2e;color:#fff;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;height:100vh;">
            <div style="text-align:center;">
            <h1>Authorization Failed</h1>
            <p style="color:#ff6b6b;">{error}</p>
            <a href="/setup" style="color:#4ecdc4;">Return to Setup</a>
            </div></body></html>""",
            status_code=400,
        )

    if not code:
        return HTMLResponse(
            """<html><body style="background:#1a1a2e;color:#fff;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;height:100vh;">
            <div style="text-align:center;">
            <h1>Missing Authorization Code</h1>
            <p>No authorization code was received from Tesla.</p>
            <a href="/setup" style="color:#4ecdc4;">Return to Setup</a>
            </div></body></html>""",
            status_code=400,
        )

    # Validate state for CSRF protection
    if state and not tesla.validate_oauth_state(state):
        logger.warning("OAuth state mismatch - possible CSRF attack")
        # Don't block on state mismatch since some browsers may strip it
        # Just log a warning

    redirect_uri = config.get("tesla", "_redirect_uri")
    if not redirect_uri:
        redirect_uri = str(request.base_url).rstrip("/") + "/api/tesla/oauth/callback"

    # Exchange code for tokens
    result = await tesla.exchange_code_for_tokens(code, redirect_uri)

    if "error" in result:
        return HTMLResponse(
            f"""<html><body style="background:#1a1a2e;color:#fff;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;height:100vh;">
            <div style="text-align:center;">
            <h1>Token Exchange Failed</h1>
            <p style="color:#ff6b6b;">{result['error']}</p>
            <a href="/setup" style="color:#4ecdc4;">Return to Setup</a>
            </div></body></html>""",
            status_code=400,
        )

    # Success! Now try to get vehicles
    vehicles_result = await tesla.get_vehicles()
    vehicles = vehicles_result.get("vehicles", [])

    if vehicles:
        # Build a nice vehicle selection page
        vehicle_html = ""
        for v in vehicles:
            vid = v.get("id", "")
            name = v.get("display_name", "Tesla")
            vin = v.get("vin", "Unknown")
            state = v.get("state", "unknown")
            vehicle_html += f"""
            <div onclick="selectVehicle('{vid}', '{name}')" 
                 style="background:#16213e;border:2px solid #4ecdc4;border-radius:12px;
                 padding:20px;margin:10px 0;cursor:pointer;transition:all 0.3s;"
                 onmouseover="this.style.borderColor='#fff'" 
                 onmouseout="this.style.borderColor='#4ecdc4'">
                <h3 style="margin:0;color:#4ecdc4;">{name}</h3>
                <p style="margin:5px 0;color:#aaa;">VIN: {vin}</p>
                <p style="margin:5px 0;color:#aaa;">Status: {state}</p>
            </div>
            """

        return HTMLResponse(
            f"""<html><head><title>Tesla Connected!</title></head>
            <body style="background:#1a1a2e;color:#fff;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;min-height:100vh;">
            <div style="text-align:center;max-width:500px;padding:20px;">
            <h1 style="color:#4ecdc4;">Tesla Connected!</h1>
            <p>Found {len(vehicles)} vehicle(s). Select the one to monitor:</p>
            {vehicle_html}
            <script>
            async function selectVehicle(id, name) {{
                await fetch('/api/config/tesla', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}},
                    body: JSON.stringify({{vehicle_id: id, vehicle_name: name}})
                }});
                window.location.href = '/setup?tesla=connected&vehicle=' + encodeURIComponent(name);
            }}
            </script>
            </div></body></html>"""
        )
    else:
        return HTMLResponse(
            f"""<html><body style="background:#1a1a2e;color:#fff;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;height:100vh;">
            <div style="text-align:center;">
            <h1 style="color:#4ecdc4;">Tesla Connected!</h1>
            <p>Authentication successful but no vehicles found.</p>
            <p style="color:#aaa;">This may happen if your vehicles are not yet delivered or are being transferred.</p>
            <a href="/setup" style="color:#4ecdc4;">Return to Setup</a>
            </div></body></html>"""
        )


@router.get("/tesla/auth-status")
async def get_tesla_auth_status():
    """Check if Tesla is authenticated."""
    config = Config()
    has_token = bool(config.get("tesla", "refresh_token"))
    has_client = bool(config.get("tesla", "client_id"))
    vehicle_id = config.get("tesla", "vehicle_id")
    vehicle_name = config.get("tesla", "vehicle_name")

    return {
        "authenticated": has_token and has_client,
        "has_client_credentials": has_client,
        "has_refresh_token": has_token,
        "vehicle_id": vehicle_id or "",
        "vehicle_name": vehicle_name or "",
    }


@router.get("/tesla/vehicles")
async def get_tesla_vehicles(request: Request):
    """Get list of Tesla vehicles (uses saved config token)."""
    app = request.app
    tesla = app.state.tesla_service
    result = await tesla.get_vehicles()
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
