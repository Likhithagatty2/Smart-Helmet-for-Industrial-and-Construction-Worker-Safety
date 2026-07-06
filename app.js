// Firebase Configuration
const firebaseConfig = {
    apiKey: "AIzaSyB-IAYqWbTFVHSrDb8AHCCEstz9GNsmOk4",
    databaseURL: "https://blade-a9191-default-rtdb.firebaseio.com",
};

// Initialize Firebase
firebase.initializeApp(firebaseConfig);
const db = firebase.database();

// --- State ---
let currentUserRole = null;
let currentWorkerId = null;
let systemThresholds = {
    mq6: 3500,
    mq7: 1000,
    mq135: 2500,
    gas: 500,
    air: 150
};
let supervisorMap, workerMap;
let workerMarkers = {};

// 1. Create a local variable to hold the AI status
window.latestAIData = { fatigue: false, helmet_removed: false };
// 2. Function to "Poll" the Python server
function pollAIServer() {
    fetch('http://127.0.0.1:5000/ai_data')
        .then(response => response.json())
        .then(data => {
            window.latestAIData = data; // Store the new values
            console.log("AI Data Updated:", window.latestAIData);
        })
        .catch(err => {
            console.warn("AI Server not reachable");
        });
}
setInterval(pollAIServer, 1000);

// --- DOM Elements ---
const views = {
    login: document.getElementById('login-section'),
    supervisor: document.getElementById('supervisor-dashboard'),
    worker: document.getElementById('worker-dashboard')
};

// --- Initialization ---
loadThresholds();

// --- Login Logic ---
function showLogin(role) {
    document.getElementById('supervisor-login').classList.toggle('hidden', role !== 'supervisor');
    document.getElementById('worker-login').classList.toggle('hidden', role !== 'worker');
}

function handleSupervisorLogin() {
    const pass = document.getElementById('sup-password').value;
    if (pass === "admin123") {
        currentUserRole = 'supervisor';
        switchView('supervisor');
        initSupervisorDashboard();
    } else {
        document.getElementById('sup-error').innerText = "Invalid Password";
    }
}

function handleWorkerLogin() {
    const id = document.getElementById('worker-id-input').value;
    if (id) {
        currentWorkerId = id;
        currentUserRole = 'worker';
        switchView('worker');
        initWorkerDashboard(id);
    } else {
        document.getElementById('worker-error').innerText = "Please select a Worker ID.";
    }
}

function logout() {
    location.reload();
}

function switchView(viewName) {
    Object.values(views).forEach(el => el.classList.add('hidden'));
    if (views[viewName]) {
        views[viewName].classList.remove('hidden');
    }
}

// --- Map Initialization ---
// --- Map Initialization ---
// --- Map Initialization ---
function initMap(mapId, center = [10.1782, 76.4305]) {
    // Initialize the map object
    const map = L.map(mapId).setView(center, 18);

    // Standard Street Map (CartoDB Voyager - Clean and Fast)
    L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
        subdomains: 'abcd',
        maxZoom: 19
    }).addTo(map);

    // Fix rendering issues for hidden containers
    setTimeout(() => {
        map.invalidateSize();
    }, 500);

    return map;
}

// --- Threshold Logic ---
function loadThresholds() {
    db.ref('settings/thresholds').on('value', (snapshot) => {
        const data = snapshot.val();
        if (data) {
            Object.assign(systemThresholds, data);
            // Update UI if supervisor is logged in
            if (currentUserRole === 'supervisor') {
                document.getElementById('set-mq6').value = systemThresholds.mq6;
                document.getElementById('set-mq7').value = systemThresholds.mq7;
                document.getElementById('set-mq135').value = systemThresholds.mq135;
            }
        }
    });
}

function updateThresholds() {
    const newMq6 = document.getElementById('set-mq6').value;
    const newMq7 = document.getElementById('set-mq7').value;
    const newMq135 = document.getElementById('set-mq135').value;
    if (newMq6 && newMq7 && newMq135) {
        db.ref('settings/thresholds').set({
            mq6: parseInt(newMq6),
            mq7: parseInt(newMq7),
            mq135: parseInt(newMq135)
        }).then(() => alert("Thresholds updated!"));
    } else {
        alert("Please fill in all threshold values.");
    }
}

