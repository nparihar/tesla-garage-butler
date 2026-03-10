# Tesla Garage Butler

**Automatically detect when your Tesla is near your garage and receive a notification to open the door.**

This self-hosted Docker application for Unraid monitors your Tesla's location and sends an actionable push notification to your phone when you arrive home, allowing you to open your Genie/Aladdin Connect garage door with a single tap.

![Dashboard](https://i.imgur.com/your-dashboard-image.png) <!-- Placeholder -->

## Features

- **Tesla Fleet API Integration**: Reliably and accurately tracks your vehicle's location.
- **GPS Geofencing**: Define a custom zone around your garage to trigger notifications.
- **Actionable Push Notifications**: Uses [ntfy](https://ntfy.sh) (free, self-hostable) or Pushover to send notifications with "Open Garage" and "Dismiss" buttons.
- **Aladdin Connect Control**: Directly controls your Genie garage door via the Aladdin Connect API.
- **Web Dashboard**: A clean, mobile-friendly interface to monitor status, view activity, and manually control your garage door. Accessible from any browser, including your Tesla's.
- **Easy Unraid Deployment**: Comes with a `docker-compose.yml` and an Unraid Community Applications template for quick setup.
- **Configurable**: Set cooldowns, require confirmation, and even enable auto-closing after you leave.

## How It Works

1.  **Monitor**: The server, running in a Docker container on your Unraid, periodically checks your Tesla's GPS location using the official Tesla Fleet API.
2.  **Detect**: When the server detects your car has entered the geofence you defined (e.g., within 50 meters of your garage), it triggers an event.
3.  **Notify**: It sends a push notification to your phone with action buttons.
4.  **Confirm**: You tap the "Open Garage" button in the notification.
5.  **Action**: The server receives your confirmation and sends a command to the Aladdin Connect API to open your garage door.

## Prerequisites

1.  **Unraid Server**: Or any server that can run Docker containers.
2.  **Tesla Account**: You will need to generate a refresh token to grant the app access to your vehicle's location.
3.  **Aladdin Connect Account**: Your email and password for the Genie Aladdin Connect app.
4.  **Push Notification App**: The [ntfy](https://ntfy.sh) app (free) or [Pushover](https://pushover.net) app ($5 one-time) installed on your phone.

## Installation on Unraid

There are two easy ways to install Tesla Garage Butler on Unraid.

### Method 1: Using `docker-compose` (Recommended)

1.  SSH into your Unraid server or open the terminal.
2.  Create a new directory for the app:
    ```bash
    mkdir -p /mnt/user/appdata/tesla-garage-butler
    cd /mnt/user/appdata/tesla-garage-butler
    ```
3.  Download the `docker-compose.yml` file from this project.
4.  Create a `config` subdirectory:
    ```bash
    mkdir config
    ```
5.  Run the container:
    ```bash
    docker-compose up -d
    ```

### Method 2: Using Community Applications (CA)

1.  **Install Community Applications** on your Unraid if you haven't already.
2.  Go to the **Apps** tab in your Unraid dashboard.
3.  Search for **"Tesla Garage Butler"**.
4.  Click **Install** and configure the port and config path as needed.

## Configuration

Once the container is running, open your web browser and navigate to your Unraid server's IP address and the port you configured (e.g., `http://192.168.1.100:8555`).

Click on the **Setup** tab to configure the application. Follow the steps in order:

### 1. Tesla Account

-   **Tesla Refresh Token**: This is the most important part. You need to generate a refresh token that allows the app to access your Tesla's data. The easiest way is to use a third-party utility. **Do not share this token with anyone.**
    -   **Recommended Tool**: [Tesla Auth](https://github.com/adriankumpf/tesla_auth) (macOS/Windows/Linux app)
    -   **Alternative**: [Tesla Token Generator](https://tesla-info.com/tesla-token.php) (web-based)
-   **Vehicle ID**: After entering your token, click the "Detect" button to automatically find and list your vehicles. Select your primary vehicle.

### 2. Garage Location

-   Set the GPS coordinates of your garage. You can:
    -   Click **"Use My Current Location"** if you are at home.
    -   Click **"Use Tesla's Current Location"** to fetch the car's current position.
    -   Enter the coordinates manually (you can get them from Google Maps).
-   **Geofence Radius**: Adjust the slider to set the trigger distance. 50 meters is a good starting point.

### 3. Aladdin Connect

-   Enter the email and password you use for the Aladdin Connect mobile app.
-   Select the correct door number if you have multiple garage doors.
-   Click **"Test Connection"** to verify the credentials are correct.

### 4. Notifications

-   **Provider**: Choose between `ntfy` (free) and `Pushover`.
-   **For ntfy**:
    -   Install the ntfy app on your phone.
    -   Choose a unique, hard-to-guess **Topic** name (e.g., `tesla-garage-butler-my-secret-name`).
    -   Subscribe to that same topic in the ntfy app on your phone.
-   **For Pushover**: Enter your User Key and an App API Token.

### 5. App Settings

-   **App Base URL**: **This is crucial for notification actions to work.** Enter the public-facing URL of your app. If you are accessing it via IP address on your local network, it would be `http://<your-unraid-ip>:8555`. If you use a reverse proxy, enter the full public domain.
-   **Require confirmation**: Keep this checked for safety. Unchecking it will cause the garage to open automatically as soon as you enter the geofence.

After saving all your settings, go back to the **Dashboard** and click **"Start Monitoring"**.

## Troubleshooting

-   **Notifications not working?** Double-check the **App Base URL** in the App Settings. It must be reachable from the internet for the action buttons to work.
-   **Aladdin connection failed?** Genie sometimes updates its API. The legacy API used in this app may become unstable. As a fallback, you can use the Webhook method with a Home Assistant or SmartThings automation.
-   **Tesla location not updating?** Ensure your refresh token is correct and the car is online. The app will not wake a sleeping car to preserve battery.

## Disclaimer

This application is provided as-is. The developer is not responsible for any unintended garage door operations, security issues, or other problems. Use at your own risk. Always ensure your garage is secure and be mindful of the risks of automating physical access to your home.
