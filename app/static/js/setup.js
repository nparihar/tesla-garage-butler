// Tesla Garage Butler - Setup Page JavaScript

const API_BASE = '';

// --- Toast notifications ---
function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
}

// --- Section toggle ---
function toggleSection(name) {
    const section = document.getElementById(`section-${name}`);
    section.classList.toggle('expanded');
}

// --- Load existing config ---
async function loadConfig() {
    try {
        const response = await fetch(`${API_BASE}/api/config`);
        if (!response.ok) return;
        const config = await response.json();

        // Tesla
        if (config.tesla) {
            document.getElementById('tesla-email').value = config.tesla.email || '';
            document.getElementById('tesla-vehicle').value = config.tesla.vehicle_id || '';
            document.getElementById('tesla-poll').value = config.tesla.poll_interval_seconds || 30;
            if (config.tesla.email) {
                document.getElementById('status-tesla').textContent = 'Configured';
                document.getElementById('status-tesla').classList.add('configured');
            }
        }

        // Garage
        if (config.garage) {
            if (config.garage.latitude) {
                document.getElementById('garage-lat').value = config.garage.latitude;
            }
            if (config.garage.longitude) {
                document.getElementById('garage-lon').value = config.garage.longitude;
            }
            const radius = config.garage.geofence_radius_meters || 50;
            document.getElementById('garage-radius').value = radius;
            document.getElementById('radius-value').textContent = radius + 'm';
            if (config.garage.latitude && config.garage.longitude) {
                document.getElementById('status-garage').textContent = 'Configured';
                document.getElementById('status-garage').classList.add('configured');
            }
        }

        // Aladdin
        if (config.aladdin) {
            document.getElementById('aladdin-email').value = config.aladdin.email || '';
            document.getElementById('aladdin-door').value = config.aladdin.door_number || 1;
            if (config.aladdin.email) {
                document.getElementById('status-aladdin').textContent = 'Configured';
                document.getElementById('status-aladdin').classList.add('configured');
            }
        }

        // Notifications
        if (config.notifications) {
            document.getElementById('notif-provider').value = config.notifications.provider || 'ntfy';
            document.getElementById('ntfy-server').value = config.notifications.ntfy_server || 'https://ntfy.sh';
            document.getElementById('ntfy-topic').value = config.notifications.ntfy_topic || 'tesla-garage-butler';
            toggleNotifProvider();
            if (config.notifications.ntfy_topic || config.notifications.pushover_user_key) {
                document.getElementById('status-notifications').textContent = 'Configured';
                document.getElementById('status-notifications').classList.add('configured');
            }
        }

        // App
        if (config.app) {
            document.getElementById('app-base-url').value = config.app.base_url || '';
            document.getElementById('app-cooldown').value = config.app.cooldown_minutes || 5;
            document.getElementById('app-confirm').checked = config.app.require_confirmation !== false;
            document.getElementById('app-autoclose').value = config.app.auto_close_minutes || 0;
        }

    } catch (error) {
        console.error('Failed to load config:', error);
    }
}

// --- Save functions ---
async function saveTeslaConfig() {
    const data = {
        email: document.getElementById('tesla-email').value,
        refresh_token: document.getElementById('tesla-token').value || undefined,
        vehicle_id: document.getElementById('tesla-vehicle').value || undefined,
        poll_interval_seconds: parseInt(document.getElementById('tesla-poll').value) || 30,
    };

    // Remove undefined values
    Object.keys(data).forEach(key => data[key] === undefined && delete data[key]);

    try {
        const response = await fetch(`${API_BASE}/api/config/tesla`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });

        if (response.ok) {
            showToast('Tesla settings saved!', 'success');
            document.getElementById('status-tesla').textContent = 'Configured';
            document.getElementById('status-tesla').classList.add('configured');
        } else {
            showToast('Failed to save Tesla settings', 'error');
        }
    } catch (error) {
        showToast('Error saving settings', 'error');
    }
}

async function saveGarageConfig() {
    const data = {
        latitude: parseFloat(document.getElementById('garage-lat').value),
        longitude: parseFloat(document.getElementById('garage-lon').value),
        geofence_radius_meters: parseInt(document.getElementById('garage-radius').value),
    };

    try {
        const response = await fetch(`${API_BASE}/api/config/garage`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });

        if (response.ok) {
            showToast('Garage settings saved!', 'success');
            document.getElementById('status-garage').textContent = 'Configured';
            document.getElementById('status-garage').classList.add('configured');
        } else {
            showToast('Failed to save garage settings', 'error');
        }
    } catch (error) {
        showToast('Error saving settings', 'error');
    }
}

async function saveAladdinConfig() {
    const data = {
        email: document.getElementById('aladdin-email').value,
        password: document.getElementById('aladdin-password').value || undefined,
        door_number: parseInt(document.getElementById('aladdin-door').value),
    };

    Object.keys(data).forEach(key => data[key] === undefined && delete data[key]);

    try {
        const response = await fetch(`${API_BASE}/api/config/aladdin`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });

        if (response.ok) {
            showToast('Aladdin settings saved!', 'success');
            document.getElementById('status-aladdin').textContent = 'Configured';
            document.getElementById('status-aladdin').classList.add('configured');
        } else {
            showToast('Failed to save Aladdin settings', 'error');
        }
    } catch (error) {
        showToast('Error saving settings', 'error');
    }
}

