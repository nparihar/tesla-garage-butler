"""Tesla Garage Butler - Main Application."""

import asyncio
import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import Config
from app.routers.api import router as api_router
from app.services.tesla_service import TeslaService
from app.services.aladdin_service import AladdinService
from app.services.notification_service import NotificationService

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("tesla_garage_butler")

# Create FastAPI app
app = FastAPI(
    title="Tesla Garage Butler",
    description="Automatically detect your Tesla at the garage and open the door",
    version="1.0.0",
)

# Static files and templates
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

# Include API router
app.include_router(api_router)


@app.on_event("startup")
async def startup():
    """Initialize services on startup."""
    logger.info("Starting Tesla Garage Butler...")

    config = Config()

    # Initialize services
    tesla_service = TeslaService()
    aladdin_service = AladdinService()
    notification_service = NotificationService()

    # Store services in app state
    app.state.tesla_service = tesla_service
    app.state.aladdin_service = aladdin_service
    app.state.notification_service = notification_service

    # Set up geofence callbacks
    async def on_geofence_enter(location=None):
        """Called when Tesla enters the garage geofence."""
        logger.info("GEOFENCE ENTER: Sending notification...")
        if config.get("app", "require_confirmation"):
            await notification_service.send_garage_notification()
        else:
            # Auto-open without confirmation
            success = await aladdin_service.open_door()
            if success:
                await notification_service.send_status_notification(
                    "Garage Door Opened",
                    "Your garage door was automatically opened."
                )

    async def on_geofence_exit(location=None):
        """Called when Tesla exits the garage geofence."""
        auto_close = config.get("app", "auto_close_minutes")
        if auto_close and auto_close > 0:
            logger.info(f"Scheduling auto-close in {auto_close} minutes")
            await asyncio.sleep(auto_close * 60)
            status = await aladdin_service.get_door_status()
            if status == "open":
                await aladdin_service.close_door()
                await notification_service.send_status_notification(
                    "Garage Door Auto-Closed",
                    f"Your garage door was automatically closed after {auto_close} minutes."
                )

    tesla_service.set_callbacks(on_enter=on_geofence_enter, on_exit=on_geofence_exit)

    # Auto-start monitoring if configured
    tesla_email = config.get("tesla", "refresh_token")
    if tesla_email:
        logger.info("Tesla credentials found, starting monitoring...")
        asyncio.create_task(tesla_service.monitor_loop())
    else:
        logger.info("Tesla not configured yet. Visit the dashboard to set up.")

    # Try to connect to Aladdin
    aladdin_email = config.get("aladdin", "email")
    if aladdin_email:
        logger.info("Attempting Aladdin Connect login...")
        success = await aladdin_service.login()
        if success:
            logger.info("Aladdin Connect connected!")
        else:
            logger.warning("Aladdin Connect login failed - check credentials")


@app.on_event("shutdown")
async def shutdown():
    """Clean up on shutdown."""
    logger.info("Shutting down Tesla Garage Butler...")
    app.state.tesla_service.stop_monitoring()


# --- Page routes ---

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    """Redirect to dashboard."""
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Main dashboard page."""
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/setup", response_class=HTMLResponse)
async def setup(request: Request):
    """Setup/configuration page."""
    return templates.TemplateResponse("setup.html", {"request": request})


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy", "service": "tesla-garage-butler"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8555)
