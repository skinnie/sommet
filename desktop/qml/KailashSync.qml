pragma Singleton
import QtQuick
import QtCore
import SommetUi

// One local collection. Only the selected USB watch participates, once per connection.
QtObject {
    id: shared
    property QtObject storage: Settings {
        id: prefs
        category: "KailashSync"
        property bool active: false
        property string collection: "{}"
    }
    property alias enabled: prefs.active
    readonly property var data: JSON.parse(prefs.collection)
    readonly property var places: data.places || []
    readonly property var home: data.home || null
    readonly property string serial: !DeviceService.demoMode && DeviceService.deviceInfoOk
        && HomeViewModel.isKailash && DeviceService.serial
        && DeviceService.connectedWatches.some(w => w.productId === 42 && w.serial === DeviceService.serial)
        ? DeviceService.serial : ""
    readonly property string target: enabled ? serial : ""
    property bool busy: false
    property string message: ""
    property bool warning: false
    readonly property string tone: busy ? "working" : warning ? "warning" : "success"
    property int generation: 0
    property Timer settle: Timer {
        interval: 600
        onTriggered: shared.sync(false)
    }
    onTargetChanged: {
        generation++
        message = ""
        if (target) settle.restart()
        else settle.stop()
    }

    function sync(useWatchHome, pickedHome) {
        if (!target || busy) return
        settle.stop()
        const watch = target
        const request = generation
        const desired = pickedHome || (useWatchHome ? null : home)
        warning = false
        busy = true
        message = qsTr("Reading the Kailash…")
        const xhr = new XMLHttpRequest()
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            busy = false
            if (request !== generation || target !== watch) {
                if (target) settle.restart()
                return
            }
            let r = {}
            try { r = JSON.parse(xhr.responseText) || {} } catch (e) {}
            if (!r.ok || r.serial !== watch) {
                warning = true
                message = r.error || qsTr("Could not sync this Kailash. Check the cable and try again.")
                return
            }
            // Keep previous pins even after a reset or a shorter history read.
            const pins = places.slice()
            const seen = new Set(pins.map(p => p.lat.toFixed(5) + "," + p.lon.toFixed(5)))
            for (const p of r.places) {
                const key = p.lat.toFixed(5) + "," + p.lon.toFixed(5)
                if (!seen.has(key)) {
                    pins.push(p)
                    seen.add(key)
                }
            }
            // Only a verified response can replace the shared Home.
            const nextHome = r.home || home
            prefs.collection = JSON.stringify({home: nextHome, places: pins})
            prefs.sync()
            warning = !!r.warning || !r.home
            message = r.warning || (r.changed ? qsTr("Home updated and verified on this watch.")
                : !r.home ? qsTr("Set Home in Watch settings to start sharing it.")
                : desired ? qsTr("This watch already has the shared Home.") : qsTr("Shared Home saved."))
            if (r.changed || (pickedHome && r.home)) {
                SettingsWriteService.device = "kailash"
                SettingsWriteService.refresh()
            }
        }
        xhr.open("POST", "http://127.0.0.1:8766/api/kailash/share")
        xhr.setRequestHeader("Content-Type", "application/json")
        xhr.send(JSON.stringify({serial: watch, home: desired, confirm: !!desired}))
    }
}