async function saveNotificationConfig() {
    const provider = document.getElementById('notif-provider').value;
    const data = { provider };

    if (provider === 'ntfy') {
        data.ntfy_server = document.getElementById('ntfy-server').value;
        data.ntfy_topic = document.getElementById('ntfy-topic').value;
    } else {
        data.pushover_user_key = document.getElementById('pushover-user').value;
        data.pushover_api_token = document.getElementById('pushover-token').value;
    }

    try {
        const response = await fetch(`${API_BASE}/api/config/notifications`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });

        if (response.ok) {
            showToast('Notification settings saved!', 'success');
            document.getElementById('status-notifications').textContent = 'Configured';
            document.getElementById('status-notifications').classList.add('configured');
        } else {
            showToast('Failed to save notification settings', 'error');
        }
    } catch (error) {
        showToast('Error saving settings', 'error');
    }
}

async function saveAppConfig() {
    const data = {
        base_url: document.getElementById('app-base-url').value,
        cooldown_minutes: parseInt(document.getElementById('app-cooldown').value),
        require_confirmation: document.getElementById('app-confirm').checked,
        auto_close_minutes: parseInt(document.getElementById('app-autoclose').value),
    };

    try {
        const response = await fetch(`${API_BASE}/api/config/app`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });

        if (response.ok) {
            showToast('App settings saved!', 'success');
        } else {
            showToast('Failed to save app settings', 'error');
        }
    } catch (error) {
        showToast('Error saving settings', 'error');
    }
}

// --- Helper functions ---
function toggleNotifProvider() {
    const provider = document.getElementById('notif-provider').value;
    document.getElementById('ntfy-settings').style.display = provider === 'ntfy' ? 'block' : 'none';
    document.getElementById('pushover-settings').style.display = provider === 'pushover' ? 'block' : 'none';
}

async function detectVehicles() {
    try {
        showToast('Detecting vehicles...', 'info');
        const response = await fetch(`${API_BASE}/api/tesla/vehicles`);
        const data = await response.json();

        const listEl = document.getElementById('vehicle-list');
        listEl.innerHTML = '';

        if (data.vehicles && data.vehicles.length > 0) {
            data.vehicles.forEach(v => {
                const item = document.createElement('div');
                item.className = 'vehicle-item';
                item.textContent = `${v.display_name || 'Tesla'} (ID: ${v.id}) - ${v.vin || ''}`;
                item.onclick = () => {
                    document.getElementById('tesla-vehicle').value = v.id;
                    listEl.style.display = 'none';
                    showToast(`Selected: ${v.display_name || 'Tesla'}`, 'success');
                };
                listEl.appendChild(item);
            });
            listEl.style.display = 'block';
        } else {
            showToast('No vehicles found. Check your Tesla credentials.', 'error');
        }
    } catch (error) {
        showToast('Failed to detect vehicles', 'error');
    }
}

function useCurrentLocation() {
    if (navigator.geolocation) {
        navigator.geolocation.getCurrentPosition(
            (position) => {
                document.getElementById('garage-lat').value = position.coords.latitude.toFixed(6);
                document.getElementById('garage-lon').value = position.coords.longitude.toFixed(6);
                showToast('Location set from your device!', 'success');
            },
            (error) => {
                showToast('Could not get your location. Try entering manually.', 'error');
            }
        );
    } else {
        showToast('Geolocation not supported by this browser', 'error');
    }
}

async function useTeslaLocation() {
    try {
        showToast('Getting Tesla location...', 'info');
        const response = await fetch(`${API_BASE}/api/tesla/location`);
        const data = await response.json();

        if (data.location?.latitude && data.location?.longitude) {
            document.getElementById('garage-lat').value = data.location.latitude.toFixed(6);
            document.getElementById('garage-lon').value = data.location.longitude.toFixed(6);
            showToast('Location set from Tesla!', 'success');
        } else {
            showToast('Could not get Tesla location. Is the car online?', 'error');
        }
    } catch (error) {
        showToast('Failed to get Tesla location', 'error');
    }
}

async function testAladdin() {
    const resultEl = document.getElementById('aladdin-test-result');
    resultEl.style.display = 'block';
    resultEl.className = 'test-result';
    resultEl.textContent = 'Testing connection...';

    try {
        const response = await fetch(`${API_BASE}/api/test/aladdin`, { method: 'POST' });
        const data = await response.json();

        if (data.status === 'connected') {
            resultEl.className = 'test-result success';
            resultEl.textContent = `Connected! Door status: ${data.door_status}`;
        } else {
            resultEl.className = 'test-result error';
            resultEl.textContent = 'Connection failed. Check your credentials.';
        }
    } catch (error) {
        resultEl.className = 'test-result error';
        resultEl.textContent = 'Error testing connection.';
    }
}

async function testNotification() {
    try {
        showToast('Sending test notification...', 'info');
        const response = await fetch(`${API_BASE}/api/test/notification`, { method: 'POST' });
        const data = await response.json();

        if (data.status === 'sent') {
            showToast('Test notification sent! Check your phone.', 'success');
        } else {
            showToast('Failed to send test notification', 'error');
        }
    } catch (error) {
        showToast('Error sending notification', 'error');
    }
}

// --- Initialize ---
document.addEventListener('DOMContentLoaded', () => {
    loadConfig();
    // Expand first unconfigured section
    toggleSection('tesla');
});
