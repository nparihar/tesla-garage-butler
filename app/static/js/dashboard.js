// Tesla Garage Butler - Dashboard JavaScript

const API_BASE = '';
let refreshInterval = null;

// --- Toast notifications ---
function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
}

// --- Log management ---
function addLog(message, type = '') {
    const container = document.getElementById('log-container');
    const now = new Date();
    const time = now.toLocaleTimeString('en-US', { hour12: false });

    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.innerHTML = `
        <span class="log-time">${time}</span>
        <span class="log-message ${type}">${message}</span>
    `;

    container.insertBefore(entry, container.firstChild);

    // Keep only last 50 entries
    while (container.children.length > 50) {
        container.removeChild(container.lastChild);
    }
}

function clearLog() {
    const container = document.getElementById('log-container');
    container.innerHTML = '';
    addLog('Log cleared');
}

// --- Status refresh ---
async function refreshStatus() {
    try {
        const response = await fetch(`${API_BASE}/api/status`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();

        // Update Tesla card
        const vehicleData = data.vehicle?.data || {};
        const state = vehicleData.state || 'unknown';

        document.getElementById('vehicle-state').textContent = state;
        document.getElementById('vehicle-geofence').textContent =
            data.vehicle?.in_geofence ? 'Yes' : 'No';

        const teslaBadge = document.getElementById('tesla-status-badge');
        if (state === 'online') {
            teslaBadge.textContent = 'Online';
            teslaBadge.className = 'status-badge online';
        } else if (state === 'asleep') {
            teslaBadge.textContent = 'Asleep';
            teslaBadge.className = 'status-badge';
        } else {
            teslaBadge.textContent = state;
            teslaBadge.className = 'status-badge';
        }

        if (vehicleData.latitude && vehicleData.longitude) {
            document.getElementById('vehicle-location').textContent =
                `${vehicleData.latitude.toFixed(4)}, ${vehicleData.longitude.toFixed(4)}`;
        }

        // Update monitoring status
        const monitoring = data.monitoring;
        document.getElementById('monitoring-status').textContent =
            monitoring ? 'Active' : 'Stopped';
        document.getElementById('monitoring-status').style.color =
            monitoring ? 'var(--accent-green)' : 'var(--accent-red)';

        const monitorBtn = document.getElementById('btn-monitor');
        monitorBtn.textContent = monitoring ? 'Stop Monitoring' : 'Start Monitoring';

        // Update Garage card
        const doorStatus = data.garage?.door_status || 'unknown';
        const garageBadge = document.getElementById('garage-status-badge');
        garageBadge.textContent = doorStatus;

        if (doorStatus === 'open' || doorStatus === 'opening') {
            garageBadge.className = 'status-badge open';
            document.getElementById('door-panel').classList.add('open');
        } else if (doorStatus === 'closed' || doorStatus === 'closing') {
            garageBadge.className = 'status-badge closed';
            document.getElementById('door-panel').classList.remove('open');
        } else {
            garageBadge.className = 'status-badge';
        }

        // Update geofence highlight
        const teslaCard = document.getElementById('tesla-card');
        if (data.vehicle?.in_geofence) {
            teslaCard.style.borderColor = 'var(--accent-green)';
            document.getElementById('vehicle-geofence').style.color = 'var(--accent-green)';
        } else {
            teslaCard.style.borderColor = 'var(--border-color)';
            document.getElementById('vehicle-geofence').style.color = '';
        }

    } catch (error) {
        console.error('Status refresh error:', error);
    }
}

// --- Garage controls ---
async function openGarage() {
    try {
        const btn = document.getElementById('btn-open');
        btn.disabled = true;
        btn.textContent = 'Opening...';

        const response = await fetch(`${API_BASE}/api/action/toggle`, {
            method: 'POST',
        });

        if (response.ok) {
            showToast('Opening garage door...', 'success');
            addLog('Garage door open command sent', 'success');
        } else {
            throw new Error('Failed to open');
        }
    } catch (error) {
        showToast('Failed to open garage door', 'error');
        addLog('Failed to open garage door', 'error');
    } finally {
        const btn = document.getElementById('btn-open');
        btn.disabled = false;
        btn.innerHTML = '<span class="btn-icon">▲</span> Open';
        setTimeout(refreshStatus, 2000);
    }
}

async function closeGarage() {
    try {
        const btn = document.getElementById('btn-close');
        btn.disabled = true;
        btn.textContent = 'Closing...';

        const response = await fetch(`${API_BASE}/api/action/close`, {
            method: 'POST',
        });

        if (response.ok) {
            showToast('Closing garage door...', 'success');
            addLog('Garage door close command sent', 'success');
        } else {
            throw new Error('Failed to close');
        }
    } catch (error) {
        showToast('Failed to close garage door', 'error');
        addLog('Failed to close garage door', 'error');
    } finally {
        const btn = document.getElementById('btn-close');
        btn.disabled = false;
        btn.innerHTML = '<span class="btn-icon">▼</span> Close';
        setTimeout(refreshStatus, 2000);
    }
}

// --- Monitoring control ---
async function toggleMonitoring() {
    const btn = document.getElementById('btn-monitor');
    const isRunning = btn.textContent.includes('Stop');

    try {
        const endpoint = isRunning ? '/api/monitoring/stop' : '/api/monitoring/start';
        const response = await fetch(`${API_BASE}${endpoint}`, { method: 'POST' });

        if (response.ok) {
            const action = isRunning ? 'stopped' : 'started';
            showToast(`Monitoring ${action}`, 'success');
            addLog(`Monitoring ${action}`, 'success');
            setTimeout(refreshStatus, 500);
        }
    } catch (error) {
        showToast('Failed to toggle monitoring', 'error');
    }
}

// --- Test notification ---
async function testNotification() {
    try {
        const response = await fetch(`${API_BASE}/api/test/notification`, { method: 'POST' });
        const data = await response.json();

        if (data.status === 'sent') {
            showToast('Test notification sent! Check your phone.', 'success');
            addLog('Test notification sent', 'success');
        } else {
            showToast('Failed to send notification', 'error');
            addLog('Test notification failed', 'error');
        }
    } catch (error) {
        showToast('Failed to send notification', 'error');
    }
}

// --- Auto-refresh ---
function startAutoRefresh() {
    refreshStatus();
    refreshInterval = setInterval(refreshStatus, 10000); // Every 10 seconds
}

// --- Initialize ---
document.addEventListener('DOMContentLoaded', () => {
    addLog('Dashboard loaded');
    startAutoRefresh();
});