// --- Worker Dashboard ---
function initWorkerDashboard(workerId) {
    document.getElementById('current-worker-id').innerText = workerId;
    if (!workerMap) workerMap = initMap('worker-map');

    const liveRef = db.ref(`workers/${workerId}/live`);
    liveRef.on('value', (snapshot) => {
    const data = snapshot.val();
    
    // Check if data exists BEFORE trying to assign properties to it
    if (data) {
        // Correctly inject the local AI data into the snapshot object
        data.fatigue = window.latestAIData.fatigue;
        data.helmet_removed = window.latestAIData.helmet_removed;

        // Health & Safety
        updateYesNoCard('fatigue', data.fatigue, 'YES', 'NO');
        updateYesNoCard('helmet', data.helmet_removed, 'YES', 'NO');
        updateYesNoCard('fall', data.fall, 'YES', 'NO');
        updateYesNoCard('fire', data.fire_detected, 'YES', 'NO');
        updateYesNoCard('sos', data.emergency, 'ACTIVE', 'OFF'); // Changed 'emergency' to 'sos' to match your HTML ID

        // Update last update timestamp (Ensure this ID exists in HTML)
        const lastUpdateEl = document.getElementById('last-update');
        if(lastUpdateEl) lastUpdateEl.innerText = new Date(data.timestamp || 0).toLocaleTimeString();
        
        // Environmental
        const harmfulGas = data.mq7 || 0;
        const airQuality = data.mq6 || 0;
        updateSensorCard('gas', harmfulGas, systemThresholds.gas, 'high', 'ppm');
        updateSensorCard('air', airQuality, systemThresholds.air, 'high', 'AQI');

        // Gas Exposure
        updateSensorCard('mq6', data.mq6 || 0, systemThresholds.mq6, 'high');
        updateSensorCard('mq7', data.mq7 || 0, systemThresholds.mq7, 'high');
        updateSensorCard('mq135', data.mq135 || 0, systemThresholds.mq135, 'high');
        
        // GPS
        if (data.lat && data.lng) {
            const latLng = [data.lat, data.lng];
            console.log("GPS Data:", data.lat, data.lng);
            updateWorkerMarker(workerId, latLng, data, workerMap);
            workerMap.setView(latLng, 15);
        }
    }
});

    db.ref(`workers/${workerId}/history`).limitToLast(50).on('value', snapshot => {
        const list = document.getElementById('history-list');
        list.innerHTML = '';
        const logs = [];
        snapshot.forEach(child => logs.push(child.val()));
        logs.reverse().forEach(log => {
            const li = document.createElement('li');
            li.innerText = `[${new Date(log.timestamp).toLocaleTimeString()}] MQ6: ${log.mq6}`;
            list.appendChild(li);
        });
        calculateStats(logs);
    });
}

// --- Supervisor Dashboard ---
function initSupervisorDashboard() {
    if (!supervisorMap) supervisorMap = initMap('supervisor-map');
    
    // Set initial threshold values in UI
    document.getElementById('set-mq6').value = systemThresholds.mq6;
    document.getElementById('set-mq7').value = systemThresholds.mq7;
    document.getElementById('set-mq135').value = systemThresholds.mq135;

    db.ref('workers').on('value', (snapshot) => {
        const tbody = document.querySelector('#workers-table tbody');
        tbody.innerHTML = '';
        let activeCount = 0, hazardCount = 0;
        const now = Date.now();

        snapshot.forEach(childSnapshot => {
            const workerId = childSnapshot.key;
            const data = childSnapshot.val().live;

          
                data.fatigue = window.latestAIData.fatigue;
                data.helmet_removed = window.latestAIData.helmet_removed;
                console.log('data.fatigue:', data.fatigue, 'data.helmet_removed:', data.helmet_removed);

            if (data && (now - (data.timestamp || 0)) < 300000) { // 5 min timeout
                activeCount++;
                const isHazard = data.fall || 
                                data.emergency ||
                                data.fire_detected ||
                                data.fatigue ||         // Now using Local AI
                                data.helmet_removed ||  // Now using Local AI
                               (data.mq6 || 0) > systemThresholds.mq6 || 
                               (data.mq7 || 0) > systemThresholds.mq7 ||
                               (data.mq135 || 0) > systemThresholds.mq135;
                if (isHazard) hazardCount++;

                const tr = document.createElement('tr');
                tr.className = isHazard ? 'hazard-row' : '';
                
                const harmfulGas = data.mq7 || 0;
                const airQuality = data.mq6 || 0;

                tr.innerHTML = `
                    <td>${workerId}</td>
                    <td class="${(data.mq6 || 0) > systemThresholds.mq6 ? 'error' : ''}">${data.mq6 || 0}</td>
                    <td class="${(data.mq7 || 0) > systemThresholds.mq7 ? 'error' : ''}">${data.mq7 || 0}</td>
                    <td class="${(data.mq135 || 0) > systemThresholds.mq135 ? 'error' : ''}">${data.mq135 || 0}</td>
                    <td>${harmfulGas} ppm</td>
                    <td>${airQuality} AQI</td>
                    <td><strong class="${isHazard ? 'error' : 'safe'}">${isHazard ? 'HAZARD' : 'Safe'}</strong></td>
                    <td>${data.fatigue ? 'Yes' : 'No'}</td>
                    <td>${data.helmet_removed ? 'Yes' : 'No'}</td>
                    <td>${data.fall ? 'Yes' : 'No'}</td>
                    <td>${data.fire_detected ? 'Yes' : 'No'}</td>
                    <td><strong class="${data.emergency ? 'error' : 'safe'}">${data.emergency ? 'SOS ACTIVE' : 'Normal'}</strong></td>
                    <td>${new Date(data.timestamp || Date.now()).toLocaleTimeString()}</td>
                `;
                tbody.appendChild(tr);

                if (data.lat && data.lng) {
                    updateWorkerMarker(workerId, [data.lat, data.lng], data, supervisorMap);
                }
            } else {
                 if (workerMarkers[workerId]) {
                    workerMarkers[workerId].removeFrom(supervisorMap);
                    delete workerMarkers[workerId];
                }
            }
        });

        document.getElementById('active-count').innerText = activeCount;
        document.getElementById('hazard-count').innerText = hazardCount;
        document.getElementById('hazard-count').className = hazardCount > 0 ? 'error' : 'safe-text';
    });
}

