import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtCore
import SommetUi

// Step 11, the last one. General/Connections/Maps/Weather/Backup/About per the spec.
// Weather's "Manual location" is the one section that's fully real end to end - it's the
// first actual UI consumer of WeatherService's own settable latitude/longitude (built in
// Step 5 specifically so a location source could be swapped "without UI modifications" -
// this is that promise being kept, not a new mechanism).
PageFlickable {
    id: root
    contentWidth: width
    contentHeight: column.height + Theme.spacingLarge * 2
    clip: true

    // Real, 2026-08-08 ("Settings on ambit 3 - if they are already cracked to be changed by
    // cable, we will need to build a UI for it"). Cable settings-write is now confirmed
    // working for both the Ambit3 (SettingsWriteService's own header comment: André
    // confirmed Display.Invert visibly switching the watch Light -> Dark) and, checked the
    // same way right after, Kailash too - SettingsWriteService.device picks which curated
    // table the backend uses (see its own header comment). Fetched here so the Settings
    // card below has real data as soon as this page opens, matching how HomePage.qml
    // already fires its own service refreshes from Component.onCompleted.
    Component.onCompleted: {
        checkCatalogStatus();
        // A link from another page asked for one section (Settings split, 2026-10-21).
        if (NavBus.pendingSettingsSection.length > 0) {
            showSection(NavBus.pendingSettingsSection);
            NavBus.pendingSettingsSection = "";
        }
    }

    // --- Suunto Apps Catalog (2026-08-12) - this project never ships/commits the official
    // catalog (~13,104 apps, mostly individual Movescount community members' own compiled
    // work, not something docs/PROJECT_OVERVIEW.md's "Scope and legal basis" covers
    // redistributing) - each user imports their own copy from their own SuuntoLink
    // installation instead. Same backend mechanism the Linux workout builder page
    // documents (data/suunto_apps_source/), reachable here with a real button rather than
    // a manual file copy. Plain XMLHttpRequest to the local backend, same pattern as
    // FirmwarePage.qml - no new C++ service needed for local file I/O this simple. ---
    readonly property string apiBase: "http://127.0.0.1:8766"
    // The catalog goes through AppsService, the same calls the Apps picker uses (audit
    // 2026-10-22: this card called /api/apps/catalog/status and /api/apps/catalog/import,
    // neither of which exists - it always read "Not imported" and every import failed).
    readonly property bool catalogImported: AppsService.hasCatalog
    readonly property int catalogEntries: AppsService.catalogCount
    property bool catalogChecking: true
    readonly property bool catalogImporting: AppsService.importing
    property string catalogError: ""

    function checkCatalogStatus() {
        catalogChecking = true;
        AppsService.refreshCatalogStatus();
    }

    function importCatalogFile(fileUrl) {
        catalogError = "";
        AppsService.importCatalog(fileUrl.toString());
    }

    Connections {
        target: AppsService
        function onCatalogStatusChanged() { root.catalogChecking = false }
        function onCatalogImported(ok, count, error) {
            if (!ok)
                root.catalogError = error || qsTr("Import failed.");
            else
                AppsService.refreshCatalogStatus();
        }
    }

    // --- intervals.icu "Sync now" (André, 2026-08-18): run the enabled toggles. Each flow
    // reports its own line into syncStatus as it finishes; the read-only pull (activity level)
    // and the watch write (profile) go through their backend endpoints, gear through its
    // service. Manual, one-shot - not background.
    function syncAppend(label, ok, detail) {
        var line = (ok ? "\u2713 " : "\u2717 ") + label + (detail ? " \u2014 " + detail : "");
        syncStatus.color = Theme.text;
        syncStatus.text = (syncStatus.text.length > 0 ? syncStatus.text + "\n" : "") + line;
    }
    function intervalsPost(path, label) {
        var xhr = new XMLHttpRequest();
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            var ok = false, detail = "";
            try {
                var r = JSON.parse(xhr.responseText);
                ok = (xhr.status === 200) && !!r.ok;
                if (!ok && r.error) detail = String(r.error);
            } catch (e) { detail = qsTr("no response"); }
            root.syncAppend(label, ok, detail);
        };
        xhr.open("POST", apiBase + path);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ athlete_id: ConnectionsService.intervalsIcuAthleteId,
                                  api_key: ConnectionsService.intervalsIcuApiKey(),
                                  confirm: true }));
    }
    function intervalsSyncNow() {
        syncStatus.color = Theme.mutedText;
        syncStatus.text = "";
        var any = false;
        if (ConnectionsService.syncImportGear) { any = true; GearService.importFromIntervals(); }
        if (ConnectionsService.syncActivityLevel) {
            any = true; root.intervalsPost("/api/intervals/activity-level", qsTr("Activity level"));
        }
        if (ConnectionsService.syncStatsToWatch) {
            any = true; root.intervalsPost("/api/intervals/stats-to-watch", qsTr("Profile to watch"));
        }
        if (ConnectionsService.syncImportActivities) {
            any = true; ActivityService.importFromIntervals(ConnectionsService.syncImportDays);
        }
        var scope = ConnectionsService.exportScope;
        if (scope === "suunto" || scope === "all") {
            any = true; ActivityService.exportToIntervals();       // watch moves (with app streams)
        }
        if (scope === "etrex" || scope === "all") {
            any = true; ActivityService.exportActivitiesToIntervals(GarminService.activities);
        }
        if (!any)
            syncStatus.text = qsTr("Nothing selected - turn on what you want to sync above.");
    }

    FileDialog {
        id: catalogFileDialog
        title: qsTr("Select suunto-apps/index.json")
        nameFilters: [qsTr("JSON files (*.json)"), qsTr("All files (*)")]
        onAccepted: root.importCatalogFile(selectedFile)
    }

    // --- The Settings split (André, 2026-10-21, "progressive disclosure"). The few settings
    // people change often stay open at the top: Connections, Appearance, Show in the sidebar,
    // Backup & restore. Everything else is one closed row each (SettingsSection), showing its
    // current value and opening in place with a click. Nothing was removed or renamed; each
    // row's body is the old card's contents. Which rows are open is remembered between visits.
    Settings {
        id: pageState
        category: "settingsPage"
        // Comma-separated ids of the rows that are open.
        property string openSections: ""
    }
    readonly property var closedSections: ["activities", "health", "weight", "maps", "weather",
        "ember", "coach", "database", "catalog", "experimental", "testing", "devices", "about"]

    function sectionOpen(id) {
        return pageState.openSections.split(",").indexOf(id) >= 0
    }
    function setSectionOpen(id, open) {
        const ids = pageState.openSections.split(",").filter(s => s.length > 0 && s !== id)
        if (open)
            ids.push(id)
        pageState.openSections = ids.join(",")
    }

    // Links from other pages land on the right section (decision 3): they set
    // NavBus.pendingSettingsSection, then navigate("settings"). This page reads and clears it
    // when it loads, opens that row if it is a closed one, and scrolls to it.
    function sectionItem(id) {
        return ({
            connections: connectionsCard, appearance: appearanceCard, sidebar: sidebarCard,
            backup: backupCard, activities: activitiesSection, health: healthSection,
            weight: weightSection, maps: mapsSection, weather: weatherSection,
            ember: emberSection, coach: coachSection, database: databaseSection,
            catalog: catalogSection, experimental: experimentalSection,
            testing: testingSection, devices: devicesSection, about: aboutSection
        })[id] || null
    }
    function showSection(id) {
        const item = sectionItem(id)
        if (!item || !item.visible)
            return
        if (closedSections.indexOf(id) >= 0)
            setSectionOpen(id, true)
        scrollTarget = item
        scrollTimer.restart()
    }
    property Item scrollTarget: null
    // Short delay so the opened row has been laid out before measuring where it is.
    Timer {
        id: scrollTimer
        interval: 60
        onTriggered: {
            if (!root.scrollTarget)
                return
            // Leaves the section the page's usual top margin below the top edge, so the
            // first card (Connections) needs no scroll at all.
            const y = root.scrollTarget.mapToItem(column, 0, 0).y
            const maxY = Math.max(0, root.contentHeight - root.height)
            root.contentY = Math.max(0, Math.min(maxY, y))
            root.scrollTarget = null
        }
    }

    // One account in the Connections card: name, status, and a real button (a11y audit
    // 2026-10-21: the old "— tap to set up" lines could not be reached by keyboard or read
    // by a screen reader).
    // The status is a StatusChip (desktop picks #6): green when connected, grey otherwise; the
    // account detail (athlete id, e-mail) follows in grey.
    component ConnectionRow: Item {
        id: conn
        property string name
        property string status
        property string detail: ""
        property bool connected: false
        property string actionText
        signal activated()
        width: parent ? parent.width : 0
        height: Math.max(connButton.implicitHeight, connName.implicitHeight)
        Text {
            id: connName
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            text: conn.name
            color: Theme.text
            font.pixelSize: Theme.fontSizeBody
        }
        StatusChip {
            id: connChip
            anchors.left: connName.right
            anchors.leftMargin: Theme.spacingSmall
            anchors.verticalCenter: parent.verticalCenter
            text: conn.status
            tone: conn.connected ? "success" : "neutral"
        }
        Text {
            anchors.left: connChip.right
            anchors.leftMargin: Theme.spacingSmall
            anchors.right: connButton.left
            anchors.rightMargin: Theme.spacingSmall
            anchors.verticalCenter: parent.verticalCenter
            visible: conn.detail.length > 0
            text: conn.detail
            elide: Text.ElideRight
            color: Theme.mutedText
            font.pixelSize: Theme.fontSizeLabel
        }
        RoundedButton {
            id: connButton
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: conn.actionText
            Accessible.name: conn.name + ": " + conn.actionText
            onClicked: conn.activated()
        }
    }

    // One switch in the "Show in the sidebar" card: the switch, then the page's name, the
    // experimental tag, and what the page is for. Clicking the words flips the switch too.
    component SidebarSwitch: Item {
        id: sb
        property string title
        property string description
        property bool experimental: false
        property bool checked: false
        signal toggled(bool on)
        width: parent ? parent.width : 0
        height: Math.max(sbSwitch.implicitHeight, sbText.implicitHeight)
        RoundedSwitch {
            id: sbSwitch
            anchors.top: parent.top
            checked: sb.checked
            onToggled: sb.toggled(checked)
            Accessible.name: sb.title
            Accessible.description: sb.description
        }
        Column {
            id: sbText
            anchors.left: sbSwitch.right
            anchors.right: parent.right
            topPadding: Math.max(0, (sbSwitch.implicitHeight - sbTitle.implicitHeight) / 2)
            spacing: 2
            TapHandler { onTapped: { sbSwitch.toggle(); sbSwitch.toggled() } }
            Row {
                spacing: Theme.spacingSmall
                Text {
                    id: sbTitle
                    text: sb.title
                    font.bold: true
                    font.pixelSize: Theme.fontSizeBody
                    color: Theme.text
                    anchors.verticalCenter: parent.verticalCenter
                }
                StatusChip {
                    visible: sb.experimental
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Experimental")
                    tone: "warning"
                }
            }
            Text {
                width: parent.width
                visible: text.length > 0
                text: sb.description
                color: Theme.mutedText
                font.pixelSize: Theme.fontSizeBody
                wrapMode: Text.WordWrap
            }
        }
    }


    Column {
        id: column
        // Full width with the same side margin as the other pages (André, 2026-10-04: "match");
        // it used to be a 480 px strip in the middle of the window.
        anchors.left: parent.left
        anchors.leftMargin: Theme.spacingLarge
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingLarge
        width: parent.width - Theme.spacingLarge * 2
        // Real, 2026-08-09 ("more coherence and simplicity") - was spacingMedium, the same
        // gap used *inside* every card between its own rows - so the whole page read as one
        // undifferentiated stack rather than distinct sections. Larger gap between cards
        // than within them is a real, deliberate hierarchy cue, not a bigger version of the
        // same thing.
        spacing: Theme.spacingLarge

        // --- Connections ---
        // Found 2026-08-07 via real testing: this used to be static, no way to click into
        // any of it. Checked what the real Android app does before building each one -
        // Intervals.icu AND Runalyze both use simple personal-API-key auth (no OAuth) - the
        // first version of this wrongly assumed Runalyze needed OAuth too, corrected once
        // actually checked (src/services/ApiRunalyze.ts). Strava genuinely does need real
        // OAuth2 (src/services/ApiStrava.ts) - built for real the same day, via a local
        // loopback HTTP callback server instead of the Android app's custom URL scheme; see
        // ConnectionsService's own header comment for why.
        // 2026-10-21 (Settings split): first card on the page, each account with its own button.
        Card {
            id: connectionsCard
            width: parent.width
            Column {
                width: parent.width
                spacing: Theme.spacingSmall
                Row {
                    spacing: Theme.spacingSmall
                    Icon { glyph: Icons.sync; size: 20; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: qsTr("Connections"); font.bold: true; font.pixelSize: Theme.fontSizeBodyLarge; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                }
                ConnectionRow {
                    name: qsTr("Intervals.icu")
                    connected: ConnectionsService.intervalsIcuConnected
                    status: connected ? qsTr("Connected") : qsTr("Not connected")
                    detail: connected ? qsTr("athlete %1").arg(ConnectionsService.intervalsIcuAthleteId) : ""
                    actionText: connected ? qsTr("Manage") : qsTr("Set up")
                    onActivated: intervalsIcuDialog.open()
                }
                ConnectionRow {
                    name: qsTr("Garmin Connect")
                    connected: ConnectionsService.garminConnected
                    status: connected ? qsTr("Connected") : qsTr("Not signed in")
                    detail: connected ? ConnectionsService.garminEmail : ""
                    actionText: connected ? qsTr("Manage") : qsTr("Sign in")
                    onActivated: garminDialog.open()
                }
                ConnectionRow {
                    name: qsTr("Runalyze")
                    connected: ConnectionsService.runalyzeConnected
                    status: connected ? qsTr("Connected") : qsTr("Not connected")
                    actionText: connected ? qsTr("Manage") : qsTr("Set up")
                    onActivated: runalyzeDialog.open()
                }
                ConnectionRow {
                    name: qsTr("Strava")
                    connected: ConnectionsService.stravaConnected
                    status: connected ? qsTr("Connected") : qsTr("Not connected")
                    actionText: connected ? qsTr("Manage") : qsTr("Connect")
                    onActivated: stravaDialog.open()
                }
                // Bluetooth body scale (Etekcity FIT 8S): listened to directly, no account.
                ConnectionRow {
                    name: qsTr("Bluetooth scale")
                    connected: !!WeightService.scale.listening
                    status: !WeightService.scale.address ? qsTr("Not set up")
                        : !connected ? qsTr("Not listening")
                        : WeightService.scale.scanning ? qsTr("Listening")
                        : qsTr("On: listens while the Weight page is open")
                    actionText: WeightService.scale.address ? qsTr("Manage") : qsTr("Set up")
                    onActivated: scaleSetupDialog.open()
                }
                ScaleSetupDialog { id: scaleSetupDialog }
                // Cloud storage (Dropbox/Google Drive/OneDrive) used to live here as OAuth
                // "connections"; backup now just saves to a folder you pick (point it at a cloud
                // sync folder), so those rows and their key dialogs were removed - André 2026-08-16.
            }
        }

        // --- Appearance - real, 2026-08-10 ("on desktop mode, put the menu on settings for
        // dark mode/system"). Theme.qml's own header comment anticipated exactly this back
        // when `override`/isDark were first built - this is that control, finally wired up.
        // Same RadioButton pattern (autoExclusive:false + onClicked, not checked bindings
        // fighting QQC2's own exclusivity - see the real bug that caused further down in
        // the Maps card) as every other exclusive-choice control on this page. ---
        Card {
            id: appearanceCard
            width: parent.width
            Column {
                width: parent.width
                spacing: Theme.spacingSmall
                Row {
                    spacing: Theme.spacingSmall
                    Icon { glyph: Icons.weatherSunny; size: 20; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: qsTr("Appearance"); font.bold: true; font.pixelSize: Theme.fontSizeBodyLarge; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                }
                Text {
                    text: qsTr("Choose light or dark, or follow your system setting.")
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeBody
                }
                // One switch for the three choices (desktop picks #14).
                SegmentedControl {
                    readonly property var _keys: ["light", "dark", "system"]
                    model: [qsTr("Light"), qsTr("Dark"), qsTr("System")]
                    currentIndex: _keys.indexOf(Theme.override)
                    onActivated: (i) => Theme.override = _keys[i]
                }

                // The map/list view choice moved out of Settings and onto each list page
                // itself (Activities/Routes/POIs), André 2026-08-16 - a per-page toggle now,
                // still persisted via Theme.activitiesView/routesView/poisView.

                // UI zoom (André, 2026-11-07, on the X230's 720p screen — wanted to shrink the UI
                // so more fits without scrolling). Mirrors Ctrl+-/Ctrl+=/Ctrl+0 and Ctrl+wheel.
                Item { width: 1; height: Theme.spacingSmall }
                Text {
                    text: qsTr("Display zoom")
                    font.bold: true; font.pixelSize: Theme.fontSizeBody; color: Theme.text
                }
                Text {
                    text: (Theme.uiScaleIsAuto ? qsTr("Automatic for this screen. ") : "") + qsTr("Shrink or enlarge the whole interface. Also Ctrl+- / Ctrl+= / Ctrl+0 (fit to screen), Ctrl+mouse wheel, or a touchpad pinch.")
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                    width: parent.width
                    wrapMode: Text.WordWrap
                }
                Row {
                    spacing: Theme.spacingSmall
                    RoundedButton { text: "−"; enabled: Theme.uiScale > Theme.uiScaleMin; onClicked: Theme.zoomOut() }
                    Text {
                        text: Math.round(Theme.uiScale * 100) + "%"
                        color: Theme.text; font.pixelSize: Theme.fontSizeBody
                        width: 56; horizontalAlignment: Text.AlignHCenter
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    RoundedButton { text: "+"; enabled: Theme.uiScale < Theme.uiScaleMax; onClicked: Theme.zoomIn() }
                    RoundedButton { text: qsTr("Fit to screen"); enabled: !Theme.uiScaleIsAuto; onClicked: Theme.zoomFit() }
                }
            }
        }

        Card {
            width: parent.width
            Column {
                width: parent.width
                spacing: Theme.spacingSmall
                Text {
                    text: qsTr("Suunto Kailash")
                    font.bold: true
                    font.pixelSize: Theme.fontSizeBodyLarge
                    color: Theme.text
                }
                SidebarSwitch {
                    title: qsTr("Share Home and visited places")
                    description: qsTr("Connect your Kailashes one at a time by USB. The first watch with Home set supplies the location. Sommet writes it to each other Kailash you select. Visited places appear together on the Home map on this computer. Each watch keeps its own 7R history.")
                    checked: KailashSync.enabled
                    onToggled: (on) => KailashSync.enabled = on
                }
                Text {
                    visible: KailashSync.enabled
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                    text: (KailashSync.home ? qsTr("Shared Home · %1, %2").arg(KailashSync.home[0].toFixed(5)).arg(KailashSync.home[1].toFixed(5))
                                            : qsTr("Waiting for a Home location"))
                          + "  ·  " + qsTr("%1 saved places").arg(KailashSync.places.length)
                }
                StatusNote {
                    width: parent.width
                    text: !KailashSync.enabled ? "" : !KailashSync.serial
                          ? qsTr("Select a Kailash connected by USB.") : KailashSync.message
                    tone: KailashSync.serial ? KailashSync.tone : "warning"
                }
                Flow {
                    width: parent.width
                    spacing: Theme.spacingSmall
                    visible: KailashSync.enabled && KailashSync.serial !== ""
                    enabled: !KailashSync.busy && SettingsWriteService.writingKey === ""
                    RoundedButton { text: qsTr("Sync now"); onClicked: KailashSync.sync(false) }
                    RoundedButton { text: qsTr("Use this watch’s Home"); onClicked: KailashSync.sync(true) }
                }
            }
        }

        // --- Show in the sidebar (Settings split, decision 1): the eight switches that each
        // show or hide a sidebar page, together. They used to sit in the Race Plan and Ember
        // cards and under Experimental features; all eight are still experimental.
        Card {
            id: sidebarCard
            width: parent.width
            Column {
                width: parent.width
                spacing: Theme.spacingMedium
                Text { text: qsTr("Show in the sidebar"); font.bold: true; font.pixelSize: Theme.fontSizeBodyLarge; color: Theme.text }
                // Race Planner - BRM/ultra planning (2026-09-19). Experimental, ships OPT-IN like
                // Ember: off by default.
                SidebarSwitch {
                    title: qsTr("Race Plan")
                    experimental: true
                    description: qsTr("BRM/ultra race planner: import a GPX + roadbook, then get realistic arrival times, cutoff margins, weather, sleep and resupply along the route. Still rough — turn it on to try it.")
                    checked: Theme.racePlanEnabled
                    onToggled: (on) => Theme.racePlanEnabled = on
                }
                // Ember - fast & calorie tracking companion (André, 2026-08-25). Stays OFF in the
                // sidebar by default; its other settings are in the Ember row below.
                SidebarSwitch {
                    title: qsTr("Ember")
                    experimental: true
                    description: qsTr("Fast & calorie tracking app. Logs made on your phone sync here and show as charts. Still rough — turn it on to try it.")
                    checked: Theme.emberEnabled
                    onToggled: (on) => Theme.emberEnabled = on
                }
                // Intervals + Smart Sensor menu features (2026-08-17): one toggle each, each
                // reveals its own menu item in the side menu, matching the Android app. Intervals
                // rides the Suunto App-Zone/CustomModes mechanism (needs SuuntoLink to compile),
                // so it stays experimental; Smart Sensor is the standalone BLE HR belt.
                SidebarSwitch {
                    title: qsTr("Intervals")
                    description: qsTr("Build interval workouts.")
                    experimental: true
                    checked: DeviceService.intervalsEnabled
                    onToggled: (on) => DeviceService.intervalsEnabled = on
                }
                SidebarSwitch {
                    title: qsTr("App Zone")
                    description: qsTr("Build & install Suunto Apps.")
                    experimental: true
                    checked: DeviceService.appZoneEnabled
                    onToggled: (on) => DeviceService.appZoneEnabled = on
                }
                SidebarSwitch {
                    title: qsTr("Smart Sensor")
                    description: qsTr("Suunto HR belt over Bluetooth.")
                    experimental: true
                    checked: DeviceService.smartSensorEnabled
                    onToggled: (on) => DeviceService.smartSensorEnabled = on
                }
                SidebarSwitch {
                    title: qsTr("Coach")
                    description: qsTr("Readiness beacon + chat, v2 concept.")
                    experimental: true
                    checked: DeviceService.coachEnabled
                    onToggled: (on) => DeviceService.coachEnabled = on
                }
                // GPS Track Pod and Suunto T6 are standalone legacy Suunto devices integrated
                // built-blind (never hardware-confirmed). Off by default. NavRail gates on these.
                SidebarSwitch {
                    title: qsTr("GPS Track Pod")
                    description: qsTr("Standalone Suunto GPS logger.")
                    experimental: true
                    checked: DeviceService.gpsTrackPodExperimentEnabled
                    onToggled: (on) => DeviceService.gpsTrackPodExperimentEnabled = on
                }
                SidebarSwitch {
                    title: qsTr("T6/X6")
                    description: qsTr("Legacy Suunto HR wristops.")
                    experimental: true
                    checked: DeviceService.suuntoT6ExperimentEnabled
                    onToggled: (on) => DeviceService.suuntoT6ExperimentEnabled = on
                }

                // --- Devices (André, 2026-10-22): one switch per Bluetooth bike computer. Off: no
                // card on Home, not in the pairing list, no background scan - still remembered.
                // Plugged-in devices always show. Kept in BikeDevices (shared with Home/Routes).
                Column {
                    width: parent.width
                    spacing: 2
                    topPadding: Theme.spacingSmall
                    Text {
                        text: qsTr("Devices")
                        font.bold: true
                        font.pixelSize: Theme.fontSizeBody
                        color: Theme.text
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: qsTr("A card on Home and a choice in the Bluetooth pairing list. Plugged-in devices always show.")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }
                }
                SidebarSwitch {
                    title: qsTr("Magene C406")
                    description: qsTr("Bike GPS over Bluetooth.")
                    experimental: true
                    checked: BikeDevices.mageneShown
                    onToggled: (on) => BikeDevices.mageneShown = on
                }
                SidebarSwitch {
                    title: qsTr("Bryton Aero 60")
                    description: qsTr("Bike GPS over Bluetooth.")
                    experimental: true
                    checked: BikeDevices.brytonBleShown
                    onToggled: (on) => BikeDevices.brytonBleShown = on
                }
                SidebarSwitch {
                    title: qsTr("Wahoo ELEMNT")
                    description: qsTr("Bike GPS (cable, then Bluetooth).")
                    experimental: true
                    checked: BikeDevices.wahooShown
                    onToggled: (on) => BikeDevices.wahooShown = on
                }
            }
        }

        // --- Backup & restore (moved here from the nav rail, André 2026-08-31) ---
        // Always shown (2026-10-22, Android parity): the Backup page's App data card backs up this
        // app's own database with or without a watch, and this card is the only way to it.
        Card {
            id: backupCard
            width: parent.width
            Column {
                width: parent.width
                spacing: Theme.spacingSmall
                Row {
                    spacing: Theme.spacingSmall
                    Icon { glyph: Icons.backup; size: 20; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: qsTr("Backup & restore"); font.bold: true; font.pixelSize: Theme.fontSizeBodyLarge; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                }
                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: qsTr("Back up your watch and app data, and restore from a backup.")
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeBody
                }
                RoundedButton {
                    width: parent.width
                    text: qsTr("Open backup & restore…")
                    onClicked: NavBus.navigate("backup")
                }
            }
        }

        // --- Everything else: one closed row each, opened in place (Settings split). ---
        Card {
            width: parent.width
            padding: 4
            Column {
                id: sectionsColumn
                width: parent.width
                // Activity screen: the extra power numbers most rides don't need (André, 2026-09-27).
                SettingsSection {
                    id: activitiesSection
                    title: qsTr("Activities")
                    summary: qsTr("Advanced power numbers: %1").arg((Theme.advancedPowerNumbers ? qsTr("on") : qsTr("off")))
                    expanded: root.sectionOpen("activities")
                    onToggleRequested: root.setSectionOpen("activities", !expanded)

                    RoundedSwitch {
                        text: qsTr("Advanced power numbers")
                        checked: Theme.advancedPowerNumbers
                        onToggled: Theme.advancedPowerNumbers = checked
                    }
                    Text {
                        text: qsTr("Adds normalized power, training load (TSS), intensity factor and work to rides with a power meter. Uses the FTP from your intervals.icu settings.")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                        width: parent.width
                        wrapMode: Text.WordWrap
                    }
                }

                // --- Health ---
                SettingsSection {
                    id: healthSection
                    title: qsTr("Health")
                    summary: qsTr("Sleep: %1 · HRV: %2")
                        .arg(HealthService.sleepProvider === "garmin" ? qsTr("Garmin Connect")
                             : HealthService.sleepProvider === "off" ? qsTr("off") : qsTr("intervals.icu"))
                        .arg(HealthService.hrvSource === "garmin" ? qsTr("Garmin Connect") : qsTr("intervals.icu"))
                    glyph: Icons.health
                    expanded: root.sectionOpen("health")
                    onToggleRequested: root.setSectionOpen("health", !expanded)

                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Merges resting HR, steps and HRV from intervals.icu and Garmin " +
                                   "Connect (plus body battery from Garmin), de-duplicated by day. " +
                                   "Add manual readings on the Health page.")
                    }
                    Row {
                        width: parent.width; spacing: Theme.spacingSmall
                        Text { text: qsTr("Sleep"); color: Theme.text; font.pixelSize: Theme.fontSizeBody
                               anchors.verticalCenter: parent.verticalCenter
                               width: parent.width - sleepSrcCombo.width - Theme.spacingSmall }
                        RoundedComboBox {
                            id: sleepSrcCombo
                            width: 200
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property var _keys: ["intervals", "garmin", "off"]
                            model: [qsTr("intervals.icu"), qsTr("Garmin Connect"),
                                    qsTr("Don't show sleep")]
                            currentIndex: Math.max(0, _keys.indexOf(HealthService.sleepProvider))
                            onActivated: (i) => HealthService.sleepProvider = _keys[i]
                        }
                    }
                    Row {
                        width: parent.width; spacing: Theme.spacingSmall
                        Text { text: qsTr("Sleep score"); color: Theme.text; font.pixelSize: Theme.fontSizeBody
                               anchors.verticalCenter: parent.verticalCenter
                               width: parent.width - sleepScoreCombo.width - Theme.spacingSmall }
                        RoundedComboBox {
                            id: sleepScoreCombo
                            width: 200
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property var _keys: ["sommet", "intervals"]
                            model: [qsTr("Sommet's own"), qsTr("From intervals.icu")]
                            currentIndex: Math.max(0, _keys.indexOf(HealthService.sleepScoreSource))
                            onActivated: (i) => HealthService.sleepScoreSource = _keys[i]
                        }
                    }
                    Row {
                        width: parent.width; spacing: Theme.spacingSmall
                        Text { text: qsTr("HRV (overnight)"); color: Theme.text
                               font.pixelSize: Theme.fontSizeBody
                               anchors.verticalCenter: parent.verticalCenter
                               width: parent.width - hrvSrcCombo.width - Theme.spacingSmall }
                        RoundedComboBox {
                            id: hrvSrcCombo
                            width: 200
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property var _keys: ["intervals", "garmin"]
                            model: [qsTr("intervals.icu"), qsTr("Garmin Connect")]
                            currentIndex: Math.max(0, _keys.indexOf(HealthService.hrvSource))
                            onActivated: (i) => HealthService.hrvSource = _keys[i]
                        }
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: HealthService.ambitHrvEnabled
                            onToggled: HealthService.ambitHrvEnabled = checked
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.parent.width - 60
                            wrapMode: Text.WordWrap
                            text: qsTr("Ambit3 morning HRV — the watch's own 5+5 / lie-still test. " +
                                       "Turn on to set it up and show it on the Health page. Off by " +
                                       "default so intervals.icu-only users aren't bothered.")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: HealthService.coospoHrvEnabled
                            onToggled: HealthService.coospoHrvEnabled = checked
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.parent.width - 60
                            wrapMode: Text.WordWrap
                            text: qsTr("Heart-rate-strap morning HRV (Polar Verity Sense, COOSPO, …) — " +
                                       "measure directly over Bluetooth, no watch. Turn on to show the " +
                                       "Measure button below and on the Health page.")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }

                    // --- Ambit3 morning-HRV setup (shown only when its toggle is on). ---
                    Column {
                        width: parent.width; spacing: Theme.spacingSmall
                        visible: HealthService.ambitHrvEnabled
                    Rectangle { width: parent.width; height: 1; color: Theme.mutedText; opacity: 0.2 }
                    Text { text: qsTr("Morning HRV from your Ambit3")
                           color: Theme.text; font.pixelSize: Theme.fontSizeBody; font.bold: true }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                        text: qsTr("1.  Install the HRV app on your watch and wear the Suunto Smart " +
                                   "Sensor belt (the R-R one).\n" +
                                   "2.  Start the HRV app and run it for ~5 min, lying still.\n" +
                                   "      (Orthostatic version: 5 min lying → press Lap → 5 min standing.)\n" +
                                   "3.  Connect the watch by USB and tap Import now.")
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                        text: qsTr("Your reading appears on the orange \"Morning HRV (Ambit3)\" line " +
                                   "on the Health page. Do it at the same time each morning (right " +
                                   "after waking, before getting up) to track your own baseline. Only " +
                                   "lie-still tests are imported - your normal workouts are ignored.")
                    }
                    Row {
                        width: parent.width
                        spacing: Theme.spacingSmall
                        RoundedButton {
                            text: qsTr("Install HRV app")
                            busy: HealthService.hrvInstalling
                            enabled: !HealthService.hrvInstalling
                            onClicked: HealthService.installHrvApp()
                        }
                        RoundedButton {
                            text: qsTr("Import now")
                            busy: ActivityService.loading
                            enabled: !ActivityService.loading
                            onClicked: { hrvImport.requested = true; ActivityService.refresh() }
                        }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        visible: HealthService.hrvInstallMessage.length > 0
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                        text: HealthService.hrvInstallMessage
                    }
                    }  // end Ambit3 setup Column

                    // --- Morning HRV from a BLE heart-rate strap (shown only when its toggle is on). ---
                    Column {
                        width: parent.width; spacing: Theme.spacingSmall
                        visible: HealthService.coospoHrvEnabled
                    Rectangle { width: parent.width; height: 1; color: Theme.mutedText; opacity: 0.2 }
                    Text { text: qsTr("Morning HRV from a heart-rate strap (Polar Verity Sense, COOSPO, …)")
                           color: Theme.text; font.pixelSize: Theme.fontSizeBody; font.bold: true }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                        text: qsTr("Wear the strap, sit or lie still, and tap Measure. It reads ~2 min " +
                                   "of heart-beats directly over Bluetooth and records your RMSSD on " +
                                   "the Morning HRV line. No watch, no 5+5 needed.")
                    }
                    Row {
                        width: parent.width; spacing: Theme.spacingSmall
                        RoundedButton {
                            text: qsTr("Measure HRV")
                            busy: HealthService.strapMeasuring
                            enabled: !HealthService.strapMeasuring
                            onClicked: { strapMeasure.requested = true; HealthService.readStrapHrv(120) }
                        }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        visible: HealthService.strapMessage.length > 0
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                        text: HealthService.strapMessage
                    }
                    }  // end COOSPO strap Column

                    // When a strap measurement finishes (busy → idle) and it succeeded, jump to Health.
                    QtObject { id: strapMeasure; property bool requested: false }
                    Connections {
                        target: HealthService
                        function onChanged() {
                            if (strapMeasure.requested && !HealthService.strapMeasuring) {
                                strapMeasure.requested = false
                                if (HealthService.latestHrvAmbit > 0)
                                    NavBus.navigate("health")
                            }
                        }
                    }
                    // When the import finishes, open the Health page to show the new reading.
                    QtObject { id: hrvImport; property bool requested: false }
                    Connections {
                        target: ActivityService
                        function onLoadingChanged() {
                            if (hrvImport.requested && !ActivityService.loading) {
                                hrvImport.requested = false
                                HealthService.refresh()
                                NavBus.navigate("health")
                            }
                        }
                    }
                }

                // --- Weight ---
                SettingsSection {
                    id: weightSection
                    title: qsTr("Weight")
                    summary: qsTr("Source: %1").arg(WeightService.source === "intervals" ? qsTr("intervals.icu")
                        : WeightService.source === "garmin" ? qsTr("Garmin") : qsTr("merge both"))
                    glyph: Icons.weight
                    expanded: root.sectionOpen("weight")
                    onToggleRequested: root.setSectionOpen("weight", !expanded)

                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Pick where weigh-ins come from. Your own manual entries are " +
                                   "always included whichever you choose — add them on the Weight page.")
                    }
                    // Provider filter (André, 2026-08-26: "there is no toggle to choose from
                    // intervals.icu or garmin"). Previously this card only DESCRIBED the automatic
                    // merge with no way to change it. "Merge both" keeps that original behaviour.
                    SegmentedControl {
                        readonly property var _keys: ["all", "intervals", "garmin"]
                        model: [qsTr("Merge both"), qsTr("intervals.icu"), qsTr("Garmin")]
                        currentIndex: _keys.indexOf(WeightService.source)
                        onActivated: (i) => WeightService.source = _keys[i]
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        visible: WeightService.source === "all"
                        text: qsTr("Merging: if both have a reading for the same day, the one with " +
                                   "more detail (body fat, muscle…) wins, so there are no duplicates. " +
                                   "Your Bluetooth scale, when set up, wins for the days it has a reading.")
                    }
                    // 🟣76 (2026-10-27): Sommet's own weigh-ins go to intervals.icu; devices never do.
                    RoundedSwitch {
                        id: sendWeightSwitch
                        text: qsTr("Send my weigh-ins to intervals.icu")
                        enabled: ConnectionsService.intervalsIcuConnected
                        checked: WeightService.sendToIntervals
                        onToggled: WeightService.sendToIntervals = checked
                    }
                    RoundedSwitch {
                        text: qsTr("Also send the estimated body fat")
                        enabled: ConnectionsService.intervalsIcuConnected && sendWeightSwitch.checked
                        checked: WeightService.sendBodyFatToIntervals
                        onToggled: WeightService.sendBodyFatToIntervals = checked
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: ConnectionsService.intervalsIcuConnected
                            ? qsTr("Each new weigh-in from your Bluetooth scale, or typed on the Weight page, " +
                                   "is added to that day in intervals.icu. Body fat from the scale is an " +
                                   "estimate, and intervals.icu won't show it as one.")
                            : qsTr("Connect intervals.icu under Connections to send weigh-ins there.")
                    }
                    // Estimated body fat from the Bluetooth scale: shift it to a reference you trust
                    // (a DXA scan, calipers). Applies to the whole history, on read.
                    Row {
                        spacing: Theme.spacingSmall
                        Text { text: qsTr("Body-fat offset (points)"); color: Theme.text
                               font.pixelSize: Theme.fontSizeBody; anchors.verticalCenter: parent.verticalCenter }
                        RoundedTextField {
                            width: 80
                            text: String(WeightService.bodyFatOffset)
                            inputMethodHints: Qt.ImhFormattedNumbersOnly
                            Accessible.name: qsTr("Body-fat offset in points")
                            onEditingFinished: { const v = WatchUnits.parseDecimal(text)
                                                 WeightService.bodyFatOffset = isNaN(v) ? 0 : v }
                        }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Added to the estimated body fat from the Bluetooth scale, for example " +
                                   "-2 to line it up with a DXA scan. 0 leaves the estimate as it is.")
                    }
                }

                // --- Maps ---
                SettingsSection {
                    id: mapsSection
                    title: qsTr("Maps")
                    summary: qsTr("%1 · offline tile cache %2 MB").arg(MapService.providerName)
                        .arg((TileCacheService.cacheSizeBytes / (1024 * 1024)).toFixed(1))
                    glyph: Icons.routes
                    expanded: root.sectionOpen("maps")
                    onToggleRequested: root.setSectionOpen("maps", !expanded)

                    Text {
                        // Straight from the provider record, so a provider added to
                        // MapService needs no second edit here to name itself correctly.
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: qsTr("Provider: %1").arg(MapService.providerName)
                        color: Theme.text
                        font.pixelSize: Theme.fontSizeBody
                    }
                    // One switch (desktop picks #14). The full name of the chosen map is on the
                    // "Provider:" line above.
                    SegmentedControl {
                        readonly property var _keys: ["osm", "cyclosm"]
                        model: [qsTr("OpenStreetMap"), qsTr("CyclOSM (cycling)")]
                        currentIndex: _keys.indexOf(MapService.provider)
                        onActivated: (i) => MapService.provider = _keys[i]
                    }

                    // Offline tile cache - real, 2026-08-11 (André: "put this offline map cache
                    // in the desktop version", matching Android's own SettingsScreen.tsx cache
                    // size + "Clear map cache" row). This is the SAME cache every map tile
                    // (browsed or explicitly downloaded via MapWindow's own "Download for
                    // offline" button) lands in - one number, one clear action, not a separate
                    // "offline tiles" store to manage.
                    Row {
                        width: parent.width
                        spacing: Theme.spacingSmall
                        Text {
                            width: parent.width - clearCacheButton.width - Theme.spacingSmall
                            anchors.verticalCenter: parent.verticalCenter
                            wrapMode: Text.WordWrap
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeBody
                            text: qsTr("Offline tile cache: %1 MB")
                                  .arg((TileCacheService.cacheSizeBytes / (1024 * 1024)).toFixed(1))
                        }
                        RoundedButton {
                            id: clearCacheButton
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("Clear")
                            enabled: TileCacheService.cacheSizeBytes > 0
                            onClicked: TileCacheService.clearCache()
                        }
                    }
                    // Offline maps moved here from the nav rail (André, 2026-08-31).
                    RoundedButton {
                        width: parent.width
                        text: qsTr("Download offline maps…")
                        onClicked: NavBus.navigate("offlineMaps")
                    }
                }

                // --- Weather: the real, functional section ---
                SettingsSection {
                    id: weatherSection
                    title: qsTr("Weather")
                    summary: WeatherService.placeName.length > 0
                        ? qsTr("Open-Meteo · %1").arg(WeatherService.placeName)
                        : qsTr("Provider: Open-Meteo")
                    glyph: Icons.weatherSunny
                    expanded: root.sectionOpen("weather")
                    onToggleRequested: root.setSectionOpen("weather", !expanded)

                    Text {
                        text: qsTr("Provider: Open-Meteo")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeLabel
                    }

                    Text { text: qsTr("Location source"); color: Theme.text; font.pixelSize: Theme.fontSizeBody }
                    Row {
                        spacing: Theme.spacingSmall
                        // A computer has no GPS: its address can be another city. A place set
                        // here is saved and wins over it (2026-11-23: the IP address said the wrong city).
                        RoundedRadioButton {
                            checked: !WeatherService.manualLocation
                            text: qsTr("This computer")
                            onClicked: WeatherService.useAutomaticLocation()
                        }
                        RoundedRadioButton {
                            id: weatherManualRadio
                            checked: WeatherService.manualLocation
                            text: qsTr("Manual")
                            onClicked: WeatherService.setManualLocation(WeatherService.latitude,
                                                                        WeatherService.longitude)
                        }
                    }
                    // André, 2026-11-24: "i don't want mannualy": the place fields and Apply
                    // only with Manual; the Wi-Fi switch only with This computer.
                    RoundedSwitch {
                        visible: !WeatherService.manualLocation
                        width: parent.width
                        text: qsTr("Find this computer by Wi-Fi too. It sends the addresses of the Wi-Fi networks around to BeaconDB, an open database.")
                        checked: WeatherService.wifiLocation
                        onToggled: WeatherService.wifiLocation = checked
                    }
                    PlaceSearchBar {
                        visible: WeatherService.manualLocation
                        width: parent.width
                        onPlaceChosen: (lat, lon) => {
                            weatherManualRadio.checked = true
                            WeatherService.setManualLocation(lat, lon)
                        }
                    }

                    Row {
                        visible: WeatherService.manualLocation
                        width: parent.width
                        spacing: Theme.spacingSmall
                        RoundedTextField {
                            id: latField
                            width: (parent.width - Theme.spacingSmall) / 2
                            placeholderText: qsTr("Latitude")
                            text: WeatherService.latitude.toString()
                        }
                        RoundedTextField {
                            id: lonField
                            width: (parent.width - Theme.spacingSmall) / 2
                            placeholderText: qsTr("Longitude")
                            text: WeatherService.longitude.toString()
                        }
                    }
                    RoundedButton {
                        visible: WeatherService.manualLocation
                        text: qsTr("Apply")
                        onClicked: {
                            const lat = WatchUnits.parseDecimal(latField.text);
                            const lon = WatchUnits.parseDecimal(lonField.text);
                            if (isNaN(lat) || isNaN(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return;
                            weatherManualRadio.checked = true;
                            WeatherService.setManualLocation(lat, lon);
                        }
                    }
                }

                // Ember - fast & calorie tracking companion (André, 2026-08-25). The switch shows/hides
                // the Ember page in the sidebar; the link opens the phone app to Add to Home Screen.
                // 2026-08-28 (André): the card is now openly in Settings instead of hidden behind the
                // 10-tap easter egg - Ember stays OFF in the sidebar by default (the toggle below), but
                // the toggle and the phone-install link are discoverable for anyone who wants to opt in.
                // Labelled experimental, since it hasn't been tested much yet.
                // Its sidebar switch is in "Show in the sidebar" (2026-10-21).
                SettingsSection {
                    id: emberSection
                    // Shown while Ember is on in "Show in the sidebar", like the Coach row and the
                    // Android app (André, 2026-10-22).
                    visible: Theme.emberEnabled
                    title: qsTr("Ember")
                    summary: qsTr("Phone install link · intervals.icu sync · food search key")
                    glyph: Icons.ember
                    expanded: root.sectionOpen("ember")
                    onToggleRequested: root.setSectionOpen("ember", !expanded)

                    RoundedSwitch {
                        text: qsTr("Also sync to intervals.icu")
                        checked: Theme.emberSyncIntervals
                        onToggled: Theme.emberSyncIntervals = checked
                    }
                    Text {
                        visible: Theme.emberSyncIntervals
                        text: qsTr("Daily calories, water, macros, fasting hours and coffees are pushed to your intervals.icu wellness (into the fields you already have).")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        width: parent.width
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        text: qsTr("Install on your phone")
                        color: Theme.text
                        font.pixelSize: Theme.fontSizeLabel
                        font.bold: true
                        topPadding: Theme.spacingSmall
                    }
                    Text {
                        text: qsTr("Open this link in your phone's browser, then Share → Add to Home Screen.")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                        width: parent.width
                        wrapMode: Text.WordWrap
                    }
                    Row {
                        width: parent.width
                        spacing: Theme.spacingSmall
                        RoundedTextField {
                            id: emberUrlField
                            width: parent.width - copyBtn.width - openBtn.width - Theme.spacingSmall * 2
                            text: Theme.emberInstallUrl
                            placeholderText: qsTr("https:// your Ember URL")
                            onEditingFinished: Theme.emberInstallUrl = text
                        }
                        RoundedButton {
                            id: copyBtn
                            text: qsTr("Copy")
                            onClicked: { emberUrlField.selectAll(); emberUrlField.copy(); emberUrlField.deselect() }
                        }
                        RoundedButton {
                            id: openBtn
                            text: qsTr("Open")
                            enabled: emberUrlField.text.length > 0
                            onClicked: Qt.openUrlExternally(emberUrlField.text)
                        }
                    }
                    // Food search (André, 2026-09-28): a personal USDA key lifts the shared demo key's
                    // limit. Open Food Facts needs no key.
                    Text {
                        text: qsTr("Food search")
                        color: Theme.text
                        font.pixelSize: Theme.fontSizeLabel
                        font.bold: true
                        topPadding: Theme.spacingSmall
                    }
                    Text {
                        text: qsTr("Generic foods come from USDA FoodData Central. Without your own key a shared demo key is used, limited to about 30 searches an hour. The key is free and stays on this computer.")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                        width: parent.width
                        wrapMode: Text.WordWrap
                    }
                    Row {
                        width: parent.width
                        spacing: Theme.spacingSmall
                        RoundedTextField {
                            id: usdaKeyField
                            width: parent.width - usdaGetBtn.width - Theme.spacingSmall
                            text: EmberFoodService.usdaApiKey
                            echoMode: TextInput.Password
                            placeholderText: qsTr("USDA API key (optional)")
                            onEditingFinished: EmberFoodService.usdaApiKey = text
                        }
                        RoundedButton {
                            id: usdaGetBtn
                            text: qsTr("Get a free key")
                            onClicked: Qt.openUrlExternally("https://fdc.nal.usda.gov/api-key-signup")
                        }
                    }
                }

                // --- Coach (v2 concept, 2026-08-21). Two independent toggles, per André's own
                // "can we have both with a toggle?" - each backend is real code, not a stub; the
                // zero-setup default (canned chat + bundled sample catalogue) works with nothing
                // configured here at all. See coachservice.h's own header comment for what "live"
                // actually requires (a small HTTP bridge in front of wahoo-systm-mcp's stdio MCP).
                SettingsSection {
                    id: coachSection
                    visible: DeviceService.coachEnabled
                    title: qsTr("Coach")
                    summary: qsTr("Load: %3 · replies: %1 · catalogue: %2")
                        .arg(CoachService.chatBackend === "claude" ? qsTr("Claude API") : qsTr("pre-written"))
                        .arg(CoachService.catalogueSource === "live" ? qsTr("live") : qsTr("bundled sample"))
                        .arg(CoachService.loadSource === "sommet" ? qsTr("Sommet") : qsTr("intervals.icu"))
                    glyph: Icons.coach
                    expanded: root.sectionOpen("coach")
                    onToggleRequested: root.setSectionOpen("coach", !expanded)

                    // Reworded 2026-08-26 (André: "claude, what do you mean with that text?") - the
                    // old single line crammed the mode, the key requirement, the subscription
                    // warning and the cost into one parenthetical. Same facts, split into a plain
                    // title + a caption, in user language rather than "chat backend".
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: qsTr("Chat with a real AI coach")
                        font.bold: true; font.pixelSize: Theme.fontSizeBody; color: Theme.text
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Off, the coach replies from a few pre-written answers. On, it " +
                                   "talks to Claude about your real training. This needs an API key " +
                                   "you create at console.anthropic.com — that's a developer key, " +
                                   "separate from a claude.ai subscription (your normal Claude login " +
                                   "won't work here), and it's billed separately, a few cents per chat.")
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: CoachService.chatBackend === "claude"
                            onToggled: CoachService.chatBackend = checked ? "claude" : "canned"
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: CoachService.chatBackend === "claude" ? qsTr("Claude API") : qsTr("Canned replies")
                            color: CoachService.chatBackend === "claude" ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Row {
                        visible: CoachService.chatBackend === "claude"
                        spacing: Theme.spacingSmall
                        RoundedTextField {
                            id: anthropicKeyField
                            width: 260
                            echoMode: TextInput.Password
                            placeholderText: CoachService.anthropicKeySet ? qsTr("Key saved (enter to replace)") : qsTr("Anthropic API key")
                        }
                        RoundedButton {
                            text: qsTr("Save")
                            enabled: anthropicKeyField.text.length > 0
                            onClicked: { CoachService.setAnthropicApiKey(anthropicKeyField.text); anthropicKeyField.text = "" }
                        }
                        RoundedButton {
                            text: qsTr("Clear")
                            visible: CoachService.anthropicKeySet
                            onClicked: CoachService.clearAnthropicApiKey()
                        }
                    }

                    // sync/05 (André 2026-11-18): choose the training-load source.
                    Item { width: 1; height: Theme.spacingSmall }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: qsTr("Training load from Sommet")
                        font.bold: true; font.pixelSize: Theme.fontSizeBody; color: Theme.text
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Off, fitness, fatigue and form come from intervals.icu when it is connected, " +
                                   "and from Sommet's own estimate when it isn't. On, always Sommet's estimate, " +
                                   "worked out from the moves in this app. Compare the two on the Coach page.")
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: CoachService.loadSource === "sommet"
                            onToggled: CoachService.loadSource = checked ? "sommet" : "intervals"
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: CoachService.loadSource === "sommet" ? qsTr("Sommet") : qsTr("intervals.icu")
                            color: CoachService.loadSource === "sommet" ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }

                    Item { width: 1; height: Theme.spacingSmall }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: qsTr("Workout catalogue: live wahoo-systm-mcp (vs. the bundled offline sample)")
                        font.bold: true; font.pixelSize: Theme.fontSizeBody; color: Theme.text
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: CoachService.catalogueSource === "live"
                            onToggled: CoachService.catalogueSource = checked ? "live" : "sample"
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: CoachService.catalogueSource === "live" ? qsTr("Live") : qsTr("Bundled sample (55 sessions)")
                            color: CoachService.catalogueSource === "live" ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Row {
                        visible: CoachService.catalogueSource === "live"
                        spacing: Theme.spacingSmall
                        RoundedTextField {
                            id: mcpUrlField
                            width: 320
                            text: CoachService.systmMcpUrl
                            placeholderText: qsTr("http://127.0.0.1:PORT/workouts")
                            onEditingFinished: CoachService.systmMcpUrl = text
                        }
                    }
                    Text {
                        visible: CoachService.lastError.length > 0
                        width: parent.width; wrapMode: Text.WordWrap
                        text: CoachService.lastError
                        color: Theme.error
                        font.pixelSize: Theme.fontSizeCaption
                    }
                }

                // --- Database (André 2026-09-20): where the user's data is kept + how it syncs across
                // devices. The user can point the database at any folder (their call); the server/NAS is
                // the only real cross-device sync (phone included) and always keeps a local copy.
                SettingsSection {
                    id: databaseSection
                    title: qsTr("Database")
                    summary: qsTr("Sync across devices: %1").arg(syncOn ? qsTr("on") : qsTr("off"))
                    // sommetSyncConfigured()/sommetSyncUrl() are methods, not properties - bound
                    // directly they handed QML the function itself ("Unable to assign a function",
                    // always-on Sync now / Stop syncing). Kept here and refreshed on its signal.
                    property bool syncOn: ActivityService.sommetSyncConfigured()
                    Connections {
                        target: ActivityService
                        function onSommetSyncConfiguredChanged() {
                            databaseSection.syncOn = ActivityService.sommetSyncConfigured()
                        }
                    }
                    glyph: Icons.sync
                    expanded: root.sectionOpen("database")
                    onToggleRequested: root.setSectionOpen("database", !expanded)

                    FolderDialog {
                        id: dbMoveDialog
                        title: qsTr("Choose where to keep your data")
                        onAccepted: {
                            var err = LocalFileService.moveDatabaseTo(selectedFolder)
                            if (err) { dbStatus.text = err; dbStatus.tone = "error" }
                            else { dbStatus.text = qsTr("Moved. Restart Sommet to use the new location.")
                                   dbStatus.tone = "success" }
                        }
                    }

                    // Where the data is kept
                    Text {
                        text: qsTr("Where your data is kept")
                        color: Theme.text; font.pixelSize: Theme.fontSizeLabel; font.bold: true
                        topPadding: Theme.spacingSmall
                    }
                    Text {
                        text: LocalFileService.databaseLocation
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                        width: parent.width; wrapMode: Text.WrapAnywhere
                    }
                    Text {
                        text: qsTr("Keep it here, or point it at any folder — including a synced one (Dropbox, Mega, Drive). A synced folder shares between your computers one at a time; it can't merge two at once, and phones can't use it. That's your call.")
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                        width: parent.width; wrapMode: Text.WordWrap
                    }
                    RoundedButton {
                        text: qsTr("Move to a folder…")
                        onClicked: dbMoveDialog.open()
                    }

                    // Sync across devices (server / NAS)
                    Text {
                        text: qsTr("Sync across devices")
                        color: Theme.text; font.pixelSize: Theme.fontSizeLabel; font.bold: true
                        topPadding: Theme.spacingMedium
                    }
                    Text {
                        text: qsTr("Your own server or NAS is the only way to sync your phone and computers together. A copy always stays on each device, so it keeps working offline.")
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeBody
                        width: parent.width; wrapMode: Text.WordWrap
                    }
                    RoundedTextField {
                        id: syncUrlField
                        width: parent.width
                        text: ActivityService.sommetSyncUrl()
                        placeholderText: qsTr("https:// your server (…/sommet/sync.php)")
                    }
                    RoundedTextField {
                        id: syncTokenField
                        width: parent.width
                        echoMode: TextInput.Password
                        placeholderText: qsTr("Access token")
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedButton {
                            text: qsTr("Test")
                            enabled: syncUrlField.text.length > 0 && syncTokenField.text.length > 0
                            onClicked: {
                                sommetSyncStatus.text = qsTr("Testing…"); sommetSyncStatus.tone = "working"
                                ActivityService.sommetSyncTest(syncUrlField.text, syncTokenField.text)
                            }
                        }
                        RoundedButton {
                            text: qsTr("Save")
                            enabled: syncUrlField.text.length > 0 && syncTokenField.text.length > 0
                            onClicked: {
                                ActivityService.setSommetSync(syncUrlField.text, syncTokenField.text)
                                sommetSyncStatus.text = qsTr("Saved."); sommetSyncStatus.tone = "success"
                            }
                        }
                        RoundedButton {
                            text: qsTr("Sync now")
                            enabled: databaseSection.syncOn
                            onClicked: {
                                sommetSyncStatus.text = qsTr("Syncing…"); sommetSyncStatus.tone = "working"
                                ActivityService.sommetSyncNow()
                            }
                        }
                    }
                    RoundedButton {
                        visible: databaseSection.syncOn
                        text: qsTr("Stop syncing")
                        onClicked: {
                            ActivityService.setSommetSync("", "")
                            syncUrlField.text = ""; syncTokenField.text = ""
                            sommetSyncStatus.text = qsTr("Stopped syncing."); sommetSyncStatus.tone = "success"
                        }
                    }
                    // sync/14: after pointing Sommet Sync at another server (or turning it off),
                    // what the light library left only on the previous one is copied over at
                    // each sync. Same words and warning style as Android's Settings.
                    Column {
                        id: rescueBox
                        readonly property int remaining: ActivityService.sommetRescueLeft
                        property bool confirming: false
                        visible: remaining > 0
                        width: parent.width
                        spacing: Theme.spacingSmall
                        StatusNote {
                            width: parent.width
                            tone: "warning"
                            closable: false
                            text: {
                                const server = ActivityService.sommetRescueServer
                                if (databaseSection.syncOn)
                                    return rescueBox.remaining === 1
                                        ? qsTr("1 older activity is still only on your previous server (%1). Keep it running: Sommet copies it to the new one at each sync.").arg(server)
                                        : qsTr("%1 older activities are still only on your previous server (%2). Keep it running: Sommet copies them to the new one at each sync.").arg(rescueBox.remaining).arg(server)
                                return rescueBox.remaining === 1
                                    ? qsTr("1 older activity is only on your previous server (%1). Set up a server again and Sommet copies it over.").arg(server)
                                    : qsTr("%1 older activities are only on your previous server (%2). Set up a server again and Sommet copies them over.").arg(rescueBox.remaining).arg(server)
                            }
                        }
                        RoundedButton {
                            visible: !rescueBox.confirming
                            text: qsTr("Forget the previous server")
                            onClicked: rescueBox.confirming = true
                        }
                        Text {
                            visible: rescueBox.confirming
                            text: rescueBox.remaining === 1
                                  ? qsTr("The activity keeps its details here but loses its map and original file. Forget the previous server?")
                                  : qsTr("The %1 activities keep their details here but lose their map and original file. Forget the previous server?").arg(rescueBox.remaining)
                            color: Theme.text; font.pixelSize: Theme.fontSizeBody
                            width: parent.width; wrapMode: Text.WordWrap
                        }
                        Row {
                            visible: rescueBox.confirming
                            spacing: Theme.spacingSmall
                            RoundedButton {
                                text: qsTr("Forget")
                                onClicked: { ActivityService.forgetPreviousServer(); rescueBox.confirming = false }
                            }
                            RoundedButton {
                                text: qsTr("Keep")
                                onClicked: rescueBox.confirming = false
                            }
                        }
                    }

                    // What this computer keeps (sync/13, André 2026-11-20: "the average joe don't
                    // want 4000 activities on his pc... a freak like me MAY want everything
                    // offline, but that should be an option"). Every activity stays in the list;
                    // "Last 90 days" leaves older Tracks and original files on the server once it
                    // holds them, and loads them when one is opened.
                    Text {
                        visible: databaseSection.syncOn || ConnectionsService.intervalsIcuConnected
                        text: qsTr("Keep on this computer")
                        color: Theme.text; font.pixelSize: Theme.fontSizeLabel; font.bold: true
                        topPadding: Theme.spacingMedium
                    }
                    Text {
                        visible: databaseSection.syncOn || ConnectionsService.intervalsIcuConnected
                        text: qsTr("Every activity stays in your list. With \"Last 90 days\", the maps and original files of older activities stay on your server (or intervals.icu) and load when you open one.")
                        color: Theme.mutedText; font.pixelSize: Theme.fontSizeCaption
                        width: parent.width; wrapMode: Text.WordWrap
                    }
                    RoundedComboBox {
                        id: originalsCombo
                        visible: databaseSection.syncOn || ConnectionsService.intervalsIcuConnected
                        width: 260
                        readonly property var _keys: ["nas", "device"]
                        model: [qsTr("Last 90 days"), qsTr("Everything")]
                        currentIndex: Math.max(0, _keys.indexOf(ActivityService.originalsLocation()))
                        onActivated: (i) => ActivityService.setOriginalsLocation(_keys[i])
                    }
                    Text {
                        visible: originalsCombo.visible && originalsCombo.currentIndex === 0
                        text: qsTr("Space for older activities you open: %1").arg(
                                  cacheSlider.value >= 1000 ? qsTr("%1 GB").arg((cacheSlider.value / 1000).toFixed(1))
                                                            : qsTr("%1 MB").arg(cacheSlider.value))
                        color: Theme.text; font.pixelSize: Theme.fontSizeBody
                    }
                    RoundedSlider {
                        id: cacheSlider
                        visible: originalsCombo.visible && originalsCombo.currentIndex === 0
                        width: 260
                        from: 100; to: 2000; stepSize: 100
                        value: ActivityService.libraryCacheMb()
                        onMoved: ActivityService.setLibraryCacheMb(value)
                    }

                    // sync/13 option 7b: map tiles around recent activities, for offline use.
                    SidebarSwitch {
                        title: qsTr("Keep maps of the last 90 days offline")
                        description: TileCacheService.corridorRunning
                            ? qsTr("Downloading map tiles: %1 of %2").arg(TileCacheService.corridorDone).arg(TileCacheService.corridorTotal)
                            : qsTr("Downloads the map around every activity of the last 90 days, so those maps show without a connection. Uses part of the map cache (500 MB).")
                        checked: TileCacheService.keepRecentTiles
                        onToggled: (on) => {
                            TileCacheService.keepRecentTiles = on
                            if (on) ActivityService.collectRecentTracks(90)
                        }
                    }

                    // Results as notes (desktop picks #7).
                    StatusNote {
                        id: sommetSyncStatus
                        width: parent.width
                    }
                    StatusNote {
                        id: dbStatus
                        width: parent.width
                    }

                    Connections {
                        target: ActivityService
                        function onSommetSyncTestResult(ok, message) {
                            sommetSyncStatus.text = message
                            sommetSyncStatus.tone = ok ? "success" : "error"
                        }
                        function onSommetSyncFinished(pulled, pushed) {
                            sommetSyncStatus.text = qsTr("Synced: %1 received, %2 sent.").arg(pulled).arg(pushed)
                            sommetSyncStatus.tone = "success"
                        }
                        function onSommetSyncError(message) {
                            sommetSyncStatus.text = qsTr("Sync problem: %1").arg(message)
                            sommetSyncStatus.tone = "error"
                        }
                    }
                }

                // --- Suunto Apps Catalog ---
                SettingsSection {
                    id: catalogSection
                    title: qsTr("Suunto Apps Catalog")
                    summary: root.catalogChecking ? ""
                        : root.catalogImported
                          ? qsTr("Imported - %1 apps available").arg(root.catalogEntries)
                          : qsTr("Not imported - only apps you create are available")
                    glyph: Icons.download
                    expanded: root.sectionOpen("catalog")
                    onToggleRequested: root.setSectionOpen("catalog", !expanded)

                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("The official catalog of ~13,100 pre-compiled Suunto Apps - " +
                                    "interval timers, HR-zone displays, and thousands of " +
                                    "Movescount-era community apps. This app never ships or " +
                                    "downloads it (most of it is other people's own work, not " +
                                    "ours to redistribute) - import your own copy from your own " +
                                    "SuuntoLink installation instead. Suunto stopped updating " +
                                    "this file when Movescount was retired, so any copy you have " +
                                    "is the same copy - there's nothing to keep up to date. " +
                                    "If you don't import it, you'll still have every app you " +
                                    "create yourself in the Workout Builder - you just won't " +
                                    "have this existing catalog to browse and install from too.")
                    }

                    Row {
                        spacing: Theme.spacingSmall
                        visible: !root.catalogChecking
                        Icon {
                            visible: root.catalogImported
                            glyph: Icons.checkCircle
                            size: 16
                            color: Theme.success
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeLabel
                            text: root.catalogImported
                                  ? qsTr("Imported - %1 apps available").arg(root.catalogEntries)
                                  : qsTr("Not imported - only apps you create are available")
                        }
                    }

                    Text {
                        visible: root.catalogError.length > 0
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.error
                        font.pixelSize: Theme.fontSizeCaption
                        text: root.catalogError
                    }

                    RoundedButton {
                        text: root.catalogImported ? qsTr("Import a different copy")
                                                    : qsTr("Import Catalog")
                        enabled: !root.catalogImporting && !root.catalogChecking
                        onClicked: catalogFileDialog.open()
                    }
                }

                // --- Experimental Features. Real decision, 2026-08-11 (André, after a live BLE
                // session that same night hit real reliability trouble - see HANDOFF.md Milestone
                // 7 items 16-19): Bluetooth stays real, but opt-in and clearly labeled as still
                // being hardened, rather than part of the default cable-first Home experience.
                // "By default, only cable" - this toggle is what switches Home's own Bluetooth
                // section (HomePage.qml) on, off by default, persisted like Testing mode above. ---
                // The six sidebar-menu switches moved to "Show in the sidebar" (2026-10-21).
                SettingsSection {
                    id: experimentalSection
                    title: qsTr("Experimental features")
                    summary: qsTr("Mark synced workouts: %1")
                        .arg((DeviceService.markSyncedEnabled ? qsTr("on") : qsTr("off")))
                    glyph: Icons.watch
                    expanded: root.sectionOpen("experimental")
                    onToggleRequested: root.setSectionOpen("experimental", !expanded)

                    // Bluetooth has no switch any more: it is always on (André, 2026-11-21: "let's
                    // make bluetooth always available, if it doesn't work this way people tell us").

                    // --- Linux only: keep Bluetooth privacy on. A fallback since 2026-11-25:
                    // Sommet now completes a Linux pairing on the watch itself
                    // (tools/ble_bond_fix.py, watch-protocol/09) and never touches the computer
                    // (André: "linking a watch should never affect the system", then "b": the
                    // switch stays, off). It is the system's own setting (tools/bt_privacy.py
                    // set_always): changing it asks for the password once, here, and restarts
                    // Bluetooth. Off by default: a Bluetooth mouse or keyboard paired before may
                    // need pairing again. ---
                    Column {
                        id: btPrivacy
                        visible: Qt.platform.os === "linux"
                        width: parent.width
                        spacing: Theme.spacingSmall
                        property bool always: false
                        property bool busy: false
                        property string note: ""
                        function ask(method, body) {
                            const xhr = new XMLHttpRequest()
                            xhr.onreadystatechange = function () {
                                if (xhr.readyState !== XMLHttpRequest.DONE) return
                                btPrivacy.busy = false
                                let r = null
                                try { r = JSON.parse(xhr.responseText) } catch (e) { r = null }
                                if (!r) { btPrivacy.note = qsTr("No answer from Sommet's helper."); return }
                                btPrivacy.always = !!r.always
                                if (method === "POST")
                                    btPrivacy.note = r.ok ? "" : r.error === "cancelled" ? ""
                                        : qsTr("Couldn't change it: %1").arg(r.error || "")
                            }
                            xhr.open(method, "http://127.0.0.1:8766/api/ble/privacy")
                            if (body) xhr.setRequestHeader("Content-Type", "application/json")
                            xhr.send(body ? JSON.stringify(body) : null)
                        }
                        Component.onCompleted: if (visible) ask("GET", null)
                        Item { width: 1; height: Theme.spacingSmall }
                        Text {
                            text: qsTr("Keep Bluetooth privacy on")
                            font.bold: true
                            font.pixelSize: Theme.fontSizeBody
                            color: Theme.text
                            width: parent.width
                            wrapMode: Text.WordWrap
                        }
                        Text {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            text: qsTr("Only for a watch that keeps forgetting this computer " +
                                       "after pairing. Sommet sets a new pairing up on the watch " +
                                       "by itself, so most people never need this. Turning it on " +
                                       "changes a system setting: your computer asks for your " +
                                       "password once, and Bluetooth restarts. A Bluetooth mouse " +
                                       "or keyboard paired before may need pairing again. Then " +
                                       "pair the watch again.")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                        Row {
                            spacing: Theme.spacingSmall
                            RoundedSwitch {
                                anchors.verticalCenter: parent.verticalCenter
                                enabled: !btPrivacy.busy
                                checked: btPrivacy.always
                                Accessible.name: qsTr("Keep Bluetooth privacy on")
                                onToggled: {
                                    btPrivacy.busy = true
                                    btPrivacy.note = ""
                                    btPrivacy.ask("POST", { always: checked })
                                    // Shows the real state again once the answer is in (a
                                    // cancelled prompt leaves it as it was).
                                    checked = Qt.binding(() => btPrivacy.always)
                                }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: btPrivacy.busy ? qsTr("Type your password in the system window…")
                                    : btPrivacy.always ? qsTr("On") : qsTr("Off")
                                color: btPrivacy.always && !btPrivacy.busy ? Theme.primary : Theme.mutedText
                                font.pixelSize: Theme.fontSizeBody
                            }
                        }
                        StatusNote {
                            width: parent.width
                            text: btPrivacy.note
                            tone: "error"
                        }
                    }

                    // --- Mark synced workouts. Opt-in, OFF by default (André, 2026-08-16).
                    // Writes the watch's own per-move synced flag after this app reads a
                    // workout, so the official Suunto app / SuuntoLink treat it as already
                    // synced. Deliberately spells out the tradeoff so nobody turns it on
                    // without understanding the data-loss risk. ---
                    Item { width: 1; height: Theme.spacingSmall }
                    Text {
                        text: qsTr("Mark synced workouts as synced for Suunto app and SuuntoLink")
                        font.bold: true
                        font.pixelSize: Theme.fontSizeBody
                        color: Theme.text
                        width: parent.width
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: qsTr("Once a workout has been read here, tell the watch it is already " +
                                    "synced. This avoids duplicated workouts in the Suunto app and " +
                                    "SuuntoLink - but it also means the workout can no longer be " +
                                    "retrieved again from the watch if the Suunto app fails to keep " +
                                    "it. Leave off unless you understand this tradeoff.")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: DeviceService.markSyncedEnabled
                            onToggled: DeviceService.markSyncedEnabled = checked
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: DeviceService.markSyncedEnabled ? qsTr("On") : qsTr("Off")
                            color: DeviceService.markSyncedEnabled ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }
                }

                // --- Testing mode. Real request, 2026-08-11 (André): "add on feature on settings:
                // testing mode, where it simulates that an ambit 3 is connected, so people can test
                // it without the watch. for usability could be cool." Then, same day: "put it on the
                // bottom of the site before the about... opens a window and we can choose device,
                // based on all the characteristics we already know...always linked..and we add the
                // garmin etrex".
                //
                // "Always linked" is what makes this worth having rather than a mock: the Suunto
                // devices come from the generated capability table and the eTrex from a real folder
                // tree, so every page runs its normal code - the same decoder, encoder, round-trip
                // guard and GPX reader hardware goes through. Edits land on a sample device and are
                // thrown away when the app closes; nothing reaches a real one.
                SettingsSection {
                    id: testingSection
                    title: qsTr("Testing mode")
                    summary: DeviceService.demoMode
                        ? qsTr("On - showing %1").arg(DeviceService.demoDeviceName || qsTr("a sample device"))
                        : qsTr("Off")
                    glyph: Icons.watch
                    expanded: root.sectionOpen("testing")
                    onToggleRequested: root.setSectionOpen("testing", !expanded)

                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: qsTr("Pretend a device is connected, so you can look around the app " +
                                    "without one. Changes are made to a sample device and " +
                                    "forgotten when you close the app - nothing is written to a " +
                                    "real one.")
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeBody
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        RoundedSwitch {
                            anchors.verticalCenter: parent.verticalCenter
                            checked: DeviceService.demoMode
                            onToggled: DeviceService.setDemoMode(checked, "")
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            // The device's name is the status: "On" alone would leave the one
                            // thing you actually want confirmed - which device - unsaid.
                            text: DeviceService.demoMode
                                  ? qsTr("On - showing %1").arg(DeviceService.demoDeviceName
                                                                || qsTr("a sample device"))
                                  : qsTr("Off")
                            color: DeviceService.demoMode ? Theme.primary : Theme.mutedText
                            font.pixelSize: Theme.fontSizeBody
                        }
                    }
                    Row {
                        spacing: Theme.spacingSmall
                        visible: DeviceService.demoMode
                        RoundedButton {
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("Change device")
                            onClicked: demoPicker.open()
                        }
                    }

                    DemoDevicePicker {
                        id: demoPicker
                        // Sized from the window, not from this row (it takes its height from
                        // its parent) - same as the account dialogs below.
                        parent: Overlay.overlay
                        current: DeviceService.demoVariant
                        onDeviceChosen: (variant) => DeviceService.setDemoMode(true, variant)
                    }
                }

                SettingsSection {
                    id: devicesSection
                    visible: HomeViewModel.isGarmin
                    title: qsTr("Supported devices")
                    summary: qsTr("What Sommet can read, and how it connects")
                    glyph: Icons.settings
                    expanded: root.sectionOpen("devices")
                    onToggleRequested: root.setSectionOpen("devices", !expanded)

                    Row {
                        spacing: 6
                        Rectangle {
                            width: 8; height: 8; radius: 4
                            anchors.verticalCenter: parent.verticalCenter
                            color: Theme.mutedText
                        }
                        Text {
                            text: qsTr("Suunto Ambit 3 (USB, via the local backend)")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeLabel
                        }
                    }
                    Row {
                        spacing: 6
                        Rectangle {
                            width: 8; height: 8; radius: 4
                            anchors.verticalCenter: parent.verticalCenter
                            color: Theme.success
                        }
                        Text {
                            text: qsTr("Garmin eTrex — connected (%1)").arg(GarminService.model)
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeLabel
                        }
                    }
                }

                // --- About ---
                SettingsSection {
                    id: aboutSection
                    title: qsTr("About")
                    summary: UpdateService.available
                             ? qsTr("Sommet v%1 · %2 is ready").arg(UpdateService.currentVersion).arg(UpdateService.latestVersion)
                             : qsTr("Sommet v") + Qt.application.version
                    showDivider: false
                    expanded: root.sectionOpen("about")
                    onToggleRequested: root.setSectionOpen("about", !expanded)

                    // The Sommet "Peak" mark (SommetMark.qml) paired with the version + tagline -
                    // same mark as the window/app icon. Tagline moved here 2026-08-14 when the
                    // General card was removed (André); it identifies the app for the average
                    // user, while the old backend status/address it shared was developer-only.
                    Row {
                        spacing: Theme.spacingMedium
                        // Use the exact raster app icon the Dock/window uses (setWindowIcon,
                        // packaging/icon.png) so the About mark can't diverge from it - the
                        // pure-QML SommetMark Canvas rendered its dashed sync ring differently
                        // at this small size, which read as "wrong icon" next to the Dock.
                        Image {
                            source: "qrc:/qt/qml/SommetUi/packaging/icon.png"
                            width: 46; height: 46
                            sourceSize.width: 92; sourceSize.height: 92
                            smooth: true
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Column {
                            id: aboutBlock
                            anchors.verticalCenter: parent.verticalCenter
                            // The Ember easter egg (10 taps here) was retired 2026-08-28: the Ember
                            // card is now openly in Settings as an experimental toggle, so the
                            // version label is just a plain label again.
                            Text {
                                id: versionLabel
                                text: qsTr("Sommet v") + Qt.application.version
                                color: Theme.text
                                font.pixelSize: Theme.fontSizeBody
                                font.bold: true
                            }
                            Text {
                                text: qsTr("Sommet — for Suunto Ambit")
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeBody
                            }
                        }
                    }

                    // Updates (André, 2026-11-03, 🟣124): is there a newer Sommet on GitHub?
                    UpdateNotice {
                        width: parent.width
                        closable: false
                        maxHighlights: 8
                    }
                    StatusNote {
                        width: Math.min(implicitWidth, parent.width)
                        closable: false
                        tone: UpdateService.checking ? "working"
                              : UpdateService.state === "error" ? "error" : "success"
                        text: UpdateService.checking ? qsTr("Checking for a newer version…")
                              : UpdateService.state === "error"
                                ? qsTr("Couldn't reach GitHub to check. Try again later.")
                              : UpdateService.state === "upToDate"
                                ? qsTr("You have the newest version.")
                              : ""
                    }
                    Row {
                        spacing: Theme.spacingMedium
                        RoundedButton {
                            text: qsTr("Check for updates")
                            busy: UpdateService.checking
                            onClicked: UpdateService.check()
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: UpdateService.lastChecked.length > 0
                            text: qsTr("Last checked %1").arg(UpdateService.lastChecked)
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeCaption
                        }
                    }
                    RoundedSwitch {
                        text: qsTr("Check for a new version once a day")
                        checked: UpdateService.autoCheck
                        onToggled: UpdateService.autoCheck = checked
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Asks GitHub which Sommet version is the newest. Nothing about " +
                                    "you or your watches is sent.")
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Independent, unofficial software: not affiliated with, " +
                                    "endorsed by or supported by Suunto or Garmin. Suunto, " +
                                    "Ambit, Traverse, Kailash, Garmin and eTrex are trademarks of " +
                                    "their respective owners, used here only to describe " +
                                    "compatibility.")
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        // Matches LICENSE at the repo root and docs/reference/credits.md.
                        text: qsTr("Licensed under the GNU GPLv3 and provided as is, without " +
                                    "warranty. Built with Qt 6 (LGPLv3). Map data © OpenStreetMap " +
                                    "contributors (ODbL), tiles by CyclOSM and OpenStreetMap " +
                                    "France; weather by Open-Meteo (CC BY 4.0); icons by Google " +
                                    "Material Symbols (Apache 2.0).")
                    }
                    // The full credits list lives on GitHub; the tablet app opens the same page
                    // (André, 2026-11-03).
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("Built on work by openambit, opensportsync, marguslt and " +
                                    "many others.")
                    }
                    RoundedButton {
                        text: qsTr("Credits and licenses")
                        onClicked: Qt.openUrlExternally(
                            "https://github.com/skinnie/sommet/blob/main/docs/reference/credits.md")
                    }
                }
            }
        }


        ThemedDialog {
            id: intervalsIcuDialog
            title: qsTr("Intervals.icu")
            modal: true
            // Declared inside the scrolled content Column, so centerIn:parent lands at that
            // Column's off-screen origin ("nothing happens", André 2026-08-16). Center on the
            // window overlay instead - same fix as HomePage's passkey dialog.
            parent: Overlay.overlay
            anchors.centerIn: Overlay.overlay
            standardButtons: Dialog.Close

            onOpened: {
                athleteIdField.text = ConnectionsService.intervalsIcuAthleteId
                apiKeyField.text = ConnectionsService.intervalsIcuConnected
                    ? ConnectionsService.intervalsIcuApiKey() : ""
            }

            Column {
                width: 320
                spacing: Theme.spacingSmall

                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                    text: qsTr("Athlete ID and API key from intervals.icu → Settings → " +
                                "Developer Settings. Stored locally on this computer, not " +
                                "sent anywhere except intervals.icu itself.")
                }
                RoundedTextField {
                    id: athleteIdField
                    width: parent.width
                    placeholderText: qsTr("Athlete ID (e.g. i12345)")
                }
                RoundedTextField {
                    id: apiKeyField
                    width: parent.width
                    placeholderText: qsTr("API key")
                    echoMode: TextInput.Password
                }
                Row {
                    spacing: Theme.spacingSmall
                    RoundedButton {
                        text: qsTr("Save")
                        enabled: athleteIdField.text.length > 0 && apiKeyField.text.length > 0
                        onClicked: {
                            ConnectionsService.saveIntervalsIcu(athleteIdField.text, apiKeyField.text)
                            intervalsIcuDialog.close()
                        }
                    }
                    RoundedButton {
                        text: qsTr("Disconnect")
                        visible: ConnectionsService.intervalsIcuConnected
                        onClicked: {
                            ConnectionsService.disconnectIntervalsIcu()
                            intervalsIcuDialog.close()
                        }
                    }
                }
                // --- Sync options (André, 2026-08-18): the intervals.icu "sync menu" - pick
                // what to import/export per data type, then "Sync now" runs the enabled ones.
                // Manual + toggles, not background. Shown once connected.
                Column {
                    visible: ConnectionsService.intervalsIcuConnected
                    width: parent.width
                    spacing: Theme.spacingSmall

                    Rectangle { width: parent.width; height: 1; color: Qt.rgba(Theme.mutedText.r, Theme.mutedText.g, Theme.mutedText.b, 0.25) }

                    Text {
                        text: qsTr("Sync options")
                        font.bold: true
                        color: Theme.text
                        font.pixelSize: Theme.fontSizeLabel
                    }

                    // One reusable toggle row (label + switch).
                    component SyncToggle: Row {
                        width: parent.width
                        property alias label: rowLabel.text
                        property bool value: false
                        signal toggled(bool checked)
                        Text {
                            id: rowLabel
                            width: parent.width - sw.width - Theme.spacingSmall
                            wrapMode: Text.WordWrap
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeCaption
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        RoundedSwitch {
                            id: sw
                            anchors.verticalCenter: parent.verticalCenter
                            checked: parent.value
                            onToggled: parent.toggled(checked)
                        }
                    }

                    SyncToggle {
                        label: qsTr("Import gear (bikes, shoes, parts)")
                        value: ConnectionsService.syncImportGear
                        onToggled: (checked) => ConnectionsService.syncImportGear = checked
                    }
                    SyncToggle {
                        label: qsTr("Keep the watch's activity level in sync")
                        value: ConnectionsService.syncActivityLevel
                        onToggled: (checked) => ConnectionsService.syncActivityLevel = checked
                    }
                    SyncToggle {
                        label: qsTr("Write my profile to the watch (weight, height, HR, class)")
                        value: ConnectionsService.syncStatsToWatch
                        onToggled: (checked) => ConnectionsService.syncStatsToWatch = checked
                    }

                    SyncToggle {
                        label: qsTr("Import activities into the app (Zwift, manual, other devices)")
                        value: ConnectionsService.syncImportActivities
                        onToggled: (checked) => ConnectionsService.syncImportActivities = checked
                    }
                    // How far back the import reaches - the user's call (André: "let user decide").
                    Row {
                        width: parent.width
                        visible: ConnectionsService.syncImportActivities
                        spacing: Theme.spacingSmall
                        Text {
                            text: qsTr("Import range")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeCaption
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        RoundedComboBox {
                            id: importRange
                            width: 150
                            anchors.verticalCenter: parent.verticalCenter
                            model: [qsTr("Last 30 days"), qsTr("Last 90 days"), qsTr("Everything")]
                            // Map selection <-> days (0 = everything).
                            function daysFor(i) { return i === 0 ? 30 : (i === 1 ? 90 : 0) }
                            function indexFor(d) { return d === 30 ? 0 : (d === 90 ? 1 : 2) }
                            currentIndex: indexFor(ConnectionsService.syncImportDays)
                            onActivated: (i) => ConnectionsService.syncImportDays = daysFor(i)
                        }
                    }

                    // Export scope (André, 2026-08-24): which activities push TO intervals.icu.
                    // Activities that came FROM intervals (Suunto/Garmin/Strava imports) are never
                    // re-exported. A watch move carries its logged Suunto App streams; eTrex is GPX.
                    Row {
                        width: parent.width
                        spacing: Theme.spacingSmall
                        Text {
                            text: qsTr("Export activities to intervals.icu")
                            color: Theme.text
                            font.pixelSize: Theme.fontSizeBody
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - exportScopeCombo.width - Theme.spacingSmall
                            wrapMode: Text.WordWrap
                        }
                        RoundedComboBox {
                            id: exportScopeCombo
                            width: 190
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property var _keys: ["manual", "suunto", "etrex", "all"]
                            model: [qsTr("Only when I choose"),
                                    qsTr("All Suunto activities"),
                                    qsTr("eTrex activities"),
                                    qsTr("All activities")]
                            currentIndex: Math.max(0, _keys.indexOf(ConnectionsService.exportScope))
                            onActivated: (i) => ConnectionsService.exportScope = _keys[i]
                        }
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("“Only when I choose” exports per-activity from each " +
                                   "activity's Upload tab. The others auto-export on sync. " +
                                   "Activities imported from intervals are never sent back.")
                    }

                    RoundedButton {
                        width: parent.width
                        enabled: !GearService.loading && !ActivityService.loading
                        busy: GearService.loading || ActivityService.loading
                        text: qsTr("Sync now")
                        onClicked: root.intervalsSyncNow()
                    }

                    Text {
                        id: syncStatus
                        width: parent.width
                        visible: text.length > 0
                        wrapMode: Text.WordWrap
                        color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: ""
                    }
                    Connections {
                        target: GearService
                        function onImportFinished(count) {
                            root.syncAppend(qsTr("Gear"), true, qsTr("%1 item(s)").arg(count))
                        }
                        function onLastErrorChanged() {
                            if (GearService.lastError.length > 0)
                                root.syncAppend(qsTr("Gear"), false, GearService.lastError)
                        }
                    }
                    Connections {
                        target: ActivityService
                        function onImportFinished(count) {
                            root.syncAppend(qsTr("Activities"), true, qsTr("%1 imported").arg(count))
                        }
                        function onImportError(message) {
                            root.syncAppend(qsTr("Activities"), false, message)
                        }
                        function onExportFinished(uploaded, failed) {
                            root.syncAppend(qsTr("Export"), failed === 0,
                                failed === 0 ? qsTr("%1 uploaded").arg(uploaded)
                                             : qsTr("%1 uploaded, %2 failed").arg(uploaded).arg(failed))
                        }
                        function onExportError(message) {
                            root.syncAppend(qsTr("Export"), false, message)
                        }
                    }
                }
            }
        }

        ThemedDialog {
            id: garminDialog
            title: qsTr("Garmin Connect")
            modal: true
            parent: Overlay.overlay
            anchors.centerIn: Overlay.overlay
            standardButtons: Dialog.Close

            // Close the dialog once a login succeeds (ConnectionsService flips connected).
            Connections {
                target: ConnectionsService
                function onGarminChanged() {
                    if (ConnectionsService.garminConnected) garminDialog.gStatus = ""
                }
            }
            Connections {
                target: WeightService
                function onChanged() {
                    if (!WeightService.loading && WeightService.lastError.length > 0)
                        garminDialog.gStatus = WeightService.lastError
                }
            }
            property string gStatus: ""

            Column {
                width: 340
                spacing: Theme.spacingSmall

                Text {
                    width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                    text: ConnectionsService.garminConnected
                        ? qsTr("Signed in as %1. Garmin provides weight (Index scale), health, " +
                               "and activity import/export.").arg(ConnectionsService.garminEmail)
                        : qsTr("Your password is used once to sign in; only a login token is kept " +
                               "afterwards. Add the 2FA code if your account uses it.")
                }
                RoundedTextField {
                    id: gEmailField; width: parent.width
                    visible: !ConnectionsService.garminConnected
                    placeholderText: qsTr("Garmin email")
                }
                RoundedTextField {
                    id: gPassField; width: parent.width
                    visible: !ConnectionsService.garminConnected
                    placeholderText: qsTr("Password"); echoMode: TextInput.Password
                }
                RoundedTextField {
                    id: gMfaField; width: 160
                    visible: !ConnectionsService.garminConnected
                    placeholderText: qsTr("2FA code (if any)")
                }
                Row {
                    spacing: Theme.spacingSmall
                    RoundedButton {
                        visible: !ConnectionsService.garminConnected
                        busy: WeightService.loading
                        text: qsTr("Sign in")
                        enabled: !WeightService.loading && gEmailField.text.length > 0
                                 && gPassField.text.length > 0
                        onClicked: {
                            garminDialog.gStatus = ""
                            WeightService.garminLogin(gEmailField.text, gPassField.text, gMfaField.text)
                        }
                    }
                    RoundedButton {
                        visible: ConnectionsService.garminConnected
                        text: qsTr("Disconnect")
                        onClicked: { ConnectionsService.disconnectGarmin(); garminDialog.close() }
                    }
                }
                Text {
                    width: parent.width; wrapMode: Text.WordWrap; color: Theme.error
                    font.pixelSize: Theme.fontSizeCaption
                    visible: garminDialog.gStatus.length > 0
                    text: garminDialog.gStatus
                }

                // Garmin sync options (shown once connected) - parallels intervals' sync menu.
                Column {
                    width: parent.width
                    visible: ConnectionsService.garminConnected
                    spacing: Theme.spacingSmall
                    Rectangle { width: parent.width; height: 1
                        color: Qt.rgba(Theme.mutedText.r, Theme.mutedText.g, Theme.mutedText.b, 0.25) }
                    Text { text: qsTr("Sync options"); font.bold: true; color: Theme.text
                           font.pixelSize: Theme.fontSizeLabel }
                    Row {
                        width: parent.width
                        Text { text: qsTr("Import activities from Garmin"); color: Theme.text
                               font.pixelSize: Theme.fontSizeCaption
                               width: parent.width - giSw.width - Theme.spacingSmall
                               wrapMode: Text.WordWrap; anchors.verticalCenter: parent.verticalCenter }
                        RoundedSwitch { id: giSw; anchors.verticalCenter: parent.verticalCenter
                            checked: ConnectionsService.garminImportActivities
                            onToggled: ConnectionsService.garminImportActivities = checked }
                    }
                    Row {
                        width: parent.width; spacing: Theme.spacingSmall
                        Text { text: qsTr("Export activities to Garmin"); color: Theme.text
                               font.pixelSize: Theme.fontSizeCaption
                               width: parent.width - garminExpCombo.width - Theme.spacingSmall
                               wrapMode: Text.WordWrap; anchors.verticalCenter: parent.verticalCenter }
                        RoundedComboBox {
                            id: garminExpCombo
                            width: 170
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property var _keys: ["manual", "suunto", "etrex", "all"]
                            model: [qsTr("Only when I choose"), qsTr("All Suunto activities"),
                                    qsTr("eTrex activities"), qsTr("All activities")]
                            currentIndex: Math.max(0, _keys.indexOf(ConnectionsService.garminExportScope))
                            onActivated: (i) => ConnectionsService.garminExportScope = _keys[i]
                        }
                    }
                    RoundedButton {
                        width: parent.width
                        enabled: !ActivityService.loading
                        busy: ActivityService.loading
                        text: qsTr("Sync Garmin now")
                        onClicked: {
                            var scope = ConnectionsService.garminExportScope
                            if (ConnectionsService.garminImportActivities)
                                ActivityService.importFromGarmin(0)
                            if (scope === "suunto" || scope === "all")
                                ActivityService.exportToGarmin()
                            if (scope === "etrex" || scope === "all")
                                ActivityService.exportActivitiesToGarmin(GarminService.activities)
                        }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        text: qsTr("“Only when I choose” exports per-activity from each activity's " +
                                   "Upload tab. Weight, body composition, health and sleep from " +
                                   "Garmin sync automatically — see the Weight and Health pages. " +
                                   "Don't also import Garmin activities via intervals.icu (dupes).")
                    }
                }
            }
        }

        ThemedDialog {
            id: runalyzeDialog
            title: qsTr("Runalyze")
            modal: true
            // Nested in the scrolled Column - center on the window overlay so it isn't
            // positioned at the Column's off-screen origin (André, 2026-08-16).
            parent: Overlay.overlay
            anchors.centerIn: Overlay.overlay
            standardButtons: Dialog.Close

            onOpened: {
                runalyzeApiKeyField.text = ConnectionsService.runalyzeConnected
                    ? ConnectionsService.runalyzeApiKey() : ""
            }

            Column {
                width: 320
                spacing: Theme.spacingSmall

                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                    text: qsTr("API key from your Runalyze account. Stored locally on " +
                                "this computer, not sent anywhere except runalyze.com " +
                                "itself.")
                }
                RoundedTextField {
                    id: runalyzeApiKeyField
                    width: parent.width
                    placeholderText: qsTr("API key")
                    echoMode: TextInput.Password
                }
                Row {
                    spacing: Theme.spacingSmall
                    RoundedButton {
                        text: qsTr("Save")
                        enabled: runalyzeApiKeyField.text.length > 0
                        onClicked: {
                            ConnectionsService.saveRunalyze(runalyzeApiKeyField.text)
                            runalyzeDialog.close()
                        }
                    }
                    RoundedButton {
                        text: qsTr("Disconnect")
                        visible: ConnectionsService.runalyzeConnected
                        onClicked: {
                            ConnectionsService.disconnectRunalyze()
                            runalyzeDialog.close()
                        }
                    }
                }
            }
        }

        ThemedDialog {
            id: stravaDialog
            title: qsTr("Strava")
            modal: true
            // Nested in the scrolled Column - center on the window overlay so it isn't
            // positioned at the Column's off-screen origin (André, 2026-08-16).
            parent: Overlay.overlay
            anchors.centerIn: Overlay.overlay
            standardButtons: Dialog.Close

            onOpened: {
                stravaClientIdField.text = ConnectionsService.stravaClientId
                stravaClientSecretField.text = ConnectionsService.stravaConnected
                    ? ConnectionsService.stravaClientSecret() : ""
            }

            Column {
                width: 320
                spacing: Theme.spacingSmall

                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                    text: qsTr("Real OAuth2, not a personal API key like the other two - " +
                                "register your own app at strava.com/settings/api first " +
                                "(Authorization Callback Domain: localhost), then paste its " +
                                "Client ID and Client Secret below. Connect opens Strava in " +
                                "your browser; approving there sends you back here " +
                                "automatically.")
                }
                RoundedTextField {
                    id: stravaClientIdField
                    width: parent.width
                    placeholderText: qsTr("Client ID")
                }
                RoundedTextField {
                    id: stravaClientSecretField
                    width: parent.width
                    placeholderText: qsTr("Client Secret")
                    echoMode: TextInput.Password
                }
                Text {
                    visible: ConnectionsService.stravaConnecting
                    text: qsTr("Waiting for you to approve in the browser...")
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeLabel
                }
                Text {
                    visible: !ConnectionsService.stravaConnecting
                             && ConnectionsService.stravaError.length > 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.error
                    font.pixelSize: Theme.fontSizeLabel
                    text: ConnectionsService.stravaError
                }
                Row {
                    spacing: Theme.spacingSmall
                    RoundedButton {
                        busy: ConnectionsService.stravaConnecting
                        text: qsTr("Connect")
                        enabled: !ConnectionsService.stravaConnecting
                                 && stravaClientIdField.text.length > 0
                                 && stravaClientSecretField.text.length > 0
                        onClicked: ConnectionsService.connectStrava(
                            stravaClientIdField.text, stravaClientSecretField.text)
                    }
                    RoundedButton {
                        text: qsTr("Disconnect")
                        visible: ConnectionsService.stravaConnected
                        onClicked: {
                            ConnectionsService.disconnectStrava()
                            stravaDialog.close()
                        }
                    }
                }
            }
        }
    }
}