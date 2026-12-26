import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore
import SommetUi

// Step 4: real device-hero layout. Step 5 adds real weather. Last Activity made real
// 2026-08-07 once ActivityService actually worked - see its own card comment below.
PageFlickable {
    id: root
    contentWidth: width
    contentHeight: column.height + Theme.spacingLarge * 2
    clip: true

    // Home stays built after its first visit (Main.qml keptPages); each visit calls this again,
    // so the watch, devices, weather and activities refresh as they did when Home was rebuilt.
    Component.onCompleted: pageShown()
    function pageShown() {
        root.restoreMagene();
        // Which watch we are looking at - a real one, or the sample Testing mode serves.
        DeviceService.refreshDemoMode();
        DeviceService.refresh();
        // Which watches are on the USB bus, for the multi-watch picker above the device card.
        DeviceService.refreshDevices();
        // Real, 2026-08-08: Garmin detection is a cheap filesystem check (QStorageInfo +
        // one small XML file), not a USB/subprocess round trip like DeviceService's own -
        // safe to run on every Home load alongside it, not gated behind Ambit failing first.
        GarminService.detect();
        // IP-based location by default, real request 2026-08-07 (was a hardcoded central-
        // Europe default before) - detectLocationFromIp() calls refresh() itself once it has
        // real coordinates, or falls back to refresh()-with-whatever-it-had if the IP lookup
        // itself fails, so this always ends in a real fetch attempt either way.
        WeatherService.detectLocationFromIp();
        ActivityService.refresh();
        DeviceService.checkGpsOrbitStatus();
        root.refreshBikeComputers();
    }

    // --- Bike computer over USB: Garmin Edge / Hammerhead Karoo (MTP) + Bryton Aero 60 (mass
    // storage) (André, 2026-09-04; Bryton added 2026-09-24) ---
    // Detected by polling the backend's /api/mtp/devices, which covers both transports: gvfs/MTP
    // for the Garmins/Hammerhead and a plain mounted-drive scan for the Bryton (whose rides are
    // .fit at the volume root). Shown on Home like any other connected device; its rides import
    // into the library on Sync, reusing ActivityService.importFromBikeComputers() by kind. No
    // account, no settings.
    property var mtpBikeComputers: []
    // --- Bike computer over BLE: Magene C406 Pro (André, 2026-09-24) ---
    // The C406 has no USB data mode, so it's found by an on-demand Bluetooth scan (the "Search
    // for Magene" button in the experimental section below), not the MTP poll - a c406 entry
    // carries an `address` the MTP ones don't. Once found it joins the SAME unified device model
    // (switcher + hero), and Sync routes to ActivityService.importFromMagene() by kind.
    property var mageneDevices: []
    // The last Magene found, remembered across restarts (André, 2026-09-25: the desktop forgot it
    // every session). It's a sleeping BLE device, so the card is restored straight away from here
    // and Sync lists its rides on demand (a remembered entry has no ride list yet: files = null).
    Settings { id: mageneMemory; category: "magene"; property string address: ""; property string name: "" }
    function restoreMagene() {
        if (mageneMemory.address.length > 0 && root.mageneDevices.length === 0)
            root.mageneDevices = [{ "kind": "c406", "name": mageneMemory.name || "Magene C406",
                                    "address": mageneMemory.address, "activityCount": -1, "files": null }];
    }
    // --- Bryton Aero 60 over Bluetooth (André, 2026-09-26). Remembered like the Magene. The cable
    // wins, like the watch: while the Bryton is plugged in by USB only that entry shows.
    Settings { id: brytonBleMemory; category: "brytonble"; property string address: ""; property string name: "" }
    readonly property bool brytonOnUsb: mtpBikeComputers.some(b => b.kind === "bryton")
    // Its unsynced rides, from the card's hello (null = not read yet this session).
    property var brytonBleFiles: null
    // Only while its switch is on (Settings > Show in the sidebar > Devices, 2026-10-22).
    readonly property var brytonBleDevices: BikeDevices.brytonBleShown && brytonBleMemory.address.length > 0 && !brytonOnUsb
        ? [{ "kind": "brytonble", "name": brytonBleMemory.name || "AERO60", "address": brytonBleMemory.address,
             "activityCount": brytonBleFiles ? brytonBleFiles.length : -1, "files": brytonBleFiles }] : []
    onBrytonBleDevicesChanged: BikeDevices.brytonBle = brytonBleDevices.length > 0 ? brytonBleDevices[0] : null
    property bool brytonScanning: false
    // Card data from ONE connection (tools/bryton_ble.py hello): battery, profile, settings.
    property var brytonBleStatus: null
    property string brytonBleStatusFor: ""
    property bool brytonBleBusy: false
    function fetchBrytonBleStatus() {
        if (!root.activeBike || root.activeBike.kind !== "brytonble") {
            root.brytonBleStatus = null;
            root.brytonBleStatusFor = "";
            return;
        }
        const addr = root.activeBike.address;
        if (addr === root.brytonBleStatusFor || root.brytonBleBusy)
            return;
        root.brytonBleStatusFor = addr;
        root.brytonBleBusy = true;
        BikeDevices.mageneConnecting = true;        // keep the background scans off the radio
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            BikeDevices.mageneConnecting = false;
            if (!root)
                return;
            root.brytonBleBusy = false;
            var r = null;
            try { r = JSON.parse(xhr.responseText); } catch (e) { r = null; }
            if (!r || !r.ok) {
                root.brytonBleStatus = null;
                root.brytonBleStatusFor = "";
                BikeDevices.brytonBleAnswered(false);
                return;
            }
            root.brytonBleStatus = r;
            if (r.rides) root.brytonBleFiles = r.rides;
            BikeDevices.brytonBleAnswered(true);
            root.checkProfileSync();
        };
        xhr.open("POST", "http://127.0.0.1:8766/api/brytonble/device");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ action: "hello", address: addr }));
    }
    // "Pair another device by Bluetooth" -> Bryton Aero 60: find it, remember it, select it.
    function scanBrytonBle() {
        if (root.brytonScanning)
            return;
        root.brytonScanning = true;
        root.mageneMsg = qsTr("Searching for the Bryton…");
        const scan = new XMLHttpRequest();
        scan.onreadystatechange = function() {
            if (scan.readyState !== XMLHttpRequest.DONE)
                return;
            root.brytonScanning = false;
            var dev = null;
            try {
                const r = JSON.parse(scan.responseText);
                if (r && r.ok && r.devices && r.devices.length > 0)
                    dev = r.devices[0];
            } catch (e) { dev = null; }
            if (!dev) {
                root.mageneMsg = qsTr("No Bryton found — turn it on, and turn off your phone's Bluetooth (the Bryton hides while the phone app is connected).");
                return;
            }
            brytonBleMemory.address = dev.address;
            brytonBleMemory.name = dev.name || "AERO60";
            root.mageneMsg = qsTr("Found the Bryton Aero 60");
            root.brytonBleStatusFor = "";
            BikeDevices.brytonBleAnswered(true);
            root._autoBikeKind = "";
            DeviceService.selectBikeComputer("brytonble");
            root.fetchBrytonBleStatus();
        };
        scan.open("GET", "http://127.0.0.1:8766/api/brytonble/devices");
        scan.send();
    }
    // Bryton Sync over Bluetooth: use the list from the card's hello, else read it first.
    function syncBrytonBle(bike) {
        if (bike.files) {
            ActivityService.importFromBrytonBle(bike.address, bike.files);
            return;
        }
        root.bikeSyncMsg = qsTr("Reading rides from the Bryton…");
        root.bikeSyncOk = true;
        BikeDevices.mageneConnecting = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            BikeDevices.mageneConnecting = false;
            var r = {};
            try { r = JSON.parse(xhr.responseText); } catch (e) {}
            if (!r.ok) {
                root.bikeSyncOk = false;
                root.bikeSyncMsg = qsTr("Bryton not found — turn it on and turn off your phone's Bluetooth.");
                BikeDevices.brytonBleAnswered(false);
                return;
            }
            BikeDevices.brytonBleAnswered(true);
            root.bikeSyncMsg = "";
            root.brytonBleFiles = r.files || [];
            ActivityService.importFromBrytonBle(bike.address, r.files || []);
        };
        xhr.open("GET", "http://127.0.0.1:8766/api/brytonble/rides?address=" + encodeURIComponent(bike.address));
        xhr.send();
    }
    // Magene Sync: list the rides over BLE when this session hasn't yet, then import the new ones.
    function syncMagene(bike) {
        if (bike.files) {
            ActivityService.importFromMagene(bike.address, bike.files);
            return;
        }
        root.bikeSyncMsg = qsTr("Reading rides from the Magene…");
        root.bikeSyncOk = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            var r = {};
            try { r = JSON.parse(xhr.responseText); } catch (e) {}
            if (!r.ok) {
                root.bikeSyncOk = false;
                root.bikeSyncMsg = qsTr("Magene not in range — wake it (any button) and retry.");
                root.mageneAnswered(false);
                return;
            }
            root.mageneAnswered(true);
            root.bikeSyncMsg = "";
            root.mageneDevices = [Object.assign({}, bike, { "activityCount": r.files.length, "files": r.files })];
            ActivityService.importFromMagene(bike.address, r.files);
        };
        xhr.open("GET", "http://127.0.0.1:8766/api/magene/rides?address=" + encodeURIComponent(bike.address));
        xhr.send();
    }
    // --- Wahoo ELEMNT over Bluetooth (2026-10-03). Once Sommet has seen the ELEMNT on the cable
    // (the "wahoo" seen flag the Routes and Training pages share), it stays on Home while
    // unplugged and Sync reads its rides over Bluetooth (tools/wahoo_ble_files.py). Same kind
    // "wahoo" as the cable entry, so GPS settings, the icon and the ride history are shared; the
    // cable wins while it's plugged in.
    Settings { id: wahooBleMemory; category: "wahoo"; property bool seen: false }
    readonly property bool wahooOnUsb: mtpBikeComputers.some(b => b.kind === "wahoo")
    onWahooOnUsbChanged: if (wahooOnUsb) {
        // The first time Sommet sees it, its switch in Settings > Devices turns on (2026-10-22).
        if (!wahooBleMemory.seen) BikeDevices.wahooShown = true
        wahooBleMemory.seen = true
    }
    property var wahooBleFiles: null           // its ride list, once read this session
    property bool wahooBleOk: false            // the last Bluetooth read worked
    property bool wahooBleTried: false         // ... and there was one this session
    readonly property var wahooBleDevices: BikeDevices.wahooShown && wahooBleMemory.seen && !wahooOnUsb
        ? [{ "kind": "wahoo", "transport": "ble", "name": qsTr("Wahoo ELEMNT (Bluetooth)"), "address": "ELEMNT",
             "activityCount": wahooBleFiles ? wahooBleFiles.length : -1, "files": wahooBleFiles }] : []
    function syncWahooBle() {
        root.bikeSyncMsg = qsTr("Reading rides from the ELEMNT over Bluetooth…");
        root.bikeSyncOk = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            var r = {};
            try { r = JSON.parse(xhr.responseText); } catch (e) {}
            root.wahooBleTried = true;
            if (!r.ok) {
                root.wahooBleOk = false;
                root.bikeSyncOk = false;
                root.bikeSyncMsg = qsTr("ELEMNT not found — turn it on, and make sure no phone is connected to it.");
                return;
            }
            root.wahooBleOk = true;
            root.bikeSyncMsg = "";
            root.wahooBleFiles = r.files || [];
            ActivityService.importFromWahooBle(r.files || []);
        };
        xhr.open("GET", "http://127.0.0.1:8766/api/wahooble/rides");
        xhr.send();
    }
    // The Magene as the page shows it: only while its switch is on (Settings > Show in the
    // sidebar > Devices, 2026-10-22). mageneDevices keeps what is remembered either way.
    readonly property var mageneShownDevices: BikeDevices.mageneShown ? mageneDevices : []
    // Shared with the Training Program (its "Send to / Create for Magene" menu entries).
    onMageneShownDevicesChanged: BikeDevices.magene = mageneShownDevices.length > 0 ? mageneShownDevices[0] : null
    // The unified list the whole page reads: plugged (MTP) bike computers plus any Magene found
    // over Bluetooth. One "active device across watches and bike computers" (André, 2026-09-04).
    readonly property var bikeComputers: mtpBikeComputers.concat(mageneShownDevices).concat(brytonBleDevices)
                                                         .concat(wahooBleDevices)
    // The remembered Magene only counts as connected while it actually answers (its last
    // connection worked). Asleep/off, it stays selectable but reads "asleep" and isn't counted
    // (André, 2026-09-26: "c406 shows connected and the device is off").
    // Forget one paired device (the strip's "Forget Bluetooth device"): unpair it in BlueZ, and
    // for the Magene also drop what Sommet remembers, so it stops showing as a device.
    function forgetBtDevice(dev) {
        if (!dev) return
        const dropMagene = function () {
            if (dev.kind !== "magene") return
            if (DeviceService.activeBikeKind === "c406") DeviceService.selectBikeComputer("")
            mageneMemory.address = ""; mageneMemory.name = ""
            root.mageneDevices = []
            BikeDevices.mageneAnswered(false)
        }
        if (dev.kind === "wahoo") {
            if (DeviceService.activeBikeKind === "wahoo" && !root.wahooOnUsb) DeviceService.selectBikeComputer("")
            wahooBleMemory.seen = false
            root.wahooBleFiles = null; root.wahooBleOk = false; root.wahooBleTried = false
            forgetDialog.load()
            return
        }
        if (dev.kind === "brytonble") {
            if (DeviceService.activeBikeKind === "brytonble") DeviceService.selectBikeComputer("")
            brytonBleMemory.address = ""; brytonBleMemory.name = ""
            root.brytonBleStatus = null; root.brytonBleStatusFor = ""
            BikeDevices.brytonBleAnswered(false)
            forgetDialog.load()
            return
        }
        if (dev.memoryOnly) { dropMagene(); forgetDialog.load(); return }
        const xhr = new XMLHttpRequest()
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            var r = null
            try { r = JSON.parse(xhr.responseText) } catch (e) { r = null }
            if (r && r.ok) {
                dropMagene()
                // A forgotten watch is no longer looked for when Sommet opens (P5Q, 2026-11-25:
                // the quiet start kept calling it and Pair then asked for nothing) - but only
                // when no other Suunto watch is still paired. Not forgetBle(): its
                // /api/ble/forget unpairs every watch (P5Q Windows, 2026-12-13).
                const othersLeft = forgetDialog.devices.some(d => d.kind === "suunto" && d.address !== dev.address)
                if (dev.kind === "suunto" && !othersLeft) DeviceService.stopLookingForWatch()
            }
            else forgetDialog.msg = (r && r.error) || qsTr("Couldn't forget it")
            forgetDialog.load()
        }
        xhr.open("POST", "http://127.0.0.1:8766/api/bt/forget")
        xhr.setRequestHeader("Content-Type", "application/json")
        xhr.send(JSON.stringify({ address: dev.address }))
    }
    // Reachability lives in BikeDevices (shared with Routes/the planner, kept fresh by its scan).
    function mageneAnswered(ok) { BikeDevices.mageneAnswered(ok) }
    function isReachable(bike) {
        if (bike && bike.kind === "wahoo" && bike.transport === "ble") return root.wahooBleOk
        return BikeDevices.isReachable(bike)
    }
    // The C406 came into range while it's the active device and the card hasn't read it yet.
    Connections {
        target: BikeDevices
        function onMageneReachableChanged() {
            if (BikeDevices.mageneReachable && root.activeBike && root.activeBike.kind === "c406" && !root.mageneStatus)
                root.fetchMageneStatus()
        }
        function onBrytonBleReachableChanged() {
            if (BikeDevices.brytonBleReachable && root.activeBike && root.activeBike.kind === "brytonble" && !root.brytonBleStatus)
                root.fetchBrytonBleStatus()
        }
    }
    readonly property int reachableCount: DeviceService.connectedWatches.length
        + bikeComputers.filter(b => root.isReachable(b)).length + (GarminService.connected ? 1 : 0)
    property string bikeSyncMsg: ""
    property bool bikeSyncOk: false
    // Magene BLE scan state (the button in the experimental section drives these).
    property bool mageneScanning: false
    property string mageneMsg: ""
    // Bumped after every bike sync so anything that reads the (notify-less) sync history - the
    // "Sync rides" enabled state below - re-evaluates immediately, not only on the next poll.
    property int bikeSyncTick: 0

    // How many of the active bike computer's rides a Sync would still pull (0 => up to date).
    readonly property int activeBikeUnsynced: {
        void bikeSyncTick;   // dependency: re-run when a sync finishes
        return root.activeBike
            ? ActivityService.unsyncedBikeCount(root.activeBike.kind === "brytonble" ? "bryton" : root.activeBike.kind,
                                                root.activeBike.files || [])
            : 0;
    }

    // The bike computer that is the active device right now (matching DeviceService.activeBikeKind),
    // or null. The unified device model: one active device across watches and bike computers.
    readonly property var activeBike: {
        for (var i = 0; i < bikeComputers.length; i++)
            if (bikeComputers[i].kind === DeviceService.activeBikeKind)
                return bikeComputers[i];
        return null;
    }

    // Keep the active device sensible as things are plugged/unplugged (André, 2026-09-04):
    // auto-pick the bike computer when nothing else is active and no watch is connected; and if
    // the active bike computer is unplugged, hand the active device back to the watch.
    // The bike computer this page picked by itself (not the user), or "". A watch that answers
    // after that pick takes over (André, 2026-10-30: the Peak was plugged in but the app opened
    // on the asleep Magene, because the Peak answered after the 5 s fallback below).
    property string _autoBikeKind: ""
    function _autoSelectBike(kind) {
        _autoBikeKind = kind
        DeviceService.selectBikeComputer(kind)
    }
    function reconcileActiveDevice() {
        if (DeviceService.bikeActive && !activeBike)
            DeviceService.selectBikeComputer("");
        else if (!DeviceService.bikeActive && !HomeViewModel.connected && !HomeViewModel.garminPicked) {
            // prefer a plugged one over a remembered Magene that may be asleep
            const live = bikeComputers.filter(b => b.kind !== "c406" && b.kind !== "brytonble" && b.transport !== "ble")
            if (live.length > 0) _autoSelectBike(live[0].kind)
            // The remembered Magene is known at once, before the USB list and the watch have
            // answered - picking it straight away beat every plugged device (André, 2026-09-26).
            // Fall back to it only if nothing else has turned up a few seconds later.
            else if (bikeComputers.length > 0 && !GarminService.connected) mageneFallback.restart()
        }
    }
    Timer {
        id: mageneFallback
        interval: 5000
        onTriggered: if (!DeviceService.bikeActive && !HomeViewModel.connected && !GarminService.connected
                         && root.bikeComputers.length > 0)
                         root._autoSelectBike(root.bikeComputers[0].kind)
    }
    onBikeComputersChanged: reconcileActiveDevice()

    function refreshBikeComputers() {
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            try {
                const r = JSON.parse(xhr.responseText);
                root.mtpBikeComputers = (r && r.ok && r.devices) ? r.devices : [];
            } catch (e) {
                root.mtpBikeComputers = [];
            }
        };
        xhr.open("GET", "http://127.0.0.1:8766/api/mtp/devices");
        xhr.send();
    }

    // Bryton Aero 60 identity + firmware + lifetime odometer, read from its on-disk System/*.ini
    // (backend /api/bryton/info -> tools/bryton_info.py). Read-only; shown as a small line on the
    // device card. Fetched whenever a Bryton becomes the active device.
    property var brytonInfo: null
    function fetchBrytonInfo() {
        if (!root.activeBike || root.activeBike.kind !== "bryton") {
            root.brytonInfo = null;
            return;
        }
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            try {
                const r = JSON.parse(xhr.responseText);
                root.brytonInfo = (r && r.ok) ? r : null;
            } catch (e) {
                root.brytonInfo = null;
            }
        };
        xhr.open("GET", "http://127.0.0.1:8766/api/bryton/info");
        xhr.send();
    }

    // Bryton GPS prediction data, System/AssitOff.alp (André, 2026-10-30): what the device holds
    // and until when, and an update from Bryton's daily file (tools/bryton_ee.py).
    property var brytonEe: null
    property bool brytonEeBusy: false
    property string brytonEeMsg: ""
    function fetchBrytonEe() {
        if (!root.activeBike || root.activeBike.kind !== "bryton") {
            root.brytonEe = null;
            return;
        }
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            try {
                const r = JSON.parse(xhr.responseText);
                root.brytonEe = (r && r.ok && r.present && r.readable) ? r : null;
            } catch (e) {
                root.brytonEe = null;
            }
        };
        xhr.open("GET", "http://127.0.0.1:8766/api/bryton/ee");
        xhr.send();
    }
    function updateBrytonEe() {
        root.brytonEeBusy = true;
        root.brytonEeMsg = "";
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            root.brytonEeBusy = false;
            try {
                const r = JSON.parse(xhr.responseText);
                root.brytonEeMsg = r.ok ? (r.wrote ? qsTr("GPS data updated") : (r.note || qsTr("Already up to date")))
                                        : (r.error || qsTr("GPS data update failed"));
            } catch (e) {
                root.brytonEeMsg = qsTr("GPS data update failed");
            }
            root.fetchBrytonEe();
        };
        xhr.open("POST", "http://127.0.0.1:8766/api/bryton/ee/update");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ confirm: true }));
    }

    // Magene C406: battery + firmware for the device card, and the clock/timezone set on connect
    // (backend /api/magene/device action "status" + syncClock -> tools/magene_device.py, one BLE
    // connection). Unlike the Bryton file read this is a Bluetooth connect, and activeBike
    // re-evaluates on every 8 s MTP poll - so fetch only when the active Magene itself changes.
    property var mageneStatus: null
    property string mageneStatusFor: ""
    property bool mageneBusy: false
    onMageneBusyChanged: BikeDevices.mageneConnecting = mageneBusy
    function fetchMageneStatus() {
        if (!root.activeBike || root.activeBike.kind !== "c406") {
            root.mageneStatus = null;
            root.mageneStatusFor = "";
            return;
        }
        const addr = root.activeBike.address;
        if (addr === root.mageneStatusFor || root.mageneBusy)
            return;
        root.mageneStatusFor = addr;
        root.mageneBusy = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            if (!root)          // Home was left while the C406 answered - ignore the late reply
                return;
            root.mageneBusy = false;
            var r = null;
            try { r = JSON.parse(xhr.responseText); } catch (e) { r = null; }
            if (!r || !r.ok) {
                root.mageneStatus = null;
                root.mageneStatusFor = "";      // asleep: try again on the next selection
                root.mageneAnswered(false);
                return;
            }
            root.mageneStatus = r;
            root.mageneAnswered(true);
            // The same connection listed the rides: fill the card + Sync (no second connect).
            if (r.rides && root.mageneDevices.length > 0 && root.mageneDevices[0].address === addr)
                root.mageneDevices = [Object.assign({}, root.mageneDevices[0],
                                                    { "activityCount": r.rides.length, "files": r.rides })];
            root.checkProfileSync();            // now that the profile is known - no extra connect
        };
        // ONE connection for everything the card needs (tools/magene_device.py "hello"): battery,
        // firmware, clock + time zone, profile and the ride list. Each connect shows on the C406
        // as a drop + reconnect, so they're no longer separate (André, 2026-09-25).
        xhr.open("POST", "http://127.0.0.1:8766/api/magene/device");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ action: "hello", address: addr }));
    }
    onActiveBikeChanged: { BikeDevices.edgeMass = !!(root.activeBike && root.activeBike.kind === "edge" && root.activeBike.transport === "mass"); fetchBrytonInfo(); fetchBrytonEe(); root.brytonEeMsg = ""; fetchMageneStatus(); fetchBrytonBleStatus(); checkProfileSync(); }

    // --- Bike computer profile vs intervals.icu (André, 2026-09-25). The first time a Bryton or
    // Magene shows values that differ from intervals.icu, ask ONCE (ProfileSyncPrompt). "Yes" is
    // remembered as "auto": every later connect re-syncs silently (the vendor apps can reset the
    // device's profile) and the manual Sync-profile button hides. "No" = "manual": never asked
    // again, button stays. Stored per device kind in Sommet.conf [bikeProfileSync].
    Settings { id: profileSyncPrefs; category: "bikeProfileSync" }
    property int profileSyncTick: 0          // bumped when a mode changes, for the button binding
    property string profileCheckedFor: ""    // one check per connected device, not per 8 s poll
    function profileApiBase(kind) { return kind === "c406" ? "magene" : kind === "brytonble" ? "brytonble" : kind === "edge" ? "edge500" : "bryton" }
    function profileDeviceName(kind) { return kind === "c406" ? qsTr("Magene") : kind === "edge" ? qsTr("Edge") : qsTr("Bryton") }
    function profileSyncMode(kind) {
        void root.profileSyncTick;
        return profileSyncPrefs.value(kind + "_mode", "");
    }
    function setProfileSyncMode(kind, mode) {
        profileSyncPrefs.setValue(kind + "_mode", mode);
        root.profileSyncTick += 1;
    }
    function checkProfileSync() {
        const bike = root.activeBike;
        if (!bike || (bike.kind !== "bryton" && bike.kind !== "c406" && bike.kind !== "brytonble"
                      && !(bike.kind === "edge" && bike.transport === "mass"))) {
            root.profileCheckedFor = "";
            return;
        }
        if (!ConnectionsService.intervalsIcuConnected)
            return;
        // The Magene's profile comes from the card's one-connection "hello"; wait for it rather
        // than opening a connection of our own (fetchMageneStatus calls back here when it lands).
        if (bike.kind === "c406" && !(root.mageneStatus && root.mageneStatusFor === bike.address
                                      && root.mageneStatus.profile))
            return;
        // Same for the Bluetooth Bryton: its profile comes from the card's hello.
        if (bike.kind === "brytonble" && !(root.brytonBleStatus && root.brytonBleStatusFor === bike.address
                                           && root.brytonBleStatus.profile))
            return;
        const key = bike.kind + "|" + (bike.address || bike.mount || "");
        if (key === root.profileCheckedFor)
            return;
        root.profileCheckedFor = key;
        const mode = root.profileSyncMode(bike.kind);
        if (mode === "manual")
            return;
        const kind = bike.kind;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            var r = {};
            try { r = JSON.parse(xhr.responseText); } catch (e) { return; }
            if (!r.ok || !r.diff || r.diff.length === 0)
                return;
            if (mode === "auto") {
                root.applyIntervalsProfile(kind, r.diff);
            } else {
                profileSyncPrompt.kind = kind;
                profileSyncPrompt.deviceName = root.profileDeviceName(kind);
                profileSyncPrompt.diff = r.diff;
                profileSyncPrompt.open();
            }
        };
        const body = { athlete_id: ConnectionsService.intervalsIcuAthleteId,
                       api_key: ConnectionsService.intervalsIcuApiKey() };
        if (bike.address) body.address = bike.address;
        if (kind === "c406") body.device_profile = root.mageneStatus.profile;
        if (kind === "brytonble") body.device_profile = root.brytonBleStatus.profile;
        xhr.open("POST", "http://127.0.0.1:8766/api/" + root.profileApiBase(kind) + "/profile/compare");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify(body));
    }
    // Write the intervals.icu side of every differing field to the device.
    function applyIntervalsProfile(kind, diff) {
        var fields = {};
        for (var i = 0; i < diff.length; i++)
            fields[diff[i].field] = diff[i].intervals;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            var r = {};
            try { r = JSON.parse(xhr.responseText); } catch (e) {}
            root.bikeSyncOk = !!r.ok;
            if (r.ok && kind === "brytonble" && r.profile && root.brytonBleStatus)
                root.brytonBleStatus = Object.assign({}, root.brytonBleStatus, { profile: r.profile });
            root.bikeSyncMsg = r.ok ? (kind === "edge" ? qsTr("Profile ready. Unplug the Edge to load it.")
                                                       : qsTr("Profile updated from intervals.icu."))
                                    : (r.error || qsTr("Profile update failed."));
        };
        const body = { direction: "to_device", fields: fields };
        if (root.activeBike && root.activeBike.address) body.address = root.activeBike.address;
        xhr.open("POST", "http://127.0.0.1:8766/api/" + root.profileApiBase(kind) + "/profile/apply");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify(body));
    }

    // One name per bike-computer kind, shared by the hero title and the device-switcher chip. The
    // chip used to fall through to "Hammerhead Karoo" for any other kind, so a plugged Bryton
    // showed up as a Karoo (André, 2026-09-25). Unknown kinds show the backend's own name.
    function bikeDisplayName(bike) {
        if (!bike) return "";
        switch (bike.kind) {
        case "edge":   return bike.transport === "mass" && bike.name ? bike.name : qsTr("Garmin Edge");
        case "karoo":  return qsTr("Hammerhead Karoo");
        case "c406":   return qsTr("Magene C406 Pro");
        case "bryton": return qsTr("Bryton Aero 60");
        case "brytonble": return qsTr("Bryton Aero 60 (Bluetooth)");
        case "wahoo":  return bike.name || qsTr("Wahoo ELEMNT");
        default:       return bike.name || bike.kind || "";
        }
    }

    // On-demand Bluetooth scan for a Magene C406 (a ~6s BLE scan; the button below triggers it).
    // Two steps: find the device, then list its rides (both need the BLE radio, so this is not on
    // the 8s poll). A found device is added to mageneDevices, joining the unified switcher/hero.
    function scanMagene() {
        if (root.mageneScanning)
            return;
        root.mageneScanning = true;
        root.mageneMsg = qsTr("Searching…");
        const scan = new XMLHttpRequest();
        scan.onreadystatechange = function() {
            if (scan.readyState !== XMLHttpRequest.DONE)
                return;
            var dev = null;
            try {
                const r = JSON.parse(scan.responseText);
                if (r && r.ok && r.devices && r.devices.length > 0)
                    dev = r.devices[0];
            } catch (e) { dev = null; }
            if (!dev) {
                root.mageneScanning = false;
                // Keep a remembered Magene's card: not advertising right now just means asleep.
                root.mageneMsg = root.mageneDevices.length > 0
                    ? qsTr("Magene not in range — wake it (any button) and retry.")
                    : qsTr("No Magene found — wake it and open its pairing screen.");
                return;
            }
            mageneMemory.address = dev.address;
            mageneMemory.name = dev.name || "Magene C406";
            // Found: remember it and select it. Selecting runs the card's one-connection "hello"
            // (battery, clock, profile, ride list) - no separate ride-list connection here.
            root.mageneScanning = false;
            root.mageneStatusFor = "";
            root.mageneDevices = [{
                "kind": "c406",
                "name": dev.name || "Magene C406",
                "address": dev.address,
                "activityCount": -1,
                "files": null
            }];
            root.mageneMsg = qsTr("Found %1").arg(dev.name || "Magene C406");
            root._autoBikeKind = "";
            DeviceService.selectBikeComputer("c406");
            root.fetchMageneStatus();
        };
        scan.open("GET", "http://127.0.0.1:8766/api/magene/devices");
        scan.send();
    }

    Timer {   // only while Home is on screen: the page stays built when another page is shown
        interval: 8000; running: root.visible; repeat: true
        onTriggered: root.refreshBikeComputers()
    }

    Connections {
        target: ActivityService
        function onBikeImportFinished(added, skipped) {
            if (added > 0)
                root.bikeSyncMsg = skipped > 0
                    ? qsTr("Imported %1 new · %2 already in your library.").arg(added).arg(skipped)
                    : qsTr("Imported %1 new ride(s).").arg(added);
            else
                root.bikeSyncMsg = qsTr("No new rides — all already in your library.");
            root.bikeSyncOk = true;
            root.bikeSyncTick += 1;   // re-evaluate the "Sync rides" enabled state now
        }
        function onBikeImportError(e) {
            root.bikeSyncMsg = e;
            root.bikeSyncOk = false;
        }
    }

    // One tappable pill for the unified device switcher (watches + bike computers).
    component DeviceChip: Rectangle {
        property string label: ""
        property bool active: false
        signal picked()
        radius: height / 2
        implicitHeight: _chipLabel.implicitHeight + 12
        implicitWidth: _chipLabel.implicitWidth + 24
        color: active ? Qt.alpha(Theme.primary, 0.13) : "transparent"
        border.width: 1
        border.color: active ? Theme.primary : Qt.alpha(Theme.mutedText, 0.4)
        Text {
            id: _chipLabel
            anchors.centerIn: parent
            text: parent.label
            color: parent.active ? Theme.text : Theme.mutedText
            font.pixelSize: Theme.fontSizeBody
            font.bold: parent.active
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: parent.picked()
        }
    }

    // Keep the multi-watch picker current: the heartbeat re-reads /api/device every ~10s, so
    // piggyback a cheap re-enumerate on it - plugging or unplugging a second watch while the
    // Home page is open then updates the picker without needing to leave and come back.
    Connections {
        target: DeviceService
        function onDeviceInfoChanged() { DeviceService.refreshDevices(); }
    }

    // Real, 2026-08-08 ("Yes I want to implement it both to desktop and android version").
    // isKailash only becomes true once DeviceService.refresh() (fired above) has actually
    // identified the connected watch, so this can't just be another Component.onCompleted
    // call the way ActivityService.refresh() is - it has to react to isKailash itself
    // becoming true, including on a later reconnect after the page was already loaded.
    // Real, 2026-08-09 ("Implement home city name" not showing up promptly) - the backend
    // serializes every real watch request through one lock (server.py's own WATCH_LOCK),
    // and refreshTrackLog() is a real ~1.3MB flash read (its own doc comment already calls
    // out as slow) - firing it alongside the fast history/settings requests risked queuing
    // the city-name lookup's own settings fetch behind it for a long time, not broken, just
    // stuck waiting. Fast requests (history, settings) now go first; the slow TrackLog read
    // goes last so it can't block anything else from completing promptly.
    Connections {
        target: HomeViewModel
        // A watch answered while a bike computer we picked by ourselves is active: the watch wins.
        // A bike computer the user picked stays.
        function onConnectedChanged() {
            if (HomeViewModel.connected && DeviceService.bikeActive
                    && DeviceService.activeBikeKind === root._autoBikeKind) {
                root._autoBikeKind = ""
                DeviceService.selectBikeComputer("")
            }
        }
    }

    readonly property string kailashKey: HomeViewModel.isKailash ? (DeviceService.serial || "Kailash") : ""
    onKailashKeyChanged: {
        KailashService.resetWatch()
        if (kailashKey) {
            KailashService.refreshHistory()
            SettingsWriteService.device = "kailash"
            SettingsWriteService.refresh()
            // Give the short USB sync a chance to queue before the long TrackLog read.
            if (KailashSync.enabled) delayedTrack.restart()
            else KailashService.refreshTrackLog()
        } else delayedTrack.stop()
    }
    Timer {
        id: delayedTrack
        interval: 1500
        onTriggered: if (root.kailashKey) KailashService.refreshTrackLog()
    }

    readonly property var kailashPins: KailashSync.enabled && KailashSync.places.length
        ? KailashSync.places : KailashService.visitedPlaces

    // Real, 2026-08-09 ("I believe you put a POI icon for home, name home and identify the
    // city by coordinates"). SettingsWriteService.settings is a flat list of every curated
    // setting for whichever device is connected - picks out home_latitude/home_longitude
    // specifically (see AmbitSettingsReader.ts's own field comment / the
    // sommet_kailash_home_location_field memory for why those two exist at all) and
    // hands them to KailashService.refreshHomeLocation() for the actual reverse-geocode.
    Connections {
        target: SettingsWriteService
        function onSettingsChanged() {
            if (!HomeViewModel.isKailash) return;
            let lat = null, lon = null;
            for (const row of SettingsWriteService.settings) {
                if (row.key === "home_latitude") lat = row.value;
                else if (row.key === "home_longitude") lon = row.value;
            }
            if (lat !== null && lon !== null
                && (!KailashService.hasHomeLocation || lat !== KailashService.homeLatitude || lon !== KailashService.homeLongitude)) {
                KailashService.refreshHomeLocation(lat, lon);
            }
        }
    }

    Column {
        id: column
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingLarge
        // 2026-08-11 designer pass (André: "act like a designer, audit this home page").
        // The fixed 480px column left more than half of a 1200px window blank - a hero
        // page on a desktop earns its width. First cut went to 940 and André's verdict
        // was "too noisy"; 800 keeps the two-column row and the breathing room without
        // the sprawl. Floored so a small window still gets the old single-column look.
        width: Math.max(480, Math.min(parent.width - Theme.spacingLarge * 2, 800))
        spacing: Theme.spacingMedium
        // Weather and This-year sit side by side only when both get a card of honest
        // width; below that they stack, and nothing else changes.
        readonly property bool twoColumn: width >= 760

        // A newer Sommet on GitHub (André, 2026-11-03, 🟣124); × hides it until the next one.
        UpdateNotice {
            width: parent.width
        }

        // Gear maintenance summary — only when something needs attention; clicks through to Gear.
        Rectangle {
            id: gearAlert
            width: parent.width
            visible: GearService.dueCount > 0 || GearService.soonCount > 0
            height: visible ? gearAlertRow.implicitHeight + 2 * Theme.spacingMedium : 0
            radius: Theme.radiusCard
            readonly property bool anyDue: GearService.dueCount > 0
            readonly property color accent: anyDue ? Theme.error : Theme.warning
            color: Qt.rgba(accent.r, accent.g, accent.b, 0.10)
            border.color: accent
            border.width: 1

            RowLayout {
                id: gearAlertRow
                anchors.fill: parent
                anchors.margins: Theme.spacingMedium
                spacing: Theme.spacingSmall
                Text {
                    text: Icons.warningAmber
                    font.family: Icons.fontFamily
                    font.pixelSize: 18
                    color: gearAlert.accent
                }
                Text {
                    Layout.fillWidth: true
                    color: Theme.text
                    font.pixelSize: Theme.fontSizeBody
                    text: GearService.dueCount > 0
                          ? qsTr("%n gear service(s) due", "", GearService.dueCount)
                          : qsTr("%n gear service(s) due soon", "", GearService.soonCount)
                }
                Text { text: Icons.chevronRight; font.family: Icons.fontFamily; color: Theme.mutedText }
            }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: NavBus.navigate("gear") }
        }

        // Testing mode is deliberately loud: a sample watch that looks like a real one is
        // only useful if it can never be mistaken for one.
        Rectangle {
            width: parent.width
            visible: DeviceService.demoMode
            height: visible ? demoText.implicitHeight + Theme.spacingMedium : 0
            radius: Theme.radiusCard
            color: Theme.card
            border.width: 1
            border.color: Theme.primary
            Text {
                id: demoText
                anchors.centerIn: parent
                width: parent.width - Theme.spacingMedium * 2
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("Testing mode - this is a sample watch, not a real one. " +
                            "Turn it off in Settings.")
                color: Theme.primary
                font.pixelSize: Theme.fontSizeBody
            }
        }

        // --- Device hero card: the watch is the hero, only one, per the spec. Real,
        // 2026-08-08 ("home page: instead of ambit it detects an etrex... firmware version,
        // hwid etc like on the android version") - device-aware: Ambit and Garmin are
        // genuinely different device mechanisms (see GarminService's own header comment),
        // so this shows whichever one HomeViewModel.isGarmin/isAmbit says is actually
        // connected, not a merged view. Battery has no Garmin equivalent here (a mounted
        // mass-storage filesystem doesn't expose it), so it's simply not shown for Garmin,
        // not shown as "Not available yet" - that phrasing is for a real Ambit3 field this
        // project hasn't wired up yet, not a field that doesn't exist for this device type. ---
        Card {
            width: parent.width

            Column {
                width: parent.width
                // Small on purpose, paired with the info grid's Large rowSpacing below -
                // André, 2026-08-11: "do the same vertical space on the 3 columns of text".
                // Measured on screen: the 64px device icon overhangs the header text, so
                // header-to-row-1 read as ~35px while row-1-to-row-2 was ~19px. 8 here plus
                // 24 there makes both text gaps ~27px - equal to the eye, which is what was
                // asked; the token pair is what the theme offers closest to that.
                spacing: Theme.spacingSmall

                Row {
                    width: parent.width
                    spacing: Theme.spacingMedium
                    // Real, 2026-08-13 (André: "when no watch was unplugged it said 'ambit
                    // 3 peak'... so maybe we have to redo that UI"). deviceDisplayName's own
                    // static fallback (see HomeViewModel.qml) meant this card kept showing a
                    // specific model name/icon/status dot for a watch that was never plugged
                    // in - genuinely misleading, not just an aesthetic gap. Hidden entirely
                    // once nothing is connected; the emptyState Column below takes its place.
                    // Also hidden when a bike computer is the active device (its hero shows instead).
                    visible: (HomeViewModel.connected || HomeViewModel.isGarmin)
                             && !DeviceService.bikeActive

                    // Standing in for the real Ambit3 Peak Sapphire product photo the spec
                    // asks for (from Suunto's own Android app resources) - not pulled in
                    // yet on purpose: those images are proprietary Suunto assets
                    // (assets/ is gitignored for exactly this reason project-wide), so
                    // using one here needs a real licensing check first, the same care
                    // already applied to not reusing SuuntoLink's own icon for this app's
                    // icon. A real product photo replaces this once that's settled.
                    // Converged onto Theme.cardNested (2026-08-25 coherence pass) - same
                    // recessed-icon-square family as every other flat grey tile now.
                    Rectangle {
                        width: 64
                        height: 64
                        radius: Theme.radiusSmall
                        color: Theme.cardNested
                        Icon {
                            visible: !HomeViewModel.isGarmin
                            anchors.centerIn: parent
                            glyph: Icons.watch
                            size: 32
                        }
                        EtrexIcon {
                            visible: HomeViewModel.isGarmin
                            anchors.centerIn: parent
                            size: 32
                        }
                    }

                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2

                        Text {
                            text: HomeViewModel.isGarmin
                                ? (GarminService.model || qsTr("Garmin eTrex"))
                                : HomeViewModel.deviceDisplayName
                            font.pixelSize: Theme.fontSizeTitle
                            font.bold: true
                            color: Theme.text
                        }
                        // One status tag for the app (desktop picks #6).
                        StatusChip {
                            text: HomeViewModel.isGarmin
                                ? qsTr("Connected")
                                : HomeViewModel.connectionStatusText
                            tone: HomeViewModel.isGarmin || HomeViewModel.connected ? "success"
                                : DeviceService.loading ? "neutral" : "error"
                        }
                    }
                }

                // --- Empty state, real 2026-08-13 (André, same request as the visible fix
                // above): no fake watch name/icon/data when nothing is actually connected -
                // copy only, no button (the existing Bluetooth-connect row right below
                // already covers that when Experimental Features is on; this text just says
                // where to look). Mirrors anyDevice's own house rule elsewhere on this page
                // ("pages that cannot function without a device are hidden, not shown
                // empty") applied to this card instead of a whole page. ---
                Column {
                    width: parent.width
                    spacing: Theme.spacingMedium
                    // When a bike computer (Edge/Karoo) is plugged but no watch, the bike-computer
                    // hero below takes this card's place (André, 2026-09-04).
                    visible: !HomeViewModel.connected && !HomeViewModel.isGarmin
                             && !DeviceService.demoMode && root.bikeComputers.length === 0

                    Row {
                        width: parent.width
                        spacing: Theme.spacingMedium

                        Rectangle {
                            width: 64
                            height: 64
                            radius: Theme.radiusSmall
                            color: Theme.cardNested
                            Icon {
                                anchors.centerIn: parent
                                glyph: Icons.watch
                                size: 32
                                color: Theme.mutedText
                            }
                        }

                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text {
                                // A watch paired before is looked for from launch (André,
                                // 2026-11-21: say so at once, not "No watch connected").
                                text: DeviceService.bleAutoSearching
                                      ? qsTr("Looking for your watch over Bluetooth…")
                                      : qsTr("No watch connected")
                                font.pixelSize: Theme.fontSizeTitle
                                font.bold: true
                                color: Theme.text
                            }
                            Text {
                                text: DeviceService.bleAutoSearching
                                    ? qsTr("It links by itself when it is near. The cable works too.")
                                    : DeviceService.bleExperimentEnabled
                                    ? qsTr("Plug it in via USB, or search for your adventure " +
                                           "buddy over Bluetooth below.")
                                    : qsTr("Plug it in via USB to get started.")
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeBody
                            }
                        }
                    }
                }

                // Bike computer as the hero - shown whenever a bike computer is the ACTIVE device
                // (André, 2026-09-04: one active device across watches and bike computers). Shows
                // the device and syncs its rides; the watch hero above hides while this is active.
                Column {
                    width: parent.width
                    spacing: Theme.spacingMedium
                    visible: DeviceService.bikeActive && root.activeBike !== null
                    Row {
                        width: parent.width
                        spacing: Theme.spacingMedium
                        Rectangle {
                            width: 64; height: 64; radius: Theme.radiusSmall
                            color: Theme.cardNested
                            BikeComputerIcon {
                                anchors.centerIn: parent
                                size: 34; color: Theme.primary
                                kind: root.activeBike ? root.activeBike.kind : "edge"
                            }
                        }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text {
                                text: root.bikeDisplayName(root.activeBike)
                                font.pixelSize: Theme.fontSizeTitle; font.bold: true
                                color: Theme.text
                            }
                            Text {
                                // "51 rides, N new" - N is how many the device holds that aren't
                                // yet in the sync history (what a Sync would pull). 0 -> just the
                                // total. The real added/duplicate split is reported by Sync itself.
                                text: {
                                    if (!root.activeBike)
                                        return "";
                                    if (root.activeBike.kind === "brytonble" && (root.brytonBleBusy || !root.brytonBleStatus))
                                        return root.brytonBleBusy ? qsTr("Bluetooth · connecting…")
                                             : qsTr("Bluetooth · not found — turn it on and turn off your phone's Bluetooth");
                                    // Over Bluetooth the Aero 60 only lists rides the phone hasn't synced.
                                    if (root.activeBike.kind === "brytonble" && root.activeBike.activityCount === 0)
                                        return qsTr("Bluetooth · no rides waiting (the phone app already has them)");
                                    var total = root.activeBike.activityCount;
                                    // A remembered Magene before its first Sync this session.
                                    if (total < 0)
                                        return root.mageneBusy ? qsTr("Bluetooth · connecting…")
                                             : qsTr("Bluetooth · asleep or out of range — wake it (any button), then Sync rides");
                                    // "new" now means genuinely-new: unsyncedBikeCount matches each
                                    // device file's timestamp against the whole library, so rides
                                    // already imported (e.g. via intervals.icu) aren't counted
                                    // (André, 2026-09-20: "66 new when all rides are on intervals").
                                    return root.activeBikeUnsynced > 0
                                        ? qsTr("%1 rides · %2 new").arg(total).arg(root.activeBikeUnsynced)
                                        : qsTr("%1 rides · all in your library").arg(total);
                                }
                                color: Theme.mutedText; font.pixelSize: Theme.fontSizeBody
                            }
                            Text {
                                // Bryton only: identity + firmware + lifetime odometer, read from
                                // the device's own System/*.ini (root.fetchBrytonInfo). e.g.
                                // "Aero 60 · OS R035 · 12,345 km".
                                visible: root.brytonInfo !== null
                                text: {
                                    if (!root.brytonInfo) return "";
                                    var parts = [];
                                    if (root.brytonInfo.model) parts.push(root.brytonInfo.model);
                                    if (root.brytonInfo.osVersion) parts.push("OS " + root.brytonInfo.osVersion);
                                    if (typeof root.brytonInfo.odometerKm === "number")
                                        parts.push(Math.round(root.brytonInfo.odometerKm).toLocaleString(Qt.locale(), "f", 0) + " km");
                                    return parts.join(" · ");
                                }
                                color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                            }
                            Text {
                                // Bryton only: how long its GPS prediction data lasts (fast fixes).
                                visible: root.brytonEe !== null || root.brytonEeMsg.length > 0
                                text: {
                                    if (root.brytonEeMsg.length > 0) return root.brytonEeMsg;
                                    const e = root.brytonEe;
                                    if (!e || !e.last) return "";
                                    const day = Qt.formatDate(new Date(e.last + "T12:00:00"), "d MMM");
                                    return e.expired ? qsTr("GPS data out of date since %1").arg(day)
                                                     : qsTr("GPS data good until %1").arg(day);
                                }
                                color: root.brytonEe && root.brytonEe.expired && root.brytonEeMsg.length === 0
                                       ? Theme.warning : Theme.mutedText
                                font.pixelSize: Theme.fontSizeCaption
                            }
                            Text {
                                // Bryton over Bluetooth: battery + profile from its one-connection hello.
                                visible: root.activeBike !== null && root.activeBike.kind === "brytonble"
                                         && root.brytonBleStatus !== null
                                text: {
                                    const st = root.brytonBleStatus;
                                    if (!st) return "";
                                    var parts = [];
                                    if (st.charging) parts.push(qsTr("Charging"));
                                    else if (typeof st.batteryBars === "number")
                                        parts.push(qsTr("Battery %1/%2").arg(st.batteryBars).arg(st.batteryOf || 4));
                                    const p = st.profile || {};
                                    if (p.ftp) parts.push(qsTr("FTP %1 W").arg(p.ftp));
                                    if (p.lthr) parts.push(qsTr("LTHR %1").arg(p.lthr));
                                    if (p.max_hr) parts.push(qsTr("Max HR %1").arg(p.max_hr));
                                    if (p.weight) parts.push(qsTr("%1 kg").arg(p.weight));
                                    return parts.join(" · ");
                                }
                                color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                            }
                            Text {
                                // Magene only: battery + firmware from the one-connection status
                                // read (root.fetchMageneStatus), e.g. "Battery 94 % · Firmware 0.411".
                                visible: root.activeBike !== null && root.activeBike.kind === "c406"
                                         && (root.mageneStatus !== null || root.mageneBusy)
                                text: {
                                    if (!root.mageneStatus) return qsTr("Reading the C406…");
                                    var parts = [];
                                    if (typeof root.mageneStatus.batteryPercent === "number")
                                        parts.push(qsTr("Battery %1 %").arg(root.mageneStatus.batteryPercent));
                                    var info = root.mageneStatus.info || {};
                                    if (info.firmware) parts.push(qsTr("Firmware %1").arg(info.firmware));
                                    return parts.join(" · ");
                                }
                                color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                            }
                            Text {
                                // The device's own manual, like the watch card's "View guide (EN)"
                                // (André, 2026-11-05). Magene's guide holds every language.
                                readonly property bool isBryton: root.activeBike !== null
                                    && (root.activeBike.kind === "bryton" || root.activeBike.kind === "brytonble")
                                readonly property bool isMagene: root.activeBike !== null && root.activeBike.kind === "c406"
                                visible: isBryton || isMagene
                                text: isMagene ? qsTr("View guide") : qsTr("View guide (EN)")
                                color: Theme.primary
                                font.pixelSize: Theme.fontSizeCaption
                                font.underline: true
                                TapHandler {
                                    onTapped: Qt.openUrlExternally(parent.isMagene ? HomeViewModel.mageneManualUrl
                                                                                   : HomeViewModel.brytonManualUrl)
                                }
                            }
                        }
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedButton {
                            // Bryton: newer GPS prediction data exists (a fresh update lasts 13 whole
                            // days, so once it's a day old it can be topped up).
                            visible: root.activeBike !== null && root.activeBike.kind === "bryton"
                                     && root.brytonEe !== null && (root.brytonEe.expired || root.brytonEe.daysLeft < 13)
                            enabled: !root.brytonEeBusy
                            busy: root.brytonEeBusy
                            text: qsTr("Update GPS data")
                            onClicked: root.updateBrytonEe()
                        }
                        RoundedButton {
                            // Greyed out when there's nothing new to pull (André, 2026-09-12):
                            // the sync history already covers every ride on the device.
                            // A Magene whose ride list isn't known yet (asleep when selected) can still
                            // Sync: it reads the list first (syncMagene).
                            readonly property bool listUnknown: root.activeBike !== null
                                && (root.activeBike.kind === "c406" || root.activeBike.kind === "brytonble"
                                    || root.activeBike.transport === "ble")
                                && !root.activeBike.files
                            enabled: !ActivityService.loading && (root.activeBikeUnsynced > 0 || listUnknown)
                            busy: ActivityService.loading
                            text: root.activeBikeUnsynced > 0 || listUnknown ? qsTr("Sync rides")
                                                                             : qsTr("Up to date")
                            onClicked: {
                                root.bikeSyncMsg = "";
                                // Route by transport: the Magene pulls over BLE (needs its address
                                // + the ride list); Edge/Karoo pull over MTP. Both land in the same
                                // library via the shared bikeImportFinished/Error signals.
                                if (root.activeBike && root.activeBike.kind === "c406")
                                    root.syncMagene(root.activeBike);
                                else if (root.activeBike && root.activeBike.kind === "brytonble")
                                    root.syncBrytonBle(root.activeBike);
                                else if (root.activeBike && root.activeBike.kind === "wahoo"
                                         && root.activeBike.transport === "ble")
                                    root.syncWahooBle();
                                else
                                    ActivityService.importFromBikeComputers();
                            }
                        }
                        // Profile, data screens, device settings and altitude calibration live
                        // on the GPS settings page, workouts in the Training Program - both in the
                        // nav while this bike computer is selected (André, 2026-09-25: Home keeps
                        // only Sync rides, like the watch).
                        StatusNote {
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.min(implicitWidth, 420)
                            text: root.bikeSyncMsg
                            // Progress lines ("Reading rides from the Magene…") end in "…";
                            // results never do.
                            tone: root.bikeSyncMsg.endsWith("…") ? "working"
                                : root.bikeSyncOk ? "success" : "error"
                        }
                    }
                }

                // --- Bluetooth devices (Linux/BlueZ only, Experimental-only - real decision,
                // 2026-08-11: a live session that same night hit real BlueZ reliability trouble
                // and a route-write bug (both since fixed - HANDOFF.md Milestone 7 items 16-19),
                // so this stays behind Settings' "Experimental Features" toggle, off by default.
                // macOS/Windows BLE were dropped from scope the same night, not deferred.
                //
                // ONE "Pair over Bluetooth" button, not one per device (André, 2026-09-24: "can't
                // we put just pair and it searches for suunto or magene?"). It opens a small menu
                // rather than searching both at once ON PURPOSE: the two flows share nothing at
                // the BLE layer - the Suunto watch needs a bonded LE-Legacy passkey handshake run
                // by ble_server.py (which owns the BlueZ adapter through its own agent), while the
                // Magene is a plain unbonded bleak scan+connect. Kicking both off together would
                // put two stacks on the same adapter at once, exactly the kind of contention that
                // caused the trouble above. The menu lets André pick, and only one runs.
                //
                // "Forget Bluetooth device" (in the device strip) lists every paired Suunto watch
                // AND Magene - the C406 does bond (2026-09-24: it stays on its pair screen
                // otherwise), so forgetting it is real: it goes back to its pair screen. ---
                Column {
                    width: parent.width
                    spacing: Theme.spacingSmall
                    // Pair over Bluetooth stays whatever device is selected - it's also how the
                    // Magene is found, even with the Bryton selected (André, 2026-09-25: "I don't
                    // have the pair button"). Forget-watch hides for bike computers (its own
                    // visible rule below: "that is ambit stuff").
                    visible: (DeviceService.bleExperimentEnabled || BikeDevices.mageneShown
                              || BikeDevices.brytonBleShown) && !HomeViewModel.isGarmin
                             && !DeviceService.demoMode

                    // The Pair / Forget buttons moved to the device strip below the card (André,
                    // 2026-09-26: "Pair over Bluetooth" on a device's card read as "pair THIS
                    // device"). The pair dialog + status lines stay here.

                    // Behind the single Pair button: a centered dialog on the dimmed page, like the
                    // app's other pop-ups (André, 2026-09-25), one choice per wireless device kind.
                    ThemedDialog {
                        id: pairDialog
                        title: qsTr("Pair another device by Bluetooth")
                        standardButtons: Dialog.Cancel
                        width: 420
                        // With one kind switched on there is nothing to choose: the Pair button
                        // starts that pairing directly and this list is not shown (André,
                        // 2026-11-23: "aren't we overcomplicating?"). An entry that cannot start
                        // now (a watch already connected) still opens the list, which says why.
                        function start(kind) {
                            if (kind === "watch") DeviceService.connectBle(false);
                            else if (kind === "brytonble") root.scanBrytonBle();
                            else root.scanMagene();
                        }
                        function startOrChoose() {
                            if (choices.length === 1 && choices[0].enabled) start(choices[0].kind);
                            else open();
                        }
                        // Only what is switched on: the watch with Experimental features >
                        // Bluetooth, each bike computer with its own switch (2026-10-22).
                        readonly property var choices: [
                                    { kind: "watch", label: qsTr("Suunto watch"),
                                      hint: DeviceService.bleHandshakeDone
                                            ? qsTr("A watch is already connected by Bluetooth")
                                            // Linux: Sommet's own box asks for the code (no
                                            // password since 2026-11-25, watch-protocol/09).
                                            // A Kailash has no "Sync now": it pairs from
                                            // CONNECTIVITY (its user guide, 3.17.1) and then
                                            // calls by itself (André, 2026-11-27). Which watch
                                            // comes is not known before it pairs, so both.
                                            : Qt.platform.os === "linux"
                                              ? qsTr("Start “Pair with app” or “Sync now” on the watch. The first time, type the code it shows into Sommet. A Kailash pairs from Options › CONNECTIVITY › “Pair MobileApp?”, then connects by itself")
                                              // Windows' own pop-up asks for the code (André,
                                              // 2026-11-21: the way pairing works there).
                                              : Qt.platform.os === "windows"
                                                ? qsTr("Start “Pair with app” or “Sync now” on the watch. The first time, type the code it shows in the Windows pop-up. A Kailash pairs from Options › CONNECTIVITY › “Pair MobileApp?”, then connects by itself")
                                                : qsTr("Start “Pair with app” or “Sync now” on the watch. A Kailash pairs from Options › CONNECTIVITY › “Pair MobileApp?”, then connects by itself"),
                                      // Only blocked while a watch is ALREADY connected over
                                      // Bluetooth - a watch on USB doesn't stop pairing one (André,
                                      // 2026-09-26: "greyed out even if the watch is in pair mode").
                                      enabled: !DeviceService.bleHandshakeDone },
                                    { kind: "c406", label: qsTr("Magene C406"),
                                      hint: qsTr("Wake the C406 (any button) and keep it close"),
                                      enabled: !root.mageneScanning },
                                    { kind: "brytonble", label: qsTr("Bryton Aero 60"),
                                      hint: qsTr("Turn it on, and turn off your phone's Bluetooth"),
                                      enabled: !root.brytonScanning }
                                ].filter(c => c.kind === "watch" ? DeviceService.bleExperimentEnabled
                                            : c.kind === "c406" ? BikeDevices.mageneShown
                                            : BikeDevices.brytonBleShown)
                        contentItem: Column {
                            spacing: Theme.spacingSmall
                            Repeater {
                                model: pairDialog.choices
                                delegate: Rectangle {
                                    required property var modelData
                                    width: 388; height: Math.max(64, choiceRow.implicitHeight + Theme.spacingMedium)
                                    radius: Theme.radiusSmall
                                    color: choiceHover.hovered && modelData.enabled ? Theme.cardNested : "transparent"
                                    border.width: 1; border.color: Theme.border
                                    opacity: modelData.enabled ? 1 : 0.45
                                    Row {
                                        id: choiceRow
                                        anchors.verticalCenter: parent.verticalCenter
                                        x: Theme.spacingMedium
                                        spacing: Theme.spacingMedium
                                        Item {
                                            width: 32; height: 32
                                            anchors.verticalCenter: parent.verticalCenter
                                            Icon { anchors.centerIn: parent; visible: modelData.kind === "watch"
                                                   glyph: Icons.watch; size: 28; color: Theme.text }
                                            BikeComputerIcon { anchors.centerIn: parent; visible: modelData.kind !== "watch"
                                                               kind: modelData.kind; size: 30 }
                                        }
                                        Column {
                                            anchors.verticalCenter: parent.verticalCenter
                                            Text { text: modelData.label; color: Theme.text
                                                   font.pixelSize: Theme.fontSizeBody; font.bold: true }
                                            // Wraps: the Linux and Windows hints are two lines.
                                            Text { text: modelData.hint; color: Theme.mutedText
                                                   width: 388 - Theme.spacingMedium * 3 - 32
                                                   wrapMode: Text.WordWrap
                                                   font.pixelSize: Theme.fontSizeCaption }
                                        }
                                    }
                                    HoverHandler { id: choiceHover; cursorShape: Qt.PointingHandCursor }
                                    TapHandler {
                                        enabled: modelData.enabled
                                        // Takes the tap for itself. With the default policy the
                                        // same tap also reached the Last Activity card lying
                                        // under the dialog, which opens Activities (André,
                                        // 2026-11-21: "when I clicked pair, it went to activities").
                                        gesturePolicy: TapHandler.ReleaseWithinBounds
                                        onTapped: {
                                            pairDialog.close();
                                            pairDialog.start(modelData.kind);
                                        }
                                    }
                                }
                            }
                        }
                    }

                    ProfileSyncPrompt {
                        id: profileSyncPrompt
                        property string kind: ""
                        onAnswered: function(always) {
                            root.setProfileSyncMode(kind, always ? "auto" : "manual");
                            if (always)
                                root.applyIntervalsProfile(kind, diff);
                        }
                    }

                    // Shared status line for both flows (only one runs at a time).
                    Text {
                        visible: DeviceService.bleAttempting && !DeviceService.bleSubscribed
                        // Linux: no password step any more (André, 2026-11-25: "linking a watch
                        // should never affect the system"); Sommet's own box asks for the code.
                        // The Kailash sentence: see the pair dialog's hint above.
                        text: Qt.platform.os === "linux"
                              ? qsTr("Choose “Pair with app” (first time) or “Sync now” on the " +
                                     "watch now. Its offer is short: if nothing happens, choose " +
                                     "it again. The first time, Sommet asks for the code the " +
                                     "watch shows. A Kailash pairs from Options › CONNECTIVITY › " +
                                     "“Pair MobileApp?”; once paired it connects by itself, " +
                                     "which can take a while")
                              : Qt.platform.os === "windows"
                                ? qsTr("Choose “Pair with app” (first time) or “Sync now” on the " +
                                       "watch now — its window is short. The first time, " +
                                       "Windows shows a pop-up: type the code the watch shows there. " +
                                       "A Kailash pairs from Options › CONNECTIVITY › “Pair MobileApp?”; " +
                                       "once paired it connects by itself, which can take a while")
                                : qsTr("Choose “Pair with app” (first time) or “Sync now” on the " +
                                       "watch now — its window is short. A Kailash pairs from " +
                                       "Options › CONNECTIVITY › “Pair MobileApp?”; once paired it " +
                                       "connects by itself, which can take a while")
                        wrapMode: Text.WordWrap
                        width: parent.width
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }
                    Text {
                        visible: root.mageneScanning
                        text: qsTr("Wake the C406 and open its pairing screen — its window is short")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }
                    Text {
                        visible: !DeviceService.bleAttempting && !root.mageneScanning && !root.brytonScanning
                                 && root.mageneMsg.length > 0
                        text: root.mageneMsg
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }
                    Text {
                        visible: DeviceService.bleError.length > 0
                        text: DeviceService.bleError
                        color: Theme.error
                        font.pixelSize: Theme.fontSizeLabel
                    }
                    // Linux: after a pairing, Sommet writes this computer's identity into the
                    // watch's pairing record (tools/ble_bond_fix.py). Until that has worked the
                    // watch can refuse this computer after its link drops; Sommet tries again
                    // on the next link, and over the cable when the watch is plugged in
                    // ("failed"). A watch whose settings have no pairing list gets nothing
                    // written ("unsupported"); a pairing that holds no key
                    // can only be made again ("no_key"). While another watch is on the cable
                    // no try can start ("cable", watch-protocol 12).
                    Text {
                        visible: DeviceService.blePairingFixNotice.length > 0
                        text: DeviceService.blePairingFixNotice === "cable"
                              ? qsTr("Unplug the watch that is on the cable. Sommet can only " +
                                     "finish pairing this watch while no watch is on the " +
                                     "cable, and until then it may not reconnect after it " +
                                     "sleeps.")
                              : DeviceService.blePairingFixNotice === "unsupported"
                              ? qsTr("Sommet can't finish pairing this watch model by itself " +
                                     "yet, so it may not reconnect to this computer after it " +
                                     "sleeps. To keep it paired, turn on Settings → Keep " +
                                     "Bluetooth privacy on, then pair it again.")
                              : DeviceService.blePairingFixNotice === "no_key"
                                ? qsTr("The watch's pairing with this computer is incomplete. " +
                                       "Press Forget, then pair the watch again.")
                                : qsTr("The watch may not reconnect to this computer by itself. " +
                                       "Plug it in by cable and Sommet will finish setting it up.")
                        wrapMode: Text.WordWrap
                        width: parent.width
                        color: Theme.warning
                        font.pixelSize: Theme.fontSizeLabel
                    }
                }

                // --- Ambit3 info grid - real, 2026-08-11 ("move clock up, and put the
                // manual next to hardware", then "reduce spacing between the column of
                // battery and firmware, allowing GPS orbit to stay in a column next to
                // clock"; finally "text disaligned, please align it"). ONE GridLayout for
                // both rows, not the two separate ones an earlier iteration used: separate
                // grids each computed their own column widths, so Battery/Firmware sat at
                // different x than Serial number/Hardware right below them and the card
                // read as scattered. A single grid lines the columns up by construction;
                // the tight Theme.spacingSmall (needed to fit 4 columns) applies to both
                // rows, which costs the second row nothing - it has a column to spare. ---
                GridLayout {
                    width: parent.width
                    // 2026-08-13: hidden entirely while disconnected, alongside the name/
                    // icon row above - same call as that row's own comment. Also hidden while a
                    // bike computer is the selected device, or a plugged-in watch's battery/
                    // firmware showed under the Bryton (André, 2026-09-25).
                    visible: !HomeViewModel.isGarmin && HomeViewModel.connected
                             && !DeviceService.bikeActive
                    columns: 4
                    columnSpacing: Theme.spacingSmall
                    // Large, paired with the card Column's Small - see its comment: together
                    // they make the header/row-1/row-2 text gaps visually equal.
                    rowSpacing: Theme.spacingLarge

                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Battery"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Row {
                            spacing: Theme.spacingSmall
                            Text { text: HomeViewModel.batteryText; color: Theme.text; font.pixelSize: Theme.fontSizeBody }
                            // 2026-08-11 designer pass: a number is read, a gauge is seen.
                            // Green above 30%, amber to 15%, red below - the same instinct
                            // every phone's status bar has already trained.
                            Rectangle {
                                visible: DeviceService.deviceInfoOk && DeviceService.batteryPercent >= 0
                                anchors.verticalCenter: parent.verticalCenter
                                width: 34; height: 8; radius: 4
                                color: Theme.background
                                border.width: 1
                                border.color: Theme.mutedText
                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    anchors.margins: 1.5
                                    radius: 3
                                    width: Math.max(3, (parent.width - 3)
                                                        * DeviceService.batteryPercent / 100)
                                    color: DeviceService.batteryPercent > 30 ? Theme.success
                                         : DeviceService.batteryPercent > 15 ? Theme.warning
                                         : Theme.error
                                }
                            }
                        }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Firmware"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text { text: HomeViewModel.firmwareText; color: Theme.text; font.pixelSize: Theme.fontSizeBody }
                    }
                    // Real, 2026-08-07 (was "Not available yet" - the backend side,
                    // sgee_andre.md, was already built and hardware-verified, only this
                    // UI was missing). Passively shows the watch's own currently-stored
                    // orbit date on every Home load (checkGpsOrbitStatus(), read-only,
                    // works even offline); tapping runs the real update flow
                    // (updateGpsOrbit()) - download-if-online-and-stale, else honestly
                    // report why not, matching this app's own "explicit tap for any
                    // write" rule elsewhere (Routes/Backup) rather than writing to the
                    // watch just from loading this page.
                    Column {
                        Layout.preferredWidth: 110
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("GPS orbit"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            text: DeviceService.gpsOrbitBusy
                                ? qsTr("Checking...")
                                : (DeviceService.gpsOrbitStatusText || qsTr("Tap to check"))
                            // Status-calming: settled state is quiet; green + underline only for
                            // the actionable "Tap to check" prompt (see the Clock field above).
                            // Also a status that says "tap to ..." (an update is due, or the last
                            // try failed): it was tappable all along but looked like plain text.
                            readonly property bool actionable: !DeviceService.gpsOrbitBusy
                                && (!DeviceService.gpsOrbitStatusText
                                    || DeviceService.gpsOrbitStatusText.indexOf("tap to") !== -1)
                            color: actionable ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                            font.underline: actionable
                            TapHandler {
                                enabled: !DeviceService.gpsOrbitBusy
                                onTapped: DeviceService.updateGpsOrbit()
                            }
                            // Real request, 2026-08-11 (André, G3): offline, the message
                            // stays exactly as it is and hovering explains why nothing
                            // happens on its own. Online, this syncs on connection now and
                            // there is nothing to excuse.
                            HoverHandler { id: orbitHover }
                            ThemedToolTip {
                                visible: orbitHover.hovered && !DeviceService.online
                                text: qsTr("This feature needs an internet connection.")
                            }
                        }
                    }
                    // Real, 2026-08-10 ("I connected the kailash via usb... it didn't sync
                    // time... is this function implemented in our app? if not implement it") -
                    // same "explicit tap, no rehearsal shown" pattern as GPS orbit above,
                    // tools/set_time.py's own docstring covers why this one has no rehearsal
                    // step at all (always-safe clock set, unlike flash/PMEM writes).
                    Column {
                        Layout.preferredWidth: 110
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Clock"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            // André, 2026-08-11 (item 15): "just say synced when it is
                            // synced" - the full timestamp it synced TO added nothing the
                            // user had asked for.
                            text: DeviceService.timeSyncBusy
                                ? qsTr("Syncing...")
                                : (DeviceService.timeSyncStatusText.length > 0
                                   ? qsTr("Synced") : qsTr("Tap to sync"))
                            // Status-calming (2026-08-25): a settled "Synced" is the norm, so it
                            // reads as quiet grey; green + underline is reserved for the one
                            // actionable state ("Tap to sync"). Colour follows meaning, not decoration.
                            readonly property bool actionable: !DeviceService.timeSyncBusy
                                                               && DeviceService.timeSyncStatusText.length === 0
                            color: actionable ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                            font.underline: actionable
                            TapHandler {
                                enabled: !DeviceService.timeSyncBusy
                                onTapped: clockSyncDialog.open()
                            }
                            // André, G2 - see the GPS orbit field above for the reasoning.
                            // Tapping still works offline (the clock is set from this
                            // machine, no network involved); what needs a connection is the
                            // automatic sync on connection.
                            HoverHandler { id: clockHover }
                            ThemedToolTip {
                                visible: clockHover.hovered && !DeviceService.online
                                text: qsTr("Syncing on connection needs an internet " +
                                           "connection. Tapping still works offline.")
                            }
                        }

                        // Real, 2026-08-10 ("a button to sync time... opens a menu 'from
                        // device' 'from different timezone'", then "pop up is not working" /
                        // "menu is broken again" / "menu doesn't open" through three rounds
                        // of Popup+Overlay.overlay attempts - confirmed live tonight that
                        // Overlay.overlay is genuinely null at click time in this app, not
                        // just a timing quirk to work around). A plain inline expanding
                        // Column instead - no Popup, no Overlay, no clipped-Flickable
                        // reparenting trick needed at all; it pushes the cards below it down
                        // slightly when open instead of floating over them, which sidesteps
                        // every failure mode hit tonight in one stroke.
                    }

                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Serial number"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text { text: HomeViewModel.serialText; color: Theme.text; font.pixelSize: Theme.fontSizeBody }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Hardware"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text { text: HomeViewModel.hardwareText; color: Theme.text; font.pixelSize: Theme.fontSizeBody }
                    }
                    // Real, 2026-08-11 (André: "correlation between the devices we support
                    // and their manual link... put the manual next to hardware"). Opens the
                    // real Suunto user-guide PDF for whichever model is connected
                    // (HomeViewModel.manualUrl, sourced from the repo-root `manualslinks`
                    // file) in the system's own PDF viewer/browser - same
                    // Qt.openUrlExternally() mechanism as any other "open outside the app"
                    // action, no in-app PDF renderer needed for hardware this old (rule 5).
                    Column {
                        // 110 like GPS orbit above it, not the 140 it had in its old
                        // separate grid - column 3's width is the max of the two, and the
                        // extra 30px only pushed Clock further right (André: "clock could
                        // be a bit closer").
                        Layout.preferredWidth: 110
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Manual"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            // "(EN)" not "(PDF)" - André, 2026-08-11: the useful notice is
                            // that Suunto/Garmin only publish these guides in English, not
                            // what file format the browser is about to get.
                            text: qsTr("View guide (EN)")
                            color: Theme.primary
                            font.pixelSize: Theme.fontSizeBody
                            font.underline: true
                            TapHandler {
                                onTapped: Qt.openUrlExternally(HomeViewModel.manualUrl)
                            }
                        }
                    }
                }

                // --- Garmin info rows - firmware/part number, matching
                // GARMIN_USB_IMPORT_SPEC.md's own "Implementation-ready: device
                // identification" section exactly (Description + firmware as the primary
                // line, part number secondary - both real fields off GarminDevice.xml, not
                // guessed). No battery row: a mounted mass-storage filesystem has no way to
                // report it, unlike the Ambit3's own 0x0000 reply. ---
                Row {
                    width: parent.width
                    spacing: Theme.spacingLarge
                    visible: HomeViewModel.isGarmin && !DeviceService.bikeActive

                    Column {
                        spacing: 2
                        Text { text: qsTr("Firmware"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: GarminService.firmwareVersion || qsTr("Not available")
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Column {
                        spacing: 2
                        Text { text: qsTr("Part number"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: GarminService.partNumber || qsTr("Not available")
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Column {
                        spacing: 2
                        Text { text: qsTr("SD card"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: GarminService.hasSdCard ? qsTr("Present") : qsTr("Not detected")
                            color: GarminService.hasSdCard ? Theme.text : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    // Real, 2026-08-11 (André: "I added etrex manuals to the files, can you
                    // link it to the supported devices?"). Same "open externally" mechanism
                    // as the Suunto Manual field above, keyed by family instead of exact
                    // codename - see HomeViewModel.garminManualUrl's own comment.
                    Column {
                        spacing: 2
                        Text { text: qsTr("Manual"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            // "(EN)" not "(PDF)" - André, 2026-08-11: the useful notice is
                            // that Suunto/Garmin only publish these guides in English, not
                            // what file format the browser is about to get.
                            text: qsTr("View guide (EN)")
                            color: Theme.primary
                            font.pixelSize: Theme.fontSizeBody
                            font.underline: true
                            TapHandler {
                                onTapped: Qt.openUrlExternally(HomeViewModel.garminManualUrl)
                            }
                        }
                    }
                }

                // Real request 2026-08-08: "you can remove the refresh button" - connection
                // status now keeps itself current on its own (DeviceService's own polling:
                // stops once connected, retries every 1s until it isn't), so a manual
                // "Refresh" button has nothing left to do that isn't already happening.
                Text {
                    // Suppressed when a bike computer (Edge/Karoo) is the connected device: a
                    // watch simply isn't plugged in then, so the "no watch on the USB bus" error
                    // is noise, not a fault (André, 2026-09-04 - nobody plugs a watch and a bike
                    // computer at once).
                    visible: !HomeViewModel.isGarmin && DeviceService.lastError.length > 0
                             && root.bikeComputers.length === 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.error
                    font.pixelSize: Theme.fontSizeLabel
                    text: DeviceService.lastError
                }
            }
        }

        // Multi-watch picker: several Suunto watches on the USB bus at once - tap to choose
        // which one the app targets (2026-08-16, porting the Android Home picker). Every
        // backend tool then pins to the pick (see server.py's SELECTED_PRODUCT_ID), so pages
        // stop racing between watches. Sits directly under the device card (André, 2026-08-16),
        // so the current watch is the hero and the alternatives are the row beneath it. Hidden
        // when 0 or 1 watch is connected.
        Card {
            id: deviceStrip
            width: parent.width
            variant: "nested"   // secondary utility strip under the device card - recedes
            // Unified device switcher (André, 2026-09-04): EVERY plugged device - watches AND bike
            // computers - as one "tap to switch" strip, so you pick the one active device rather
            // than seeing watch + GPS at once. Shown when there's more than one to choose from.
            // Shown with two or more devices (to switch), and whenever pairing is on (its Pair /
            // Forget buttons live here - André, 2026-09-26), even with one device or none.
            readonly property int deviceCount: DeviceService.connectedWatches.length
                                               + root.bikeComputers.length + (GarminService.connected ? 1 : 0)
            // ... any Bluetooth kind that is switched on: the watch (Experimental features >
            // Bluetooth) or a bike computer (Show in the sidebar > Devices, 2026-10-22).
            readonly property bool canPair: DeviceService.bleExperimentEnabled || BikeDevices.mageneShown
                                            || BikeDevices.brytonBleShown
            readonly property bool bleButtons: (canPair || BikeDevices.wahooShown) && !DeviceService.demoMode
            visible: deviceCount > 1 || bleButtons

            Column {
                width: parent.width
                spacing: Theme.spacingSmall

                Text {
                    text: root.reachableCount === 0 ? qsTr("No device connected")
                          : root.reachableCount === 1 && deviceStrip.deviceCount <= 1
                            ? qsTr("1 device connected")
                            // Asleep devices still get a chip, so say so rather than a count
                            // that doesn't match the chips below ("2 connected" over 3 chips).
                            : deviceStrip.deviceCount > root.reachableCount
                              ? qsTr("%1 connected, %2 asleep — tap to switch:")
                                    .arg(root.reachableCount).arg(deviceStrip.deviceCount - root.reachableCount)
                              : qsTr("%1 devices connected — tap to switch:").arg(root.reachableCount)
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeBody
                }

                Flow {
                    width: parent.width
                    spacing: Theme.spacingSmall

                    // Watches
                    Repeater {
                        model: DeviceService.connectedWatches
                        delegate: DeviceChip {
                            required property var modelData
                            label: modelData.name + HomeViewModel.twinSuffix(modelData)
                            // Active only when no bike computer has taken over, and this is the
                            // pinned watch (or the connected one when nothing is explicitly pinned).
                            // Same-model watches (two Peaks) are told apart by serial.
                            active: !DeviceService.bikeActive && !HomeViewModel.isGarmin
                                    && (DeviceService.selectedProductId >= 0
                                        ? modelData.productId === DeviceService.selectedProductId
                                          && (DeviceService.selectedSerial.length === 0
                                              || modelData.serial === DeviceService.selectedSerial)
                                        : DeviceService.model === modelData.codename)
                            onPicked: {
                                HomeViewModel.garminPicked = false
                                DeviceService.selectWatch(modelData.productId, modelData.serial || "")
                            }
                        }
                    }
                    // Garmin eTrex (USB mass storage)
                    DeviceChip {
                        visible: GarminService.connected
                        label: GarminService.model || qsTr("Garmin eTrex")
                        active: HomeViewModel.isGarmin && !DeviceService.bikeActive
                        onPicked: {
                            HomeViewModel.garminPicked = true
                            if (DeviceService.bikeActive) DeviceService.selectBikeComputer("")
                        }
                    }
                    // Bike computers (Edge / Karoo / Magene C406)
                    Repeater {
                        model: root.bikeComputers
                        delegate: DeviceChip {
                            required property var modelData
                            label: root.bikeDisplayName(modelData)
                                   + (root.isReachable(modelData) ? ""
                                      : modelData.transport === "ble" ? (root.wahooBleTried ? qsTr(" (not found)") : "")
                                      : modelData.kind === "brytonble" ? qsTr(" (not found)") : qsTr(" (asleep)"))
                            active: DeviceService.activeBikeKind === modelData.kind
                            onPicked: { HomeViewModel.garminPicked = false; root._autoBikeKind = ""; DeviceService.selectBikeComputer(modelData.kind) }
                        }
                    }
                }

                // Pair / Forget, next to the devices they add or remove (André, 2026-09-26) - not
                // on one device's card, where "Pair over Bluetooth" read as "pair THIS device".
                Row {
                    visible: deviceStrip.bleButtons
                    spacing: Theme.spacingSmall
                    RoundedButton {
                        visible: deviceStrip.canPair
                        // Live feedback of whichever flow is running (the watch's passkey wait
                        // can legitimately run long - see DeviceService::connectBle()).
                        text: DeviceService.bleAttempting
                            ? qsTr("Connecting… (%1s)").arg(DeviceService.bleAttemptSeconds)
                            : root.mageneScanning || root.brytonScanning ? qsTr("Searching…")
                                                  // Only for a first pairing or another
                                                  // device: a watch paired before links by
                                                  // itself at launch (André, 2026-11-21, after
                                                  // a day as "Pair / sync": not needed).
                                                  : qsTr("Pair another device by Bluetooth")
                        enabled: !DeviceService.bleAttempting && !root.mageneScanning && !root.brytonScanning
                        onClicked: pairDialog.startOrChoose()
                    }
                    RoundedButton {
                        text: qsTr("Forget Bluetooth device")
                        onClicked: forgetDialog.open()
                    }
                }
            }
        }

        // "Forget Bluetooth device": every Suunto watch / Magene this computer is paired with
        // (tools/bt_bonds.py - nothing else paired, like a mouse, is ever listed), one Forget each.
        ThemedDialog {
            id: forgetDialog
            title: qsTr("Forget Bluetooth device")
            standardButtons: Dialog.Close
            width: 440
            property var devices: []
            property bool loading: false
            property string msg: ""
            property bool unsupported: false
            function load() {
                loading = true; msg = ""
                const xhr = new XMLHttpRequest()
                xhr.onreadystatechange = function () {
                    if (xhr.readyState !== XMLHttpRequest.DONE) return
                    forgetDialog.loading = false
                    var r = null
                    try { r = JSON.parse(xhr.responseText) } catch (e) { r = null }
                    forgetDialog.unsupported = !!(r && r.unsupported)
                    var list = (r && r.ok) ? (r.devices || []) : []
                    // macOS: the OS owns the bonds. Windows lists its paired Suunto watches
                    // (bt_bonds.py) but not a Magene. Either way, still offer to drop the Magene
                    // Sommet remembers.
                    if ((forgetDialog.unsupported || Qt.platform.os === "windows") && mageneMemory.address.length > 0)
                        list = list.concat([{ address: mageneMemory.address, name: mageneMemory.name, kind: "magene", memoryOnly: true }])
                    // The Aero 60 isn't bonded (its settings need no pairing), so it's only
                    // remembered by Sommet - forgetting it just drops that.
                    if (brytonBleMemory.address.length > 0)
                        list = list.concat([{ address: brytonBleMemory.address, name: brytonBleMemory.name,
                                              kind: "brytonble", memoryOnly: true }])
                    // The Wahoo is remembered once seen on the cable; it had no way to be forgotten
                    // (2026-10-22). Nothing to unpair - Sommet just stops remembering it.
                    if (wahooBleMemory.seen)
                        list = list.concat([{ address: "", name: "", kind: "wahoo", memoryOnly: true }])
                    forgetDialog.devices = list
                    if (r && !r.ok && !r.unsupported) forgetDialog.msg = r.error || qsTr("Couldn't read the paired devices")
                }
                xhr.open("GET", "http://127.0.0.1:8766/api/bt/paired")
                xhr.send()
            }
            onOpened: load()
            contentItem: Column {
                spacing: Theme.spacingSmall
                Text {
                    visible: forgetDialog.loading
                    text: qsTr("Reading paired devices…"); color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeBody
                }
                Text {
                    visible: !forgetDialog.loading && forgetDialog.devices.length === 0
                    width: 400; wrapMode: Text.WordWrap
                    text: forgetDialog.msg.length > 0 ? forgetDialog.msg
                          : qsTr("No Suunto watch or Magene is paired with this computer.")
                    color: Theme.mutedText; font.pixelSize: Theme.fontSizeBody
                }
                Repeater {
                    model: forgetDialog.loading ? [] : forgetDialog.devices
                    delegate: Rectangle {
                        required property var modelData
                        width: 408; height: 56
                        radius: Theme.radiusSmall
                        color: "transparent"; border.width: 1; border.color: Theme.border
                        Row {
                            anchors.verticalCenter: parent.verticalCenter
                            x: Theme.spacingMedium
                            spacing: Theme.spacingMedium
                            Item {
                                width: 32; height: 32
                                anchors.verticalCenter: parent.verticalCenter
                                Icon { anchors.centerIn: parent; visible: modelData.kind === "suunto"
                                       glyph: Icons.watch; size: 26; color: Theme.text }
                                BikeComputerIcon { anchors.centerIn: parent; visible: modelData.kind !== "suunto"
                                                   kind: modelData.kind === "magene" ? "c406" : modelData.kind; size: 28 }
                            }
                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 220
                                Text { text: modelData.kind === "magene" ? qsTr("Magene C406")
                                             : modelData.kind === "brytonble" ? qsTr("Bryton Aero 60")
                                             : modelData.kind === "wahoo" ? qsTr("Wahoo ELEMNT")
                                             : (modelData.name || qsTr("Suunto watch"))
                                       color: Theme.text; font.pixelSize: Theme.fontSizeBody; font.bold: true
                                       elide: Text.ElideRight; width: parent.width }
                                Text { text: modelData.kind === "wahoo" ? qsTr("Remembered from the cable")
                                             : (modelData.kind !== "suunto" ? (modelData.name || "") + " · " : "") + modelData.address
                                       color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                                       elide: Text.ElideRight; width: parent.width }
                            }
                        }
                        RoundedButton {
                            anchors.right: parent.right; anchors.rightMargin: Theme.spacingSmall
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("Forget")
                            danger: true
                            onClicked: { forgetConfirm.device = modelData; forgetConfirm.open() }
                        }
                    }
                }
            }
        }
        ThemedDialog {
            id: forgetConfirm
            property var device: null
            title: qsTr("Forget Bluetooth device")
            standardButtons: Dialog.Yes | Dialog.No
            width: 400
            contentItem: Text {
                width: 360; wrapMode: Text.WordWrap
                color: Theme.text; font.pixelSize: Theme.fontSizeBody
                text: !forgetConfirm.device ? ""
                      : forgetConfirm.device.kind === "brytonble"
                        ? qsTr("Forget the Bryton Aero 60 in Sommet? Pair it again any time from “Pair another device by Bluetooth”.")
                      : forgetConfirm.device.kind === "wahoo"
                        ? qsTr("Forget the Wahoo ELEMNT in Sommet? It comes back the next time you plug it in.")
                      : forgetConfirm.device.kind === "magene"
                        ? qsTr("Forget the Magene C406? It goes back to its pair screen - pair it again from “Pair another device by Bluetooth”.")
                      : /^Kailash/.test(forgetConfirm.device.name || "")
                        ? qsTr("Forget %1? To use it over Bluetooth again, pair it from the watch's own menu (Options › CONNECTIVITY › “Pair MobileApp?”).")
                              .arg(forgetConfirm.device.name)
                        : qsTr("Forget %1? To use it over Bluetooth again, pair it from the watch's own menu (“Pair with app”).")
                              .arg(forgetConfirm.device.name || qsTr("this watch"))
            }
            onAccepted: root.forgetBtDevice(device)
        }

        // --- This year + Weather, side by side when the width is honest (2026-08-11
        // designer pass). "This year" is the Totals page's headline numbers surfaced where
        // they get seen every day - and a doorway to that page, which was invisible from
        // Home before. Weather keeps its own card and all its own logic. ---
        GridLayout {
            width: parent.width
            columns: column.twoColumn ? 2 : 1
            columnSpacing: Theme.spacingMedium
            rowSpacing: Theme.spacingMedium

            // Wrapper Items, not bare Cards: both cards bind width to their parent, and a
            // GridLayout parent would hand them the full grid width - an Item cell sized
            // by the layout gives them an honest parent to fill.
            Item {
                id: thisYearCell
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 1  // equal shares; real width comes from fillWidth
                implicitHeight: leftStack.height
                visible: thisYearCard.activityCount > 0 || funFactCard.factText.length > 0

                Column {
                    id: leftStack
                    width: parent.width
                    spacing: Theme.spacingMedium

                Card {
                    id: thisYearCard
                    variant: "flat"   // supporting stat, not the page hero
                    width: parent.width
                    visible: activityCount > 0

                    // The whole history (ActivityViewModel.feed), NOT just the connected
                    // watch's own log - this card is a year total, and plugging in a Kailash
                    // used to collapse it to whatever that watch still held (André,
                    // 2026-08-26, the same report that fixed Activities/Totals/Calendar).
                    // The year is whatever the newest activity's year is, matching
                    // TotalsPage's own "most recent year with data" default rather than the
                    // wall clock, so a January visit still shows last year's real story
                    // instead of zeros.
                    readonly property var _activities: ActivityViewModel.feed
                    readonly property int year: {
                        let best = -1
                        for (const a of _activities) {
                            if (!a.startTime) continue
                            const y = new Date(a.startTime).getFullYear()
                            if (y > best) best = y
                        }
                        return best
                    }
                    readonly property int activityCount: {
                        let n = 0
                        for (const a of _activities)
                            if (a.startTime && new Date(a.startTime).getFullYear() === year) n++
                        return n
                    }
                    readonly property real yearMeters: {
                        let m = 0
                        for (const a of _activities)
                            if (a.startTime && new Date(a.startTime).getFullYear() === year)
                                m += (a.distanceMeters || 0)
                        return m
                    }
                    readonly property real yearSeconds: {
                        let s = 0
                        for (const a of _activities)
                            if (a.startTime && new Date(a.startTime).getFullYear() === year)
                                s += (a.durationSeconds || 0)
                        return s
                    }

                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: NavBus.navigate("totals") }

                    Column {
                        width: parent.width
                        spacing: Theme.spacingSmall

                        Row {
                            width: parent.width
                            Text {
                                id: thisYearTitle
                                text: qsTr("This year")
                                font.bold: true
                                color: Theme.text
                            }
                            // Explicit spacer width, same as Last Activity's header: an
                            // empty Item's childrenRect is 0, so the earlier
                            // parent.width - childrenRect.width spacer filled the whole
                            // row and shoved the link off the card (caught on screenshot,
                            // 2026-08-12).
                            Item {
                                width: parent.width - thisYearTitle.width - openTotals.width
                                height: 1
                            }
                            Text {
                                id: openTotals
                                anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Open Totals ›")
                                color: Theme.primary
                                font.pixelSize: Theme.fontSizeCaption
                            }
                        }

                        Row {
                            width: parent.width
                            spacing: Theme.spacingLarge
                            Column {
                                spacing: 2
                                Text { text: qsTr("Distance"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                                Text {
                                    text: ActivityViewModel.formatDistance(thisYearCard.yearMeters)
                                    color: Theme.text
                                    font.bold: true
                                    font.pixelSize: Theme.fontSizeBodyLarge
                                }
                            }
                            Column {
                                spacing: 2
                                Text { text: qsTr("Time"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                                Text {
                                    text: ActivityViewModel.formatDuration(thisYearCard.yearSeconds)
                                    color: Theme.text
                                    font.bold: true
                                    font.pixelSize: Theme.fontSizeBodyLarge
                                }
                            }
                            Column {
                                spacing: 2
                                Text { text: qsTr("Activities"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                                Text {
                                    text: thisYearCard.activityCount
                                    color: Theme.text
                                    font.bold: true
                                    font.pixelSize: Theme.fontSizeBodyLarge
                                }
                            }
                        }

                        // One TotalsFacts line as a teaser - the factual-playful voice of
                        // the Totals page, previewed. distanceLines() puts the best-fitting
                        // comparison first. (An equal-height-with-weather variant with more
                        // lines was tried 2026-08-12 and rejected - "back to the design
                        // with the spacing"; the space below is the fun-fact card's now.)
                        Text {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            visible: thisYearCard.yearMeters > 0
                            text: {
                                const lines = TotalsFacts.distanceLines(thisYearCard.yearMeters)
                                return lines.length > 0 ? lines[0] : ""
                            }
                            color: Theme.mutedText
                            font.italic: true
                            font.pixelSize: Theme.fontSizeCaption
                        }
                    }
                }

                // "create a second card underneath with some random fun fact from
                // internet" - André, 2026-08-12, filling the space under This year that
                // the rejected equal-height experiment left. uselessfacts.jsph.pl: free,
                // keyless, no tracking, one JSON field. Tap for another. Same day, on
                // hearing it was online-only ("that is really what I want!"): offline it
                // falls back to FunFacts.qml's curated local base instead of hiding, so
                // the card works on a mountain with no signal too.
                Card {
                    id: funFactCard
                    // Back to flat/white (André, 2026-08-25: "put it back again in white like
                    // the others please") - matching This year/Weather/Last Activity, not the
                    // recessed "nested" look.
                    variant: "flat"
                    width: parent.width
                    visible: factText.length > 0
                    // Bottom-aligned with the weather card - André, 2026-08-12, after
                    // checking the edges: tops matched, bottoms were 16px off. The fact
                    // card absorbs the difference (it's the flexible one - a stretched
                    // stats card looked wrong, that was the rejected equal-height
                    // experiment); natural height when stacked single-column or when
                    // either neighbour is missing.
                    height: column.twoColumn && thisYearCard.visible
                            && WeatherService.hasFetchedOnce
                        ? Math.max(implicitHeight,
                                   weatherCard.height - thisYearCard.height
                                   - Theme.spacingMedium)
                        : implicitHeight

                    property string factText: ""

                    function fetchFact() {
                        const xhr = new XMLHttpRequest()
                        xhr.onreadystatechange = function() {
                            if (xhr.readyState !== XMLHttpRequest.DONE)
                                return
                            try {
                                const fact = JSON.parse(xhr.responseText).text
                                if (fact && fact.length > 0) {
                                    funFactCard.factText = fact
                                    return
                                }
                            } catch (e) { /* fall through to the offline base */ }
                            funFactCard.factText = FunFacts.random()
                        }
                        xhr.open("GET",
                                 "https://uselessfacts.jsph.pl/api/v2/facts/random?language=en")
                        xhr.send()
                    }

                    Component.onCompleted: fetchFact()

                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: funFactCard.fetchFact() }

                    Column {
                        width: parent.width
                        spacing: Theme.spacingSmall

                        Row {
                            width: parent.width
                            Text {
                                id: funFactTitle
                                text: qsTr("Did you know?")
                                font.bold: true
                                color: Theme.text
                            }
                            // Explicit spacer width - see the This year header's comment.
                            Item {
                                width: parent.width - funFactTitle.width - anotherFact.width
                                height: 1
                            }
                            Text {
                                id: anotherFact
                                anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Another ›")
                                color: Theme.primary
                                font.pixelSize: Theme.fontSizeCaption
                            }
                        }

                        Text {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            text: funFactCard.factText
                            color: Theme.mutedText
                            font.italic: true
                            font.pixelSize: Theme.fontSizeLabel
                        }
                    }
                }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 1
                implicitHeight: weatherCard.height
                // The SERVICE state, deliberately not weatherCard.visible: a child's
                // `visible` reads effective visibility, so once this wrapper hides, the
                // card inside can never read true again and the pair deadlocks hidden -
                // found live on 2026-08-11 when the weather card vanished from the
                // redesigned Home.
                visible: WeatherService.hasFetchedOnce

                WeatherCard { id: weatherCard; width: parent.width }
            }
        }

        // --- Kailash travel history & activity-mode logbook - real, 2026-08-08 ("resumind:
        // 7r button, last city visit... if we could import this data which is on the watch
        // and read it to our app would be awesome"). Kailash has no routes/POIs/sport-mode
        // UI (it doesn't have sport modes at all - real, same day), so this is its one
        // Kailash-specific card: visited cities/countries and travel stats matching the
        // watch's own "7R" screen exactly, plus the real activity-mode logbook that turned
        // out to be bundled in the same query (see KailashService's own header comment for
        // where that was found - this project had separately been unable to locate it as
        // its own flash region). No place names shown - the watch itself only ever reports
        // coordinates + country code, not a city name; inventing a reverse-geocode lookup
        // here wasn't asked for. ---
        Card {
            width: parent.width
            variant: "flat"   // Kailash history panel - supporting content
            visible: HomeViewModel.isKailash && !DeviceService.bikeActive
                     && (KailashService.loading || KailashService.historyOk
                         || KailashService.lastError.length > 0)

            Column {
                width: parent.width
                spacing: Theme.spacingMedium

                Text {
                    text: KailashSync.enabled ? qsTr("Travel History · This watch") : qsTr("Travel History")
                    font.bold: true
                    color: Theme.text
                }
                StatusNote {
                    width: parent.width
                    text: KailashSync.enabled ? KailashSync.message : ""
                    tone: KailashSync.tone
                }

                Text {
                    visible: KailashService.loading && !KailashService.historyOk
                    color: Theme.mutedText
                    text: qsTr("Reading travel history off the watch...")
                }

                Text {
                    visible: !KailashService.loading && !KailashService.historyOk
                             && KailashService.lastError.length > 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.error
                    font.pixelSize: Theme.fontSizeLabel
                    text: KailashService.lastError
                }

                // Real request 2026-08-09 ("Try to aligne the text on home by 'collumns'").
                // GridLayout (not used anywhere else in this codebase before now) gives each
                // column a consistent width across rows automatically - the plain Row-of-
                // Columns this replaced only aligned within its own single row, so this stat
                // block and the distance/furthest-from-home block below it didn't line up
                // with each other. One shared GridLayout fixes that for both.
                GridLayout {
                    visible: KailashService.historyOk
                    width: parent.width
                    columns: 3
                    columnSpacing: Theme.spacingLarge
                    rowSpacing: Theme.spacingSmall

                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Cities visited"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: KailashService.citiesVisited
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Countries visited"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: KailashService.countriesVisited
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Travel days"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: KailashService.travellingDays
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }

                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Travelled distance"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: ActivityViewModel.formatDistance(KailashService.travelledDistanceMeters)
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: qsTr("Furthest from home"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Text {
                            text: ActivityViewModel.formatDistance(KailashService.furthestFromHomeMeters)
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        }
                    }
                }

                Row {
                    visible: KailashService.historyOk
                    width: parent.width
                    spacing: Theme.spacingMedium

                    Icon { glyph: Icons.pois; size: 24; color: Theme.primary }

                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Text {
                            text: KailashService.hasLastKnownLocation
                                ? qsTr("%1, %2").arg(KailashService.lastKnownLatitude.toFixed(4))
                                                .arg(KailashService.lastKnownLongitude.toFixed(4))
                                : qsTr("No known location yet")
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeBody
                        }
                        Text {
                            visible: KailashService.lastKnownCountry.length > 0
                                     || KailashService.lastKnownTime.length > 0
                            text: [KailashService.lastKnownCountry,
                                   KailashService.lastKnownTime
                                       ? qsTr("last seen %1").arg(
                                             ActivityViewModel.formatDate(KailashService.lastKnownTime))
                                       : ""].filter(s => s.length > 0).join(" · ")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeLabel
                        }
                    }
                }

                // Home location - real, 2026-08-09 ("I believe you put a POI icon for home,
                // name home and identify the city by coordinates"). Same real HomeLocation
                // setting SettingsPage.qml's own coord editor reads/writes (entry 0x36,
                // sommet_kailash_home_location_field memory) - genuinely different data
                // from "last known location" above (that's the watch's own last GPS fix,
                // this is the fixed reference point used for furthestFromHome).
                Row {
                    visible: KailashService.hasHomeLocation
                    width: parent.width
                    spacing: Theme.spacingMedium

                    Icon { glyph: Icons.pois; size: 24; color: Theme.primary }

                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Text {
                            text: qsTr("Home")
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeBody
                            font.bold: true
                        }
                        Text {
                            text: KailashService.homeCity.length > 0
                                ? qsTr("%1 (%2, %3)").arg(KailashService.homeCity)
                                                      .arg(KailashService.homeLatitude.toFixed(4))
                                                      .arg(KailashService.homeLongitude.toFixed(4))
                                : qsTr("%1, %2").arg(KailashService.homeLatitude.toFixed(4))
                                                 .arg(KailashService.homeLongitude.toFixed(4))
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeLabel
                        }
                    }
                }

                // World map of visited places - real, 2026-08-09 ("Add a world map with the
                // points were kailash has been"). MapView's own real projection math
                // auto-fits to whatever pins are given (see MapView.qml's own `markers`
                // property comment) - a single real visited place so far on this reference
                // watch shows as a single centered pin, exactly as accurate as this
                // watch's own real travel history; more pins appear here automatically as
                // more real travel gets recorded, no further wiring needed.
                Column {
                    visible: root.kailashPins.length > 0 && (KailashService.historyOk || KailashSync.enabled)
                    width: parent.width
                    spacing: Theme.spacingSmall

                    Text {
                        text: KailashSync.enabled && KailashSync.places.length
                            ? qsTr("All Kailashes · %1 places").arg(root.kailashPins.length)
                            : qsTr("Places visited (%1)").arg(root.kailashPins.length)
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }
                    // Real, 2026-08-09 ("On the map if possible put round corners"), reverted
                    // the same day: a QtQuick.Effects MultiEffect maskSource/maskEnabled
                    // attempt here left this map rendering as a real blank area (confirmed
                    // live - "Home page Places visited world map... blank/empty space"), not
                    // just square-cornered as intended. Not worth re-attempting blind (no way
                    // to visually verify a shader-based fix from here) - square corners here
                    // match every other map in the app already (ActivityCard's own map
                    // preview has no rounding either), so this is a real regression fix, not
                    // a downgrade from some established look.
                    Item {
                        width: parent.width
                        height: 200
                        clip: true
                        MapView {
                            anchors.fill: parent
                            inScrollingPage: true
                            markers: root.kailashPins
                            zoomLevel: 4  // only used for a single pin - see MapView.qml's
                                          // own _singlePoint comment; 2+ pins auto-fit
                        }
                    }
                }

                // Activity-mode logbook - a real, separate system from the passive TrackLog
                // shown in "Last Activity" below (see kailash_history.py's own docstring):
                // explicit recorded sessions, summary stats only, no GPS track.
                Column {
                    visible: KailashService.historyOk && KailashService.sessions.length > 0
                    width: parent.width
                    spacing: Theme.spacingSmall

                    Text {
                        text: qsTr("Activity mode logbook (%1)").arg(KailashService.sessions.length)
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }

                    // Real, 2026-08-09 ("make the 3rd collumn of numbers of activity mode
                    // logbook aligned") - duration/distance had no fixed width, so each row's
                    // 2nd/3rd column landed wherever that row's own text happened to end,
                    // same class of bug the Travel History GridLayout above already fixed.
                    // A plain Row still works fine here (only 3 always-present columns, no
                    // GridLayout needed) as long as every column gets a real fixed width.
                    Repeater {
                        model: KailashService.sessions
                        delegate: Row {
                            width: parent.width
                            spacing: Theme.spacingMedium
                            Text {
                                width: 140
                                text: ActivityViewModel.formatDate(modelData.when)
                                color: Theme.text
                                font.pixelSize: Theme.fontSizeLabel
                            }
                            Text {
                                width: 70
                                horizontalAlignment: Text.AlignRight
                                text: ActivityViewModel.formatDuration(modelData.durationSeconds)
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeLabel
                            }
                            Text {
                                width: 70
                                horizontalAlignment: Text.AlignRight
                                text: ActivityViewModel.formatDistance(modelData.distanceMeters)
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeLabel
                            }
                        }
                    }
                }
            }
        }

        // --- Last Activity - real, 2026-08-07 (was a Step 7 placeholder before
        // ActivityService actually worked; "New Activities" and the Home "Connections" card
        // were both dropped the same day - New Activities duplicated this card with nothing
        // else to say, and Connections already has a real home on Settings). ---
        Card {
            id: lastActivityCard
            variant: "flat"   // supporting content, paired with This year / Weather
            width: parent.width
            readonly property bool activityLoading:
                HomeViewModel.isGarmin ? GarminService.activitiesLoading
                : HomeViewModel.isKailash ? (KailashService.loading && !KailashService.trackLogOk)
                : ActivityService.loading
            // Loading and errors only while a device is there to read (audit 2026-10-22): with no
            // watch plugged in, a new user saw "Reading activities off the watch..." and then a
            // raw "Error transferring http://127.0.0.1:8766/api/activities ... Bad Gateway".
            visible: (activityLoading && HomeViewModel.anyDevice) || lastActivityColumn.activity !== null
                     || (!HomeViewModel.isGarmin && !HomeViewModel.isKailash && HomeViewModel.connected
                         && ActivityService.lastError.length > 0)

            // 2026-08-11 designer pass: this card was a dead end - the whole card now
            // opens Activities, where the full list and the large map live.
            HoverHandler {
                enabled: lastActivityColumn.activity !== null
                cursorShape: Qt.PointingHandCursor
            }
            TapHandler {
                enabled: lastActivityColumn.activity !== null
                onTapped: NavBus.navigate("activities")
            }

            Column {
                id: lastActivityColumn
                width: parent.width
                spacing: Theme.spacingSmall

                // Real, 2026-08-09: KailashService.trackLogActivities is now one real entry
                // per DeviceHistory session (correlated against TrackLog's own GPS points,
                // see kailash_tracklog.py's split_into_activities() docstring) rather than
                // one bundled everything-activity - same list shape GarminService/
                // ActivityService already use, so mostRecent() applies here too now.
                readonly property var activity: HomeViewModel.isKailash
                    ? (KailashService.trackLogOk
                       ? ActivityViewModel.mostRecent(KailashService.trackLogActivities) : null)
                    : ActivityViewModel.mostRecent(
                          HomeViewModel.isGarmin ? GarminService.activities : ActivityViewModel.baseActivities)

                Row {
                    width: parent.width
                    spacing: Theme.spacingSmall
                    Text {
                        id: lastActivityTitle
                        text: HomeViewModel.isKailash ? qsTr("Recent Track") : qsTr("Last Activity")
                        font.bold: true
                        color: Theme.text
                    }
                    Text {
                        id: cachedTag
                        visible: !HomeViewModel.isGarmin && !HomeViewModel.isKailash
                                 && ActivityService.showingCachedData
                        anchors.verticalCenter: parent.verticalCenter
                        text: qsTr("(cached)")
                        font.italic: true
                        font.pixelSize: Theme.fontSizeCaption
                        color: Theme.mutedText
                    }
                    Item {
                        width: parent.width - lastActivityTitle.width - openActivities.width
                               - (cachedTag.visible ? cachedTag.width + Theme.spacingSmall : 0)
                               - Theme.spacingSmall * 2
                        height: 1
                    }
                    Text {
                        id: openActivities
                        visible: lastActivityColumn.activity !== null
                        anchors.verticalCenter: parent.verticalCenter
                        text: qsTr("Open Activities ›")
                        color: Theme.primary
                        font.pixelSize: Theme.fontSizeCaption
                    }
                }


                Text {
                    visible: HomeViewModel.isGarmin ? GarminService.activitiesLoading
                        : HomeViewModel.isKailash ? (KailashService.loading && !KailashService.trackLogOk)
                        : ActivityService.loading
                    color: Theme.mutedText
                    text: HomeViewModel.isKailash
                        ? qsTr("Reading the passive GPS track off the watch...")
                        // Over Bluetooth a new move takes about a minute (1 KB a second), so
                        // say how far it is (André, 2026-11-21: "not sure the app is refreshing").
                        : DeviceService.bleMovesTotal > 0
                          ? (DeviceService.bleMovesCount === 1
                               ? qsTr("Reading the new move over Bluetooth: %1 of %2 KB")
                               : qsTr("Reading %3 new moves over Bluetooth: %1 of %2 KB")
                                     .replace("%3", DeviceService.bleMovesCount))
                                .arg(Math.round(DeviceService.bleMovesDone / 1024))
                                .arg(Math.max(1, Math.round(DeviceService.bleMovesTotal / 1024)))
                          : qsTr("Reading activities off the watch...")
                }

                Text {
                    visible: !HomeViewModel.isGarmin && !HomeViewModel.isKailash && !ActivityService.loading
                             && HomeViewModel.connected && ActivityService.lastError.length > 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.error
                    font.pixelSize: Theme.fontSizeLabel
                    text: ActivityService.lastError
                }

                Text {
                    visible: HomeViewModel.isKailash && !KailashService.loading
                             && !KailashService.trackLogOk && KailashService.lastError.length > 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.error
                    font.pixelSize: Theme.fontSizeLabel
                    text: KailashService.lastError
                }

                // No map here - André, 2026-08-11 designer pass, third round: "we don't
                // need another map" (the full-width one was "too noisy", the thumbnail
                // redundant with the Activities page a click away). Info only; the card
                // itself is the doorway.
                Row {
                    visible: !lastActivityCard.activityLoading && lastActivityColumn.activity !== null
                    width: parent.width
                    spacing: Theme.spacingMedium

                    // The move's own sport badge (a pool swim used to show the generic runner).
                    ActivityBadge {
                        activityId: lastActivityColumn.activity
                            ? ActivityTypes.displayId(lastActivityColumn.activity.name,
                                                      lastActivityColumn.activity.sportTypeRaw) : 1
                        size: 28
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Text {
                            // displayName resolves a legacy activity's bare-timestamp name to its
                            // sport (same as the Activities page/rows) - the Home card was the one
                            // last-activity view still showing the raw "2026-..." string.
                            text: lastActivityColumn.activity
                                  ? (ActivityTypes.displayName(lastActivityColumn.activity.name, lastActivityColumn.activity.sportTypeRaw) || qsTr("Untitled activity"))
                                  : ""
                            font.bold: true
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeBodyLarge
                        }
                        Text {
                            text: lastActivityColumn.activity
                                  ? ActivityViewModel.formatDate(lastActivityColumn.activity.startTime)
                                  : ""
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeLabel
                        }
                    }
                }

                // Labelled like the "This year" card: label above, value below.
                Row {
                    visible: !lastActivityCard.activityLoading && lastActivityColumn.activity !== null
                    width: parent.width
                    spacing: Theme.spacingLarge
                    Repeater {
                        model: lastActivityColumn.activity ? [
                            { label: qsTr("Distance"),
                              value: ActivityViewModel.formatDistance(lastActivityColumn.activity.distanceMeters) },
                            { label: qsTr("Time"),
                              value: ActivityViewModel.formatDuration(lastActivityColumn.activity.durationSeconds) },
                            { label: qsTr("Ascent"),
                              value: ActivityViewModel.formatElevation(lastActivityColumn.activity.ascentMeters) }
                        ] : []
                        delegate: Column {
                            spacing: 2
                            Text { text: modelData.label; color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                            Text { text: modelData.value; color: Theme.text; font.pixelSize: Theme.fontSizeBody; font.bold: true }
                        }
                    }
                }
            }
        }
    }

    // Clock sync - a dialog rather than a menu that grew inside the card (André, item 15).
    ClockSyncDialog {
        id: clockSyncDialog
        anchors.centerIn: Overlay.overlay
    }

    // Fresh-pairing passkey prompt. This watch family uses LE Legacy Passkey Entry (watch
    // displays a 6-digit code, the central types it in) - there is no way for this app to
    // read the watch's own screen, so a human has to relay it (ble_server.py's Agent
    // docstring, HANDOFF.md Milestone 7 item 16). Opens itself whenever
    // DeviceService.blePendingPasskeyDevice becomes non-empty rather than needing a
    // separate button, since that state only exists while BlueZ is actively waiting on it.
    ThemedDialog {
        id: blePasskeyDialog
        anchors.centerIn: Overlay.overlay
        title: qsTr("Enter the watch's passkey")
        standardButtons: Dialog.Ok | Dialog.Cancel
        // The field takes the keyboard as the dialog opens, and Enter confirms like OK
        // (André, 2026-11-21: the code had to be clicked through with the mouse).
        onOpened: { passkeyField.text = ""; passkeyField.forceActiveFocus() }
        onAccepted: DeviceService.submitBlePasskey(parseInt(passkeyField.text, 10))

        Connections {
            target: DeviceService
            function onBleStateChanged() {
                if (DeviceService.blePendingPasskeyDevice.length > 0 && !blePasskeyDialog.visible) {
                    blePasskeyDialog.open();
                } else if (DeviceService.blePendingPasskeyDevice.length === 0 && blePasskeyDialog.visible) {
                    blePasskeyDialog.close();
                }
            }
        }

        contentItem: Column {
            spacing: Theme.spacingMedium
            width: 280

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                text: qsTr("The watch is showing a 6-digit code right now - type it in " +
                            "to finish pairing.")
                color: Theme.text
                font.pixelSize: Theme.fontSizeBody
            }
            RoundedTextField {
                id: passkeyField
                width: parent.width
                inputMethodHints: Qt.ImhDigitsOnly
                validator: IntValidator { bottom: 0; top: 999999 }
                placeholderText: qsTr("123456")
                onAccepted: if (text.length > 0) blePasskeyDialog.accept()
            }
        }
    }
}