// --- UI Update Helpers ---
function updateYesNoCard(type, isHazard, hazardText = 'YES', safeText = 'NO') {
    const card = document.getElementById(`card-${type}`);
    const valEl = document.getElementById(`val-${type}`);
    valEl.innerText = isHazard ? hazardText : safeText;
    card.classList.toggle('hazard', isHazard);
    card.classList.toggle('safe', !isHazard);
}

function updateSensorCard(type, value, threshold, trigger, unit = 'ppm') {
    const card = document.getElementById(`card-${type}`);
    const valEl = document.getElementById(`val-${type}`);
    const statusEl = card.querySelector('.status-text');
    
    valEl.innerText = value || '--';
    if(card.querySelector('.unit')) card.querySelector('.unit').innerText = unit;

    let isHazard = trigger === 'high' ? value > threshold : value < threshold;
    card.classList.toggle('hazard', isHazard);
    card.classList.toggle('safe', !isHazard);
    if (statusEl) statusEl.innerText = isHazard ? "HAZARD" : (type === 'oxy' ? 'Normal' : 'Safe');
}


function updateWorkerMarker(workerId, latLng, data, map) {
    const isHazard = data.emergency || data.fall || data.fire_detected || data.fatigue || data.helmet_removed ||
                     (data.mq6 || 0) > systemThresholds.mq6 || 
                     (data.mq135 || 0) > systemThresholds.mq135;
    const icon = L.divIcon({
        html: `<div class="map-marker ${isHazard ? 'marker-hazard' : ''}">${workerId.replace('Worker_','')}</div>`,
        className: '',
        iconSize: [40, 40],
        iconAnchor: [20, 20]
    });

    const popupContent = `
        <b>${workerId}</b><br>
        Status: ${isHazard ? 'HAZARD' : 'Safe'}<br>
    `;

    if (workerMarkers[workerId]) {
        workerMarkers[workerId].setLatLng(latLng).setIcon(icon).setPopupContent(popupContent);
    } else {
        workerMarkers[workerId] = L.marker(latLng, { icon }).addTo(map).bindPopup(popupContent);
    }
}


function calculateStats(logs) {
    const todaysLogs = logs.filter(l => l.timestamp >= new Date().setHours(0,0,0,0));
    if (todaysLogs.length > 1) {
        todaysLogs.sort((a,b) => a.timestamp - b.timestamp);
        const diffMs = todaysLogs[todaysLogs.length - 1].timestamp - todaysLogs[0].timestamp;
        const hours = Math.floor(diffMs / 3600000);
        const mins = Math.floor((diffMs % 3600000) / 60000);
        document.getElementById('working-hours').innerText = `${hours}h ${mins}m`;
        
        const sumMq6 = todaysLogs.reduce((acc, curr) => acc + (curr.mq6 || 0), 0);
        document.getElementById('avg-exposure').innerText = Math.floor(sumMq6 / todaysLogs.length);
    } else {
        document.getElementById('working-hours').innerText = "0h 0m";
    }
}


// --- Admin Utility ---
function clearDatabase() {
    if(confirm("Are you sure you want to delete ALL worker data? This cannot be undone.")) {
        db.ref('workers').remove()
            .then(() => alert("Database Cleared"))
            .catch(e => alert("Error: " + e.message));
    }
}
