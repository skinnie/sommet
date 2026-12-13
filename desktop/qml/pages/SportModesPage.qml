import QtQuick
import QtQuick.Controls
import SommetUi

// Real, 2026-08-08 ("This weekend we will full debug the two watches and built the apps" -
// full-throttle continuation of the same session's CustomModes work). No longer a future
// placeholder: renaming a mode, editing Autolap/HR limits/pod search, and changing which
// data a display row shows are all real, hardware-confirmed capabilities as of this
// session (custom_modes_andre.md) - CustomModesService wraps the same backend endpoints
// already live-verified over real HTTP. Still gated behind FeatureFlags.sportModes (see
// this file's own git history) so the flag flip stays the single point of "is this ready
// to ship," matching docs/reference/sommet-spec.md's own "no redesign required later" design.
//
// Real, 2026-08-09 ("Full SuuntoLink-style redesign"): restructured from a single
// expand-in-place card list into a real List<->Detail flow (same pattern
// ActivitiesPage.qml's own selectedActivity already uses), matching SuuntoLink's own real
// "EDIT SPORT MODE" screen (assets/ambit3 pcap/v2/screens sports modes/8displaysmax.JPG) -
// a watch-face preview filmstrip through the mode's real screens (custom_modes.py's own
// screenNumber/isBuiltIn, so built-in system screens like Compass/Map are shown but not
// numbered as if they were user screens), and a real "SELECT DATA FOR ROW" picker
// (display1row1graphoptions.JPG) that now includes real Suunto App search/install
// alongside the existing field-type list. Adapted from SuuntoLink's own one-screen-at-a-
// time mobile paging to a horizontal filmstrip - the same real information and actions,
// fitted to this app's much wider desktop layout rather than a literal phone-screen clone.
PageFlickable {
    id: root
    contentWidth: width
    contentHeight: (root.selectedMode ? detailColumn.height : listColumn.height) + Theme.spacingLarge * 2
    clip: true

    property string selectedModeName: ""
    readonly property var selectedMode: {
        for (const m of CustomModesService.modes) {
            if (m.name === selectedModeName) return m
        }
        return null
    }
    readonly property int selectedModeIndex: {
        const modes = CustomModesService.modes
        for (let i = 0; i < modes.length; i++) {
            if (modes[i].name === selectedModeName) return i
        }
        return -1
    }
    property int currentDisplayIndex: 0
    // Staged edits belong to the mode they were made on, but they only get a mode name at
    // save time - so switching modes with edits pending would apply mode A's changes to
    // mode B. Dropping them here is the safe reading: nothing has been sent to the watch,
    // and silently retargeting them would be the one outcome nobody wants.
    onSelectedModeNameChanged: {
        currentDisplayIndex = 0
        root.pendingEdits = []
    }

    // Real, confirmed bits only - see custom_modes_andre.md's "Resolves hrbelt_and_pods"
    // section. Bit 0x0004 is deliberately absent: confirmed present on the reference
    // watch's own baseline but never isolated to one specific pod, so there's nothing
    // honest to label it with.
    // `cap` gates each pod on this watch's own capability record ("" = always available, like
    // the HR belt). A Traverse reports supportsFootPod/BikePod/PowerPod=false, so only the HR
    // belt shows for it - it has no ANT+ pod support at all. André, 2026-08-17.
    // Cadence (0x0080) is what makes Cycling's real 0x08C3 add up (0x0800 bike | 0x0080 cadence
    // | 0x0040 power | 0x0003).
    // CORRECTED 2026-08-23: it was gated on supportsBikePod, which showed a Cadence checkbox on
    // an Ambit3 - SuuntoLink does not. Its own supportsCadencePod() is true for Ambit1/Ambit2/
    // Ambit2 S and FALSE for every Ambit3, Traverse and Ambit2 R (run live from
    // ambit/sport_mode.js), and this app's own capability record already carried that correctly;
    // only this gate was wrong.
    // Read the flag for what it is: a separate cadence POD to search for, NOT whether the watch
    // can measure cadence. CONFIRMED by Suunto's own Ambit3 Sport support page (André found it,
    // 2026-08-23): the Ambit3 takes "three bike POD, which could be speed, distance or cadence
    // sensors, but with the ability to connect only one of these sensors at a time", over
    // Bluetooth Smart. So the Ambit3 absolutely does cadence - it just arrives AS a bike POD,
    // which is why there is no separate entry to list. A nomenclature change from the ANT+
    // Ambit1/Ambit2, where a standalone cadence pod was its own device.
    // 0x0004 is deliberately absent - it is UseAccelerometer, which SuuntoLink derives from the
    // sport itself and never offers as a checkbox.
    readonly property var podBits: [
        { bit: 0x0001, label: qsTr("HR belt"),   cap: "" },
        { bit: 0x0040, label: qsTr("Power pod"), cap: "supportsPowerPod" },
        { bit: 0x0080, label: qsTr("Cadence"),   cap: "supportsCadencePod" },
        { bit: 0x0100, label: qsTr("Foot pod"),  cap: "supportsFootPod" },
        { bit: 0x0800, label: qsTr("Bike pod"),  cap: "supportsBikePod" },
    ]

    // Real, 2026-08-09 ("Implement the sport modes like suunto link") - SuuntoLink's own
    // real Sport Modes list (assets/ambit3 pcap/v2/screens sports modes/sportsmodes.JPG)
    // gives every mode a colored circular badge. This app's real CustomModes data has no
    // sport-category/color field of its own to read (each mode is just a free-text name -
    // custom_modes_andre.md) - this table is a presentational-only convenience keyed on
    // this reference watch's own real mode names (confirmed identical to SuuntoLink's own
    // defaults: Cycling/Indoor training/Pool swimming/Run a route/Running/Trekking/Walk),
    // not a hardware-confirmed per-mode field. Deliberately reuses Theme's existing named
    // colors rather than inventing new hex swatches (this app's own "never hardcode colors"
    // rule), and Icons.sportModes for every badge rather than per-sport glyphs - Material
    // Symbols Rounded is subset to only the codepoints this app actually uses (see
    // assets/fonts/NOTICE.md), and adding real per-sport icons would mean fetching real
    // codepoints from Google's own repo and regenerating that font, a real but separate
    // undertaking not worth bundling into this pass. A renamed/custom mode not in this
    // table falls back to Theme.primary rather than guessing.
    // Superseded 2026-08-10 by ActivityTypes (keyed on activityId, 84 real activities with
    // Suunto's own category colours). Kept only as a fallback for a caller that has a name
    // but no id; the badge itself no longer uses it.
    function sportBadgeColor(name) {
        return Theme.primary
    }

    // --- staged display edits (items 6 and 7) -------------------------------------------
    // The watch has no per-field command for sport modes: every save rewrites the whole
    // ~7.5 KB CustomModes region. So edits are staged here and written ONCE on Save, the
    // way SuuntoLink does - writing per click would cost a full region write per click.
    // Each entry is exactly what the backend expects:
    //   {op:"add", type:"3-row"} | {op:"remove", display:N}
    //   {op:"setType", display:N, type:"graph"} | {op:"setRow", display:N, row:"Bottom", values:[...]}
    property var pendingEdits: []
    readonly property bool hasPendingEdits: pendingEdits.length > 0

    function stageEdit(edit) {
        const next = pendingEdits.slice();
        next.push(edit);
        pendingEdits = next;
        // #5 (André, 2026-09-02): no manual Save. Restart the debounce so rapid edits
        // coalesce into a single full-region write ~1s after the user stops.
        autosaveTimer.restart();
    }
    function discardEdits() { pendingEdits = [] }
    function saveEdits() {
        if (!hasPendingEdits || !root.selectedModeName)
            return;
        CustomModesService.applyDisplayEdits(root.selectedModeName, pendingEdits);
        pendingEdits = [];
    }
    // Debounced auto-save for display/field edits. Each save rewrites the whole ~7.5 KB
    // CustomModes region, so we wait for edits to settle rather than writing per tap; if a
    // write is already running, wait and try again.
    Timer {
        id: autosaveTimer
        interval: 1000
        repeat: false
        onTriggered: {
            if (CustomModesService.writingMode) { autosaveTimer.restart(); return }
            root.saveEdits();
        }
    }
    // SuuntoLink's own getMaxDisplays() for this watch family.
    // Limits come from the connected watch's own record, not from this one. A Traverse
    // reports 5 sport modes / 4 displays / no multisport and the UI follows, without anyone
    // adding a per-device branch here (André, item 24).
    readonly property var caps: CustomModesService.capabilities
    // Space reserved at each end of the display strip for its scroll arrows, so they sit
    // beside the displays rather than on top of one.
    readonly property int arrowGutter: 34

    readonly property int maxDisplays: caps.maxDisplays ? caps.maxDisplays : 8
    readonly property int deviceMaxSportModes: caps.maxSportModes ? caps.maxSportModes : 10
    // How many of those are used. An Ambit1/2 read carries SuuntoLink's own count (its
    // multisports count, its Transition-only legs too, and an Ambit1 has no menu entries to
    // count), so the Create button and "N/10 used" follow it there (watch-protocol/10 L3).
    readonly property int sportModesUsed: DeviceCapabilities.supportsLegacySportModeManage
        ? CustomModesService.sportModesUsed : CustomModesService.modes.length
    // The last create or delete the watch refused, in SuuntoLink's words ("10/10 sport modes
    // used: delete one first"); cleared by the next one that goes through.
    property string manageMessage: ""
    // The last Suunto App install the watch refused, shown in the mode's detail view.
    property string appMessage: ""

    Connections {
        target: CustomModesService
        function onManageResult(ok, message) { root.manageMessage = ok ? "" : message }
    }
    // An app install writes the sport modes too (the mode's link and row): read them again so
    // the page shows the watch's own state, and say why when it was refused (the Ambit1's
    // install, watch-protocol/10 L1, answers with SuuntoLink's limits).
    Connections {
        target: AppsService
        function onLastInstallResultChanged() {
            const r = AppsService.lastInstallResult
            if (!r || r.dryRun)
                return
            root.appMessage = r.ok ? "" : (r.error || "")
            if (r.ok)
                CustomModesService.refresh()
        }
    }
    readonly property int deviceMaxMultisport:
        caps.maxMultisportModes !== undefined ? caps.maxMultisportModes : 0
    // SuuntoLink's getMaxNameLength: 16 on the Ambit1/2 family, the Traverse and the Traverse
    // Alpha, 63 elsewhere. Each model its own entry (tools/sport_mode_manage.py _MAX_NAME_BYTES).
    readonly property var maxNameByModel: ({
        "Jabiru": 16,   // Traverse: getMaxNameLength names "Jabiru"
        // Alpha: 16, seen 2026-12-13 (SuuntoLink 4.1.15 cut a 30-char name to 16)
        "Loon": 16      // Traverse Alpha: getMaxNameLength names "Loon" too
    })
    readonly property int maxModeNameLength:
        DeviceCapabilities.supportsLegacySportModeManage ? 16
        : (maxNameByModel[DeviceService.model] !== undefined ? maxNameByModel[DeviceService.model] : 63)

    // The modes a new multisport may use, as SuuntoLink's leg picker lists them (ui/
    // sport_mode_editor.js showSelectSportMode): those with a menu entry of their own and those
    // only a multisport uses (the factory Transition).
    function multisportLegChoices() {
        const out = []
        const all = CustomModesService.modes
        for (let i = 0; i < all.length; i++)
            if (all[i].inWatchMenu === true || all[i].usedByMultisport === true)
                out.push({ name: all[i].name, activityId: all[i].activityId })
        return out
    }
    // Every name in the watch menu, so a new mode or multisport is not given one already taken.
    function takenModeNames() {
        const out = []
        for (let i = 0; i < CustomModesService.modes.length; i++)
            out.push(CustomModesService.modes[i].name)
        for (let j = 0; j < CustomModesService.multisportModes.length; j++)
            out.push(CustomModesService.multisportModes[j].name)
        return out
    }

    // The four layouts a display can take, with the template id the watch stores for each
    // and the default rows the backend fills a new one with (custom_modes_edit._DEFAULT_ROWS,
    // themselves taken from SuuntoLink's createDisplay()). Kept in step so the preview shows
    // what Save will actually write, rather than an empty display that then fills itself in.
    readonly property var displayTypes: [
        { key: "3-row", label: qsTr("3 data fields"), templateId: 260, preview: "3rows",
          rows: [["Top", [10]], ["Center", [11]], ["Bottom", [5]]] },
        { key: "2-row", label: qsTr("2 data fields"), templateId: 261, preview: "2rows",
          rows: [["Top", [10]], ["Center", [5]]] },
        { key: "1-row", label: qsTr("1 data field"), templateId: 262, preview: "1row",
          rows: [["Top", [10]]] },
        { key: "graph",  label: qsTr("Graph"),        templateId: 257, preview: "graph",
          rows: [["Top", [6]], ["Center", [32]], ["Bottom", [5]]] }
    ]

    function displayTypeByKey(key) {
        return displayTypes.find(t => t.key === key) || displayTypes[0]
    }
    function displayTypeByTemplate(templateId) {
        return displayTypes.find(t => t.templateId === templateId) || displayTypes[0]
    }
    function layoutTypeOf(display) {
        return displayTypeByTemplate(display ? display.templateId : 260).preview
    }
    function layoutLabelOf(display) {
        return displayTypeByTemplate(display ? display.templateId : 260).label
    }

    // A field id's own label, from the catalogue the backend already provides, so a staged
    // change reads the same as one that came off the watch.
    function fieldLabel(fieldId) {
        const hit = CustomModesService.fieldTypes.find(f => f.value === fieldId)
        return hit ? hit.label : "0x" + fieldId.toString(16)
    }
    function makeRows(spec) {
        return spec.map(([rowLabel, ids]) => ({
            rowLabel: rowLabel,
            values: ids.map(id => ({ type: id, label: root.fieldLabel(id) })),
            isMultiValue: ids.length > 1
        }))
    }

    // The watch's displays with the pending edits applied - what Save would produce.
    //
    // Real bug this fixes (André, 2026-08-11): every control here used to render the WATCH's
    // state, so a staged change was invisible. Choosing a layout appeared to do nothing,
    // Remove emptied the row list but left the filmstrip showing the display, and Add did
    // nothing visible at all. Projecting the edits means the screen and the write agree.
    // Open the data picker for one row of the currently selected display. Shared by the
    // row's own "Change" button and by clicking that row on the watch-face preview - André's
    // idea, 2026-08-11: "click on the numbers, to choose the data fields".
    function editRow(rowIndex) {
        const list = stagedDisplays()
        const disp = list[currentDisplayIndex]
        if (!disp || !disp.fields[rowIndex])
            return
        const field = disp.fields[rowIndex]
        dataPicker.displayIndex = currentDisplayIndex
        dataPicker.fieldIndex = rowIndex
        dataPicker.activityId = selectedMode ? selectedMode.activityId : 1
        dataPicker.displayTemplate = disp.templateId
        dataPicker.rowName = field.rowLabel ? field.rowLabel.toUpperCase() : "TOP"
        dataPicker.selected = (field.values || []).map(v => v.type)
                                                  .filter(v => v !== undefined)
        dataPicker.open()
    }

    function stagedDisplays() {
        const mode = CustomModesService.modes.find(m => m.name === root.selectedModeName)
        let list = (mode && mode.displays ? mode.displays.filter(d => !d.isBuiltIn) : [])
            .map(d => ({ templateId: d.templateId, fields: d.fields }))

        for (const e of pendingEdits) {
            if (e.op === "add") {
                const t = displayTypeByKey(e.type)
                list.push({ templateId: t.templateId, fields: makeRows(t.rows) })
            } else if (e.op === "remove") {
                if (e.display >= 0 && e.display < list.length)
                    list.splice(e.display, 1)
            } else if (e.op === "setType") {
                if (list[e.display]) {
                    const t = displayTypeByKey(e.type)
                    list[e.display] = { templateId: t.templateId, fields: makeRows(t.rows) }
                }
            } else if (e.op === "setRow") {
                const disp = list[e.display]
                if (disp) {
                    const rows = disp.fields.slice()
                    const at = rows.findIndex(r => (r.rowLabel || "").toUpperCase()
                                                   === e.row.toUpperCase())
                    if (at >= 0) {
                        rows[at] = {
                            rowLabel: rows[at].rowLabel,
                            values: e.values.map(id => ({ type: id, label: root.fieldLabel(id) })),
                            isMultiValue: e.values.length > 1
                        }
                        list[e.display] = { templateId: disp.templateId, fields: rows }
                    }
                }
            }
        }
        return list
    }

    // Real, 2026-08-09 - maps a real display's own template/field-count (custom_modes.py's
    // own decode) to WatchFacePreview's own layoutType. See custom_modes.py's
    // system_tail_length()/_displays_to_json() for isBuiltIn/screenNumber themselves.
    function displayLayoutType(disp) {
        if (disp.isBuiltIn) {
            return disp.template === "PID_RUNNER_GPS_TEMPLATE_50_MAP_DRAW" ? "map" : "builtin"
        }
        if (disp.template.indexOf("GRAPH") >= 0) return "graph"
        const n = disp.fields.length
        return n === 1 ? "1row" : n === 2 ? "2rows" : "3rows"
    }

    // Friendly name for a built-in (non-editable) system screen, from its template - so the
    // filmstrip labels these "Map"/"Compass"/... instead of "Display N". Matches the Android
    // app's builtInScreenName(). André, 2026-08-17.
    function builtInScreenName(template) {
        if (template.indexOf("MAP_DRAW") >= 0) return qsTr("Map")
        if (template.indexOf("COMPASS_NAVIGATE") >= 0)
            return template.indexOf("MILS") >= 0 ? qsTr("Compass / Navigate (mils)") : qsTr("Compass / Navigate")
        if (template.indexOf("NAVIGATION") >= 0) return qsTr("Navigation")
        if (template.indexOf("GRAPH") >= 0) return qsTr("Graph")
        return ""
    }

    // Real, 2026-08-09 ("sport mode return bad gateway") - the connected watch had become
    // Kailash, which genuinely has no CustomModes region at all (confirmed empty - see
    // custom_modes_andre.md's Kailash section), so custom_modes.py's own real flash read
    // fails with a real, correct hardware error (0x0b17 short reply) - a genuine "this watch
    // doesn't have this," not a bug, but showing that as a raw 502 is still wrong. NavRail
    // already hides this page's own nav entry for Kailash, but that alone doesn't cover
    // reaching this page some other way (open before a cable swap, deep navigation) - guard
    // here too, and directly, rather than trusting the nav item to always be the only way in.
    Component.onCompleted: root.autoRead()

    // Automatic on connect (André, 2026-08-18): read on page load AND again the moment a watch
    // connects while the page is open, never a manual "read" button. Guarded to the
    // not-connected -> connected transition so the 10s device poll doesn't re-read on a loop.
    property bool _wasConnected: false
    function autoRead() {
        if (HomeViewModel.isKailash) return
        // Real, 2026-08-22: Ambit1/2 predate the SBEM CustomModes region this service
        // reads - calling it against a connected Ambit1 got a real "ok: false" (correct -
        // that family doesn't have this mechanism), same fix as Watch Settings/Routes.
        if (!DeviceCapabilities.supportsSportModes) return
        CustomModesService.refreshFieldTypes()
        CustomModesService.refreshActivities()
        CustomModesService.refresh()
        // Ask what THIS watch can hold rather than assuming the reference watch's numbers.
        CustomModesService.refreshCapabilities(DeviceService.model)
        // Real, 2026-08-09 ("check if meters or imperial or advanced, and how the watch
        // deals with it") - needed for the real-unit Autolap display below. Explicit ""
        // (Ambit3) rather than trusting SettingsWriteService.device's already-set value -
        // this is a shared singleton, and a prior visit to Settings while a Kailash was
        // connected could otherwise leave it pointed at Kailash's own smaller table.
        SettingsWriteService.device = ""
        SettingsWriteService.refresh()
    }
    Connections {
        target: DeviceService
        function onDeviceInfoChanged() {
            if (DeviceService.deviceInfoOk && !root._wasConnected) {
                root._wasConnected = true;
                root.autoRead();
            } else if (!DeviceService.deviceInfoOk) {
                root._wasConnected = false;
            }
        }
    }

    // Real, 2026-08-09 ("Autolap...let's make mit more elegant with a toggle => off or
    // when on value in the units of the watch (check if meters or imperial or advanced,
    // and how the watch deals with it)"). Units.Mode is the real master switch
    // (0=Metric, 1=Imperial, 2=Advanced, schema-confirmed) - Metric/Imperial force every
    // individual unit to follow the master choice; only in Advanced does the watch's own
    // separate Units.Distance (0=km, 1=mi) actually apply. Falls back to km (Metric) if
    // settings haven't loaded yet rather than showing nothing.
    function _settingValue(key, fallback) {
        for (const s of SettingsWriteService.settings) {
            if (s.key === key) return s.value
        }
        return fallback
    }
    readonly property bool autolapUsesMiles: {
        const mode = _settingValue("units_mode", 0)
        if (mode === 1) return true
        if (mode === 2) return _settingValue("distance_unit", 0) === 1
        return false
    }
    readonly property real autolapUnitDivisor: autolapUsesMiles ? 1609.344 : 1000
    readonly property string autolapUnitSuffix: autolapUsesMiles ? qsTr("mi") : qsTr("km")

    // Interval-timer time thresholds are stored as whole seconds and shown as m:ss (SuuntoLink's
    // own "mm ' ss"); distance thresholds reuse the Autolap unit handling above.
    function parseMmSs(text) {
        var s = ("" + text).trim().replace("'", ":");
        if (s.indexOf(":") >= 0) {
            var parts = s.split(":");
            return (parseInt(parts[0] || "0", 10) * 60) + parseInt(parts[1] || "0", 10);
        }
        return parseInt(s || "0", 10);
    }
    function formatMmSs(seconds) {
        var s = Math.max(0, Math.round(seconds));
        var m = Math.floor(s / 60);
        var r = s % 60;
        return m + ":" + (r < 10 ? "0" : "") + r;
    }

    Text {
        visible: HomeViewModel.isKailash
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingLarge
        width: 560
        wrapMode: Text.WordWrap
        color: Theme.mutedText
        text: qsTr("Sport Modes isn't available on Kailash - it has no CustomModes region on this watch at all.")
    }

    // ============================== LIST VIEW ==============================
    Column {
        id: listColumn
        visible: !HomeViewModel.isKailash && DeviceCapabilities.supportsSportModes && !root.selectedMode
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingLarge
        width: 560
        spacing: Theme.spacingMedium

        Row {
            width: parent.width
            Text { text: qsTr("Sport Modes"); font.bold: true; font.pixelSize: Theme.fontSizeTitle; color: Theme.text }
        }

        Text {
            visible: CustomModesService.loading && CustomModesService.modes.length === 0
            color: Theme.mutedText
            text: qsTr("Reading sport modes off the watch...")
        }

        ErrorBanner {
            width: parent.width
            // Not gated on `ok`: every write ends in a re-read, and a successful re-read set ok
            // and hid the write's own error (a failed Set showed nothing, 2026-10-29).
            detail: CustomModesService.lastError
            context: qsTr("reading or writing sport modes")
        }

        // Multisport modes live in the SPORT_MODE slots rather than the exercise modes, and
        // have no displays of their own: a multisport mode is an ORDERED list of other modes.
        // Same shape as the sport modes below - a plain header carrying the usage, then one
        // card per mode - at André's request, 2026-08-11: "make the multisport similar as sport
        // modes, in a separate part from triathlon".
        Row {
            width: parent.width
            spacing: Theme.spacingSmall
            visible: DeviceCapabilities.supportsMultisport && root.deviceMaxMultisport > 0
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Multisport")
                color: Theme.text
                font.pixelSize: Theme.fontSizeBodyLarge
                font.bold: true
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("%1/%2 used").arg(CustomModesService.multisportModes.length)
                                        .arg(root.deviceMaxMultisport)
                color: CustomModesService.multisportModes.length >= root.deviceMaxMultisport
                       ? Theme.error : Theme.mutedText
                font.pixelSize: Theme.fontSizeBody
            }
        }

        Repeater {
            // Only where the capability record gives multisport, as the header above and the
            // Android list (an Ambit1 or Ambit2 R region is not shown a multisport).
            model: DeviceCapabilities.supportsMultisport ? CustomModesService.multisportModes : []
            delegate: Card {
                id: msCard
                required property var modelData
                width: listColumn.width

                Row {
                    width: parent.width
                    spacing: Theme.spacingMedium

                    ActivityBadge {
                        anchors.verticalCenter: parent.verticalCenter
                        activityId: msCard.modelData.activityId
                        size: 36
                    }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 36 - Theme.spacingMedium * 2
                               - (msDelete.visible ? msDelete.implicitWidth : 20)
                        spacing: 2
                        Text {
                            text: msCard.modelData.name
                            font.bold: true
                            color: Theme.text
                        }
                        Text {
                            text: qsTr("%1 sport modes").arg(msCard.modelData.legNames.length)
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeCaption
                        }
                    }
                    // Deleted as SuuntoLink deletes one (never the last menu entry): on an Ambit2
                    // / 2S with the modes only it uses (its Transition legs), on an Ambit3 the
                    // entry alone.
                    Text {
                        id: msDelete
                        anchors.verticalCenter: parent.verticalCenter
                        visible: msCard.modelData.deletable === true && !CustomModesService.writingMode
                        text: qsTr("Delete")
                        color: msDeleteHover.hovered ? Theme.error : Theme.mutedText
                        font.pixelSize: Theme.fontSizeCaption
                        font.underline: msDeleteHover.hovered
                        HoverHandler {
                            id: msDeleteHover
                            cursorShape: Qt.PointingHandCursor
                        }
                        TapHandler { onTapped: deleteDialog.ask(msCard.modelData.name, true) }
                    }
                }
            }
        }


        // A section header carrying its own usage, matching the Multisport one above -
        // André, 2026-08-11: "pass the sport modes 10/10 used to near all the sport
        // modes (similar to triathlon)". Both counts now sit with the list they count
        // instead of in a separate card away from either.
        Row {
            width: parent.width
            spacing: Theme.spacingSmall
            visible: CustomModesService.modes.length > 0
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Sport modes")
                color: Theme.text
                font.pixelSize: Theme.fontSizeBodyLarge
                font.bold: true
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("%1/%2 used").arg(root.sportModesUsed)
                                        .arg(root.deviceMaxSportModes)
                color: root.sportModesUsed >= root.deviceMaxSportModes
                       ? Theme.error : Theme.mutedText
                font.pixelSize: Theme.fontSizeBody
            }
            RoundedButton {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Create")
                enabled: root.sportModesUsed < root.deviceMaxSportModes
                         && !CustomModesService.writingMode
                onClicked: createModeDialog.openFresh(root.takenModeNames())
            }
            // Creating a multisport, where the capability record gives multisport (the Ambit3
            // family, the Ambit2 and Ambit2 S): SuuntoLink's limits, 2 multisports and the 10
            // sport modes they count in. It opened with no modes to pick legs from until
            // 2026-11-26 (open() instead of openCreate()).
            RoundedButton {
                anchors.verticalCenter: parent.verticalCenter
                visible: DeviceCapabilities.supportsMultisportCreate && root.deviceMaxMultisport > 0
                text: qsTr("Multisport")
                enabled: !CustomModesService.writingMode
                         && root.sportModesUsed < root.deviceMaxSportModes
                         && CustomModesService.multisportModes.length < root.deviceMaxMultisport
                onClicked: multisportEditor.openCreate(root.multisportLegChoices(),
                                                       root.takenModeNames())
            }
        }


        Text {
            width: parent.width
            visible: root.manageMessage.length > 0
            text: root.manageMessage
            wrapMode: Text.WordWrap
            color: Theme.error
            font.pixelSize: Theme.fontSizeBody
        }

        Repeater {
            // By name, as SuuntoLink 4.1.15 lists them (seen on André's Vertical 2026-12-13);
            // the watch's own region order put Openwater swim and Transition first.
            model: CustomModesService.modes.slice().sort((a, b) => a.name.localeCompare(b.name))
            delegate: Card {
                id: modeCard
                width: listColumn.width
                required property var modelData
                readonly property bool busy: CustomModesService.writingMode === modelData.name

                // Not when the tap was on Delete: both handlers see the same tap.
                TapHandler {
                    onTapped: if (!modeDeleteHover.hovered) root.selectedModeName = modeCard.modelData.name
                }

                Item {
                    width: parent.width
                    // Content-driven, not a fixed 44: most modes are two lines (name +
                    // display count) and the badge sets the height, but a mode that is used
                    // by a multisport AND absent from the watch menu (the factory Transition)
                    // carries two extra note lines. A fixed 44 clipped those inside the Card.
                    height: Math.max(44, infoColumn.implicitHeight)

                    Row {
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Theme.spacingMedium

                        // Real, 2026-08-10: colour AND symbol both come from the mode's own
                        // activityId (ActivityTypes, generated from
                        // assets/activity_types.json), not from its English name - the name
                        // is free text the owner can rename, and no other language matched
                        // the old lookup table at all.
                        ActivityBadge {
                            activityId: modeCard.modelData.activityId !== undefined
                                ? modeCard.modelData.activityId : -1
                            size: 44
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Column {
                            id: infoColumn
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text {
                                text: modeCard.modelData.name
                                font.bold: true
                                font.pixelSize: Theme.fontSizeBodyLarge
                                color: Theme.text
                            }
                            Text {
                                // Real, 2026-08-09 - counts only real, user-configurable
                                // screens (custom_modes.py's own screenNumber/isBuiltIn),
                                // not the built-in system screens - matches SuuntoLink's
                                // own real reported counts exactly (see that module's
                                // system_tail_length() docstring).
                                readonly property int nDisplays:
                                    modeCard.modelData.displays.filter(d => !d.isBuiltIn).length
                                text: nDisplays === 1 ? qsTr("1 display") : qsTr("%1 displays").arg(nDisplays)
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeCaption
                            }
                            // André, item 21: a mode a multisport uses cannot be deleted -
                            // SuuntoLink says exactly this and greys its bin. Shown now
                            // rather than when delete is built, because it also explains why
                            // "Transition" is in the list at all: it exists only to be a leg.
                            Text {
                                visible: modeCard.modelData.usedByMultisport === true
                                text: qsTr("Used by a multisport mode - can't be deleted")
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeCaption
                                font.italic: true
                            }
                        }
                    }

                    Row {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Theme.spacingSmall

                        Text {
                            visible: modeCard.busy
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("saving...")
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeCaption
                            font.italic: true
                        }
                        // Only on a mode SuuntoLink would delete (never a multisport's leg, the
                        // Transition with no menu entry, the last one): the Ambit1/2 family
                        // (watch-protocol/10 L3) and, since 2026-11-26, the Ambit3 family, as
                        // Android. Small and muted like a display's Remove; asks first.
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: modeCard.modelData.deletable === true && !CustomModesService.writingMode
                            text: qsTr("Delete")
                            color: modeDeleteHover.hovered ? Theme.error : Theme.mutedText
                            font.pixelSize: Theme.fontSizeCaption
                            font.underline: modeDeleteHover.hovered
                            HoverHandler {
                                id: modeDeleteHover
                                cursorShape: Qt.PointingHandCursor
                            }
                            TapHandler { onTapped: deleteDialog.ask(modeCard.modelData.name, false) }
                        }
                        Icon { glyph: Icons.chevronRight; size: 20; color: Theme.mutedText; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
        }

    }

    // ============================= DETAIL VIEW ==============================
    // #5 (André, 2026-09-02): edits save themselves (debounced). No manual Save/Discard - this
    // slim bar just shows that a save is happening, so changes don't feel silent.
    Card {
        id: pendingBar
        visible: (root.hasPendingEdits || CustomModesService.writingMode)
                 && !HomeViewModel.isKailash && root.selectedMode
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingSmall
        width: 560
        z: 10
        Row {
            width: parent.width
            spacing: Theme.spacingSmall
            LoadingPill {
                anchors.verticalCenter: parent.verticalCenter
                visible: CustomModesService.writingMode
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: CustomModesService.writingMode ? qsTr("Saving to watch…")
                                                     : qsTr("Saving your changes…")
                color: Theme.mutedText
                font.pixelSize: Theme.fontSizeCaption
            }
        }
    }

    Column {
        id: detailColumn
        visible: !HomeViewModel.isKailash && root.selectedMode
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: pendingBar.visible ? pendingBar.bottom : parent.top
        anchors.topMargin: Theme.spacingLarge
        width: 560
        spacing: Theme.spacingMedium

        Row {
            width: parent.width
            spacing: Theme.spacingSmall
            RoundedButton {
                text: qsTr("< Back")
                onClicked: root.selectedModeName = ""
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.selectedMode ? root.selectedMode.name : ""
                font.bold: true
                font.pixelSize: Theme.fontSizeTitle
                color: Theme.text
            }
        }

        Text {
            width: parent.width
            visible: root.appMessage.length > 0
            text: root.appMessage
            wrapMode: Text.WordWrap
            color: Theme.error
            font.pixelSize: Theme.fontSizeBody
        }

        Card {
            width: parent.width
            visible: root.selectedMode !== null
            Column {
                id: modeColumn
                width: parent.width
                spacing: Theme.spacingMedium

                readonly property var mode: root.selectedMode
                readonly property bool busy: mode && CustomModesService.writingMode === mode.name

                // Fresh data from the watch, or another mode picked: show the watch's values
                // again. Every write ends in CustomModesService.refresh(), so Set/Rename land
                // here too - until then a typed value stays put, even when a button takes focus.
                onModeChanged: {
                    for (const field of [nameField, autolapField, itHighField, itLowField, itRepsField])
                        field.edited = false
                    autolapError = ""
                }
                property string autolapError: ""

                // --- Name ---
                Column {
                    width: parent.width
                    spacing: 2
                    Text { text: qsTr("Name"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                    Row {
                        spacing: 6
                        RoundedTextField {
                            id: nameField
                            width: 200
                            enabled: !modeColumn.busy
                            // Real bug, found 2026-08-09 from a live screenshot ("strange
                            // characters" in a mode's name field, even though the real
                            // watch data was confirmed clean by reading it directly): a
                            // plain `text: ...` binding plus an imperative assignment
                            // elsewhere is a real QML footgun - the first imperative
                            // assignment permanently severs the declarative binding. Fixed
                            // with a proper `Binding` element instead, which re-evaluates
                            // correctly on every change.
                            Binding {
                                target: nameField
                                property: "text"
                                value: modeColumn.mode ? modeColumn.mode.name : ""
                                when: !nameField.edited
                                restoreMode: Binding.RestoreNone
                            }
                        }
                        RoundedButton {
                            text: qsTr("Rename")
                            enabled: modeColumn.mode && !modeColumn.busy && nameField.text.length > 0
                                     && nameField.text !== modeColumn.mode.name
                            onClicked: {
                                CustomModesService.renameMode(modeColumn.mode.name, nameField.text)
                                root.selectedModeName = nameField.text
                            }
                        }
                    }
                }

                // --- Autolap - real, 2026-08-09 ("let's make mit more elegant with a
                // toggle => off or when on value in the units of the watch"). Confirmed
                // via SuuntoLink's own real Autolap screen (assets/ambit3 pcap/v2/screens
                // sports modes/autolap.JPG): a plain "Use autolap" checkbox, and when on,
                // a distance shown in the real unit ("1.0 km"). ---
                Column {
                    spacing: 2
                    Text { text: qsTr("Autolap"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                    Row {
                        spacing: 6
                        RoundedSwitch {
                            id: autolapSwitch
                            anchors.verticalCenter: parent.verticalCenter
                            enabled: !modeColumn.busy
                            Binding {
                                target: autolapSwitch
                                property: "checked"
                                value: modeColumn.mode ? modeColumn.mode.autolap > 0 : false
                            }
                            onToggled: {
                                if (checked) {
                                    CustomModesService.writeField(modeColumn.mode.name,
                                        { "Autolap": Math.round(1 * root.autolapUnitDivisor) })
                                } else {
                                    CustomModesService.writeField(modeColumn.mode.name, { "Autolap": 0 })
                                }
                            }
                        }
                        RoundedTextField {
                            id: autolapField
                            visible: autolapSwitch.checked
                            width: 70
                            enabled: !modeColumn.busy
                            // "," or "." as the decimal separator: a DoubleValidator follows the
                            // system's number format and dropped a typed "." on a French system,
                            // so "2.50" was sent as 250 km (2026-10-29).
                            validator: RegularExpressionValidator { regularExpression: WatchUnits.decimalPattern }
                            onTextEdited: modeColumn.autolapError = ""
                            Binding {
                                target: autolapField
                                property: "text"
                                value: modeColumn.mode ? (modeColumn.mode.autolap / root.autolapUnitDivisor).toFixed(2) : "0"
                                when: !autolapField.edited
                                restoreMode: Binding.RestoreNone
                            }
                        }
                        Text {
                            visible: autolapSwitch.checked
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.autolapUnitSuffix
                            color: Theme.mutedText
                            font.pixelSize: Theme.fontSizeLabel
                        }
                        RoundedButton {
                            visible: autolapSwitch.checked
                            text: qsTr("Set")
                            enabled: !modeColumn.busy
                            onClicked: {
                                const parsed = WatchUnits.parseDecimal(autolapField.text);
                                if (isNaN(parsed) || parsed <= 0) return;
                                const metres = Math.round(parsed * root.autolapUnitDivisor);
                                // The watch keeps Autolap in a 16-bit field: up to 65535 m.
                                if (metres > 65535) {
                                    modeColumn.autolapError = qsTr("The watch takes up to %1 %2.")
                                        .arg((65535 / root.autolapUnitDivisor).toFixed(2))
                                        .arg(root.autolapUnitSuffix)
                                    return;
                                }
                                modeColumn.autolapError = ""
                                CustomModesService.writeField(modeColumn.mode.name, { "Autolap": metres })
                            }
                        }
                    }
                }

                Text {
                    visible: modeColumn.autolapError.length > 0
                    text: modeColumn.autolapError
                    color: Theme.error
                    font.pixelSize: Theme.fontSizeCaption
                }

                // --- HR limits ---
                Row {
                    width: parent.width
                    spacing: Theme.spacingLarge

                    Column {
                        spacing: 2
                        Text { text: qsTr("HR limits"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        Row {
                            spacing: 6
                            RoundedSwitch {
                                id: hrLimitsSwitch
                                checked: modeColumn.mode ? modeColumn.mode.hrLimitsUse === 1 : false
                                enabled: !modeColumn.busy
                            }
                            // An action, like "Use interval timer" below: a fixed "enabled" here
                            // read as the state while the switch was off (desktop audit 2026-10-29).
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Use HR limits")
                                color: Theme.text
                                font.pixelSize: Theme.fontSizeLabel
                            }
                        }
                    }
                    Column {
                        spacing: 2
                        Text { text: qsTr("Low (bpm)"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        RoundedTextField {
                            id: hrLowField
                            width: 70
                            validator: IntValidator { bottom: 0; top: 255 }
                            text: modeColumn.mode ? modeColumn.mode.hrLow : 0
                            enabled: !modeColumn.busy
                        }
                    }
                    Column {
                        spacing: 2
                        Text { text: qsTr("High (bpm)"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                        RoundedTextField {
                            id: hrHighField
                            width: 70
                            validator: IntValidator { bottom: 0; top: 255 }
                            text: modeColumn.mode ? modeColumn.mode.hrHigh : 0
                            enabled: !modeColumn.busy
                        }
                    }
                    Column {
                        spacing: 2
                        Text { text: " "; font.pixelSize: Theme.fontSizeLabel }  // vertical alignment spacer
                        RoundedButton {
                            text: qsTr("Set")
                            enabled: !modeColumn.busy
                            onClicked: CustomModesService.writeField(modeColumn.mode.name, {
                                "HrLow": parseInt(hrLowField.text || "0"),
                                "HrHigh": parseInt(hrHighField.text || "0"),
                                "HrLimitsUse": hrLimitsSwitch.checked ? 1 : 0,
                            })
                        }
                    }
                }

                // --- Interval timer - real SuuntoLink UI (assets/pcap/screens/ambit3 screens
                // sports modes/intervaltimerseconds.JPG): "Use interval timer", a Time(m:ss) /
                // Distance selector for the High and Low thresholds, and Repetitions. The byte
                // encoding is proven byte-exact against real captures - see tools/interval_timer.py.
                // Writes immediately on Set, like Autolap/HR (staging is displays-only).
                Column {
                    id: intervalCol
                    width: parent.width
                    spacing: 6
                    readonly property var it: modeColumn.mode ? modeColumn.mode.intervalTimer : null
                    readonly property bool isTime: itTypeBox.currentIndex === 0

                    Text { text: qsTr("Interval timer"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }

                    Row {
                        spacing: 6
                        RoundedSwitch {
                            id: itSwitch
                            anchors.verticalCenter: parent.verticalCenter
                            enabled: !modeColumn.busy
                            Binding {
                                target: itSwitch; property: "checked"
                                value: intervalCol.it ? intervalCol.it.enabled : false
                            }
                            // Turning it OFF has nothing to configure, so it commits the
                            // disable right away (like Autolap's switch) rather than needing
                            // the Set button - which is why Set only shows while enabled.
                            // Turning it ON just reveals the fields; Set writes the values.
                            onToggled: {
                                if (!checked && modeColumn.mode) {
                                    var reps = parseInt(itRepsField.text || "99", 10)
                                    if (isNaN(reps) || reps < 1) reps = 99
                                    CustomModesService.setIntervalTimer(modeColumn.mode.name,
                                        false, "time", 0, 0, reps)
                                }
                            }
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("Use interval timer")
                            color: Theme.text; font.pixelSize: Theme.fontSizeLabel
                        }
                    }

                    // Type / High / Low / Reps, shown only when enabled (as Autolap's value is).
                    Column {
                        visible: itSwitch.checked
                        spacing: 6

                        Row {
                            spacing: 6
                            Text {
                                width: 44; anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Type"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                            }
                            RoundedComboBox {
                                id: itTypeBox
                                width: 150
                                enabled: !modeColumn.busy
                                model: [qsTr("Time (m:ss)"), qsTr("Distance")]
                                Binding {
                                    target: itTypeBox; property: "currentIndex"
                                    value: (intervalCol.it && intervalCol.it.type === "distance") ? 1 : 0
                                }
                            }
                        }

                        Row {
                            spacing: 6
                            Text {
                                width: 44; anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("High"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                            }
                            RoundedTextField {
                                id: itHighField
                                width: 90
                                enabled: !modeColumn.busy
                                Binding {
                                    target: itHighField; property: "text"; when: !itHighField.edited
                                    restoreMode: Binding.RestoreNone
                                    value: !intervalCol.it ? "" : (intervalCol.isTime
                                        ? root.formatMmSs(intervalCol.it.high)
                                        : (intervalCol.it.high / root.autolapUnitDivisor).toFixed(2))
                                }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: !intervalCol.isTime
                                text: root.autolapUnitSuffix
                                color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                            }
                        }

                        Row {
                            spacing: 6
                            Text {
                                width: 44; anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Low"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                            }
                            RoundedTextField {
                                id: itLowField
                                width: 90
                                enabled: !modeColumn.busy
                                Binding {
                                    target: itLowField; property: "text"; when: !itLowField.edited
                                    restoreMode: Binding.RestoreNone
                                    value: !intervalCol.it ? "" : (intervalCol.isTime
                                        ? root.formatMmSs(intervalCol.it.low)
                                        : (intervalCol.it.low / root.autolapUnitDivisor).toFixed(2))
                                }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: !intervalCol.isTime
                                text: root.autolapUnitSuffix
                                color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                            }
                        }

                        Row {
                            spacing: 6
                            Text {
                                width: 44; anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Reps"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel
                            }
                            RoundedTextField {
                                id: itRepsField
                                width: 90
                                enabled: !modeColumn.busy
                                validator: IntValidator { bottom: 1; top: 999 }
                                Binding {
                                    target: itRepsField; property: "text"; when: !itRepsField.edited
                                    restoreMode: Binding.RestoreNone
                                    value: intervalCol.it ? intervalCol.it.repetitions : 99
                                }
                            }
                        }
                    }

                    RoundedButton {
                        // Only shown while enabled: turning the switch off already commits the
                        // disable, so Set exists purely to write the Type/High/Low/Reps values.
                        visible: itSwitch.checked
                        text: qsTr("Set")
                        busy: modeColumn.busy
                        enabled: modeColumn.mode && !modeColumn.busy
                        onClicked: {
                            var reps = parseInt(itRepsField.text || "99", 10)
                            if (isNaN(reps) || reps < 1) reps = 99
                            var isTime = itTypeBox.currentIndex === 0
                            // Distances with "," or "." as the separator (WatchUnits.parseDecimal).
                            var high = isTime ? root.parseMmSs(itHighField.text)
                                : Math.round(WatchUnits.parseDecimal(itHighField.text || "0") * root.autolapUnitDivisor)
                            var low = isTime ? root.parseMmSs(itLowField.text)
                                : Math.round(WatchUnits.parseDecimal(itLowField.text || "0") * root.autolapUnitDivisor)
                            if (isNaN(high) || isNaN(low)) return
                            CustomModesService.setIntervalTimer(modeColumn.mode.name, true,
                                isTime ? "time" : "distance", high, low, reps)
                        }
                    }
                }

                // --- Pods (UseHw bitmask) ---
                Column {
                    width: parent.width
                    spacing: 2
                    Text { text: qsTr("Pods"); color: Theme.mutedText; font.pixelSize: Theme.fontSizeLabel }
                    // Each pod is one checkbox with its own (clickable) label, at its natural width,
                    // a clear gap between pods; a narrow window wraps to a second line instead of
                    // cutting labels (2026-11-12: "Power p..." and labels sitting nearer the next
                    // box than their own).
                    Flow {
                        width: parent.width
                        spacing: Theme.spacingLarge
                        Repeater {
                            model: root.podBits
                            delegate: RoundedCheckBox {
                                required property var modelData
                                // Only show a pod this watch actually supports (HR belt always).
                                visible: modelData.cap === "" || root.caps[modelData.cap] === true
                                text: modelData.label
                                font.pixelSize: Theme.fontSizeLabel
                                checked: modeColumn.mode ? (modeColumn.mode.useHw & modelData.bit) !== 0 : false
                                enabled: !modeColumn.busy
                                onToggled: {
                                    const newUseHw = checked
                                        ? (modeColumn.mode.useHw | modelData.bit)
                                        : (modeColumn.mode.useHw & ~modelData.bit)
                                    CustomModesService.writeField(modeColumn.mode.name, { "UseHw": newUseHw })
                                }
                            }
                        }
                    }
                }
            }
        }

        // --- Displays -------------------------------------------------------------------
        // Rewritten 2026-08-11 after André found five faults that were all one root cause:
        // this section rendered the WATCH's displays while edits were staged elsewhere, so
        // choosing a type changed nothing on screen, Remove deleted a row but left the
        // filmstrip untouched, Add did nothing on an already-filled display, and Remove was
        // greyed out on a display that had just been added. Everything below now renders
        // `stagedDisplays()` - the watch's state with the pending edits applied - so what is
        // on screen is exactly what Save would write.
        //
        // The layout picker replaces the old row of type buttons and the Add button, at
        // André's suggestion and following SuuntoLink: click a display to change its layout,
        // click the empty "+" slot to add one. Fewer controls, and the same gesture for both.
        Card {
            width: parent.width
            // Hidden on a watch whose displays this app cannot decode yet (the Ambit1) -
            // better an absent section than an empty one implying it has no screens.
            visible: root.selectedMode !== null && DeviceCapabilities.supportsSportModeDisplays
            Column {
                id: displaysColumn
                width: parent.width
                spacing: Theme.spacingMedium

                readonly property var displays: root.stagedDisplays()

                Text {
                    text: qsTr("Displays (%1/%2)").arg(displaysColumn.displays.length)
                                                  .arg(root.maxDisplays)
                    font.bold: true
                    font.pixelSize: Theme.fontSizeBodyLarge
                    color: Theme.text
                }

                // Filmstrip - only the user's own displays, never the built-in watch screens
                // (Compass/Navigation/Map): those are not editable, do not count toward the
                // limit, and showing them made the strip look like it held more than the max.
                Item {
                    width: parent.width
                    height: 140

                Flickable {
                    id: filmStrip
                    // Inset by the arrow gutters, so the arrows have their own space and can
                    // never sit on top of a display.
                    anchors.fill: parent
                    anchors.leftMargin: root.arrowGutter
                    anchors.rightMargin: root.arrowGutter
                    contentWidth: filmRow.width
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds

                    // This is a HORIZONTAL strip, but a plain Flickable still accepts a vertical
                    // wheel (it tries to flick vertically, finds contentHeight==height, and
                    // swallows the event anyway) - so a mouse wheel over this 140px strip could
                    // not scroll the PAGE past it in a short window (André, 2026-09-05, same
                    // report as the POI map). A WheelHandler on a Flickable is delivered before
                    // its built-in wheel handling (see PageFlickable), so this takes over: a
                    // horizontal gesture scrolls the strip, a vertical wheel is forwarded to the
                    // page (root) instead of being eaten.
                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: (event) => {
                            const horizontal = Math.abs(event.angleDelta.x) > Math.abs(event.angleDelta.y)
                                || (event.pixelDelta.x !== 0
                                    && Math.abs(event.pixelDelta.x) > Math.abs(event.pixelDelta.y))
                            if (horizontal) {
                                const dx = event.pixelDelta.x !== 0
                                    ? event.pixelDelta.x : (event.angleDelta.x / 120) * 64
                                const maxX = Math.max(0, filmStrip.contentWidth - filmStrip.width)
                                filmStrip.contentX = Math.max(0, Math.min(maxX, filmStrip.contentX - dx))
                            } else {
                                const dy = event.pixelDelta.y !== 0
                                    ? event.pixelDelta.y : (event.angleDelta.y / 120) * root.wheelStep
                                const maxY = Math.max(0, root.contentHeight - root.height)
                                root.contentY = Math.max(0, Math.min(maxY, root.contentY - dy))
                            }
                            event.accepted = true
                        }
                    }

                    Row {
                        id: filmRow
                        spacing: Theme.spacingMedium

                        Repeater {
                            model: displaysColumn.displays
                            delegate: Column {
                                id: filmItem
                                required property var modelData
                                required property int index
                                spacing: 4
                                WatchFacePreview {
                                    diameter: 100
                                    layoutType: root.layoutTypeOf(filmItem.modelData)
                                    selected: filmItem.index === root.currentDisplayIndex
                                    // Only the selected face offers row targets - André:
                                    // "just limit the area clickable for that function". An
                                    // unselected thumbnail stays one target that selects it,
                                    // so the first click never edits a row by accident.
                                    rowsClickable: filmItem.index === root.currentDisplayIndex
                                    onRowClicked: (rowIndex) => root.editRow(rowIndex)
                                    // Real bug, 2026-08-11 (André: "I can't select it to
                                    // then change the top center bottom"). Making the
                                    // thumbnail open the layout picker took away the plain
                                    // "select this display" gesture, so the rows below could
                                    // not be reached at all. A click SELECTS; clicking the
                                    // one already selected opens the layout picker, which is
                                    // the same click-again-to-act pattern the rest of the
                                    // app uses and leaves "Change layout" as the explicit
                                    // route for anyone who does not discover it.
                                    // One handler, two gestures. TapHandler has no "taps"
                                    // property - double taps arrive as their own signal, and
                                    // onTapped still fires for the first tap of a double,
                                    // which is harmless here: it selects the display that is
                                    // about to have its layout changed anyway.
                                    TapHandler {
                                        onTapped: root.currentDisplayIndex = filmItem.index
                                        onDoubleTapped: {
                                            root.currentDisplayIndex = filmItem.index
                                            layoutPicker.openFor(filmItem.index)
                                        }
                                    }
                                }
                                Text {
                                    width: 100
                                    horizontalAlignment: Text.AlignHCenter
                                    text: filmItem.modelData.isBuiltIn
                                          ? (root.builtInScreenName(filmItem.modelData.template) || qsTr("Built-in"))
                                          : qsTr("Display %1").arg(filmItem.index + 1)
                                    color: filmItem.index === root.currentDisplayIndex
                                           ? Theme.text : Theme.mutedText
                                    font.pixelSize: Theme.fontSizeCaption
                                }
                                // Remove sits under the display it removes - André,
                                // 2026-08-11: the old full-size button in the row below "was
                                // out of place, too big compared to the text". Small, muted,
                                // and only on the selected face, so it cannot be hit while
                                // clicking rows on another one.
                                Text {
                                    width: 100
                                    horizontalAlignment: Text.AlignHCenter
                                    visible: filmItem.index === root.currentDisplayIndex
                                             && displaysColumn.displays.length > 1
                                             && !CustomModesService.writingMode
                                    text: qsTr("Remove")
                                    color: removeHover.hovered ? Theme.error : Theme.mutedText
                                    font.pixelSize: Theme.fontSizeCaption
                                    font.underline: removeHover.hovered
                                    Behavior on color { ColorAnimation { duration: 120 } }
                                    HoverHandler {
                                        id: removeHover
                                        cursorShape: Qt.PointingHandCursor
                                    }
                                    TapHandler {
                                        onTapped: {
                                            root.stageEdit({ "op": "remove",
                                                             "display": filmItem.index })
                                            if (root.currentDisplayIndex > 0)
                                                root.currentDisplayIndex--
                                        }
                                    }
                                }
                            }
                        }

                        // The free slot. Clicking it asks for a layout and adds that display,
                        // then selects it - so adding and choosing a layout are one gesture.
                        Column {
                            visible: displaysColumn.displays.length < root.maxDisplays
                            spacing: 4
                            // Real, 2026-08-25 (app-wide button coherence pass): a real tappable
                            // "add" control (TapHandler below), so it gets the same flat
                            // Theme.cardNested fill + quiet Theme.border hairline as every other
                            // control now, instead of a transparent circle with a hard outline.
                            Rectangle {
                                width: 100
                                height: 100
                                radius: 50
                                color: Theme.cardNested
                                border.width: 2
                                border.color: Theme.border
                                Text {
                                    anchors.centerIn: parent
                                    text: "+"
                                    color: Theme.mutedText
                                    font.pixelSize: 34
                                }
                                TapHandler { onTapped: layoutPicker.openFor(-1) }
                            }
                            Text {
                                width: 100
                                horizontalAlignment: Text.AlignHCenter
                                text: qsTr("Add display")
                                color: Theme.mutedText
                                font.pixelSize: Theme.fontSizeCaption
                            }
                        }
                    }
                }

                    // Scroll cues - André, 2026-08-11: "add a very light shadowed right arrow
                    // on the right bottom, centered compared to the displays, so people
                    // understand they need to move... and when we move the displays, and a
                    // left one is hidden, add a left arrow on left side."
                    //
                    // A horizontal strip that scrolls with no affordance is invisible: there
                    // is nothing on screen saying more displays exist off the edge. Each arrow
                    // shows only while there is actually something that way, so they double as
                    // the indicator of where you are in the strip.
                    Rectangle {
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: -14
                        width: root.arrowGutter - 4
                        height: root.arrowGutter - 4
                        radius: width / 2
                        color: Theme.card
                        opacity: leftArrowHover.hovered ? 0.95 : 0.65
                        visible: filmStrip.contentX > 1
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                        // chevronRight turned around, NOT a chevronLeft: the icon font is
                        // subset to only the codepoints this app uses (assets/fonts/
                        // NOTICE.md), so adding one means regenerating the font. Rotating
                        // costs nothing and cannot render as tofu. Found live, 2026-08-11 -
                        // Icons.chevronLeft does not exist, so the arrow drew an empty circle
                        // that is nearly invisible on a dark background, which is exactly what
                        // André saw as "missing the left arrow".
                        Icon {
                            anchors.centerIn: parent
                            glyph: Icons.chevronRight
                            rotation: 180
                            size: 18
                            color: Theme.text
                        }
                        HoverHandler { id: leftArrowHover; cursorShape: Qt.PointingHandCursor }
                        TapHandler {
                            onTapped: filmStrip.contentX =
                                Math.max(0, filmStrip.contentX - (100 + Theme.spacingMedium))
                        }
                    }

                    Rectangle {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: -14
                        width: root.arrowGutter - 4
                        height: root.arrowGutter - 4
                        radius: width / 2
                        color: Theme.card
                        opacity: rightArrowHover.hovered ? 0.95 : 0.65
                        visible: filmStrip.contentX < filmStrip.contentWidth - filmStrip.width - 1
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                        Icon {
                            anchors.centerIn: parent
                            glyph: Icons.chevronRight
                            size: 18
                            color: Theme.text
                        }
                        HoverHandler { id: rightArrowHover; cursorShape: Qt.PointingHandCursor }
                        TapHandler {
                            onTapped: filmStrip.contentX = Math.min(
                                filmStrip.contentWidth - filmStrip.width,
                                filmStrip.contentX + (100 + Theme.spacingMedium))
                        }
                    }
                }

                Text {
                    // André's own wording, 2026-08-11.
                    text: qsTr("Click a display to change it, double click to change layout, " +
                                "click on the numbers to edit data")
                    color: Theme.mutedText
                    font.pixelSize: Theme.fontSizeCaption
                }

                // The selected display's own rows.
                Column {
                    id: currentScreenColumn
                    width: parent.width
                    spacing: Theme.spacingSmall
                    visible: displaysColumn.displays.length > root.currentDisplayIndex
                             && root.currentDisplayIndex >= 0

                    readonly property var current: visible
                        ? displaysColumn.displays[root.currentDisplayIndex] : null

                    Row {
                        width: parent.width
                        spacing: Theme.spacingSmall
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: currentScreenColumn.current
                                ? qsTr("Display %1 - %2").arg(root.currentDisplayIndex + 1)
                                    .arg(root.layoutLabelOf(currentScreenColumn.current))
                                : ""
                            font.bold: true
                            color: Theme.text
                        }
                    }

                    // What each row holds, one line per row - André, 2026-08-11: "the list
                    // needs to be vertical and listing what is inside each, so people know.
                    // we can double the function of clicking on the number there, when we
                    // click on a sports". So each line is also a click target for that row,
                    // and is numbered to match the digit on the watch face above: the two are
                    // one control seen twice, not two controls.
                    //
                    // A graph display shows its graphed value against the squiggle and its
                    // data row against "1"; the middle field is that value's generated graph
                    // and is deliberately not listed, since nobody picks it.
                    Column {
                        width: parent.width
                        spacing: 2

                        Repeater {
                            model: currentScreenColumn.current
                                   ? currentScreenColumn.current.fields : []
                            delegate: Item {
                                id: valueLine
                                required property var modelData
                                required property int index

                                readonly property bool isGraph:
                                    currentScreenColumn.current
                                    && currentScreenColumn.current.templateId === 257
                                // The generated graph field - listed nowhere.
                                readonly property bool hidden: isGraph && index === 1
                                readonly property string marker:
                                    isGraph ? (index === 0 ? qsTr("graph") : "1")
                                            : String(index + 1)

                                width: parent.width
                                height: hidden ? 0 : valueText.implicitHeight + 8
                                visible: !hidden

                                // Background only - a SIBLING of the text, not its parent.
                                // Fading the container would fade the label with it.
                                //
                                // Opacity rather than a colour swap: animating
                                // transparent-to-card is what André saw flicker while
                                // scrolling in light mode, where Theme.card is nearly the
                                // page colour anyway. The green tint reads the same in both
                                // themes and matches the watch face's own row highlight -
                                // "in the display 1 the selection is a very nice green and
                                // appears correctly".
                                Rectangle {
                                    anchors.fill: parent
                                    radius: 6
                                    color: Theme.primary
                                    opacity: lineHover.hovered ? 0.16 : 0
                                    Behavior on opacity { NumberAnimation { duration: 120 } }
                                }

                                Row {
                                    anchors.left: parent.left
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.leftMargin: 4
                                    spacing: Theme.spacingSmall

                                    Text {
                                        width: 34
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: valueLine.marker
                                        color: Theme.mutedText
                                        font.pixelSize: Theme.fontSizeCaption
                                        font.bold: true
                                    }
                                    Text {
                                        id: valueText
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: (valueLine.modelData.values || [])
                                                .map(v => v.label).join(", ")
                                        color: Theme.text
                                        font.pixelSize: Theme.fontSizeBody
                                    }
                                }

                                HoverHandler {
                                    id: lineHover
                                    cursorShape: Qt.PointingHandCursor
                                }
                                TapHandler { onTapped: root.editRow(valueLine.index) }
                            }
                        }
                    }

                    // The per-row list used to live here. Removed 2026-08-11 at André's request -
                    // "you can remove also the top center bottom stuff because it will be
                    // integrated": a row is now edited by clicking it on the watch face above,
                    // so the list was a second control for the same thing.
                }
            }
        }
    }

    // Layout picker - one dialog for "change this display's layout" and "add a display",
    // since André's design makes them the same gesture.
    LayoutPickerDialog {
        id: layoutPicker
        types: root.displayTypes
        currentTemplateId: {
            const list = root.stagedDisplays()
            const at = layoutPicker.displayIndex
            return (at >= 0 && at < list.length) ? list[at].templateId : -1
        }
        anchors.centerIn: Overlay.overlay

        onLayoutChosen: (displayIndex, typeKey) => {
            if (displayIndex >= 0) {
                root.stageEdit({ "op": "setType", "display": displayIndex, "type": typeKey })
                root.currentDisplayIndex = displayIndex
                return
            }
            // Adding. The ceiling is checked against the STAGED count, so two staged adds
            // cannot overshoot it, and the message is the one André asked for.
            if (root.stagedDisplays().length >= root.maxDisplays) {
                maxDisplaysNotice.open()
                return
            }
            root.stageEdit({ "op": "add", "type": typeKey })
            root.currentDisplayIndex = root.stagedDisplays().length - 1
        }
    }

    ThemedDialog {
        id: maxDisplaysNotice
        title: qsTr("Max %1 screens").arg(root.maxDisplays)   // 4 on Traverse/Alpha, 8 on Ambit3
        standardButtons: Dialog.Ok
        anchors.centerIn: Overlay.overlay
        contentItem: Text {
            text: qsTr("This watch holds at most %1 displays per sport mode. " +
                        "Remove one before adding another.").arg(root.maxDisplays)
            wrapMode: Text.WordWrap
            color: Theme.text
            font.pixelSize: Theme.fontSizeBody
        }
    }

    // --- create / delete / multisport ---------------------------------------------------
    // Restored 2026-08-23 from the pre-scrub history line (the `appzone-compiler` worktree),
    // which is a wholly separate history - no common ancestor with main, so these never came
    // across in any merge. main already had the backend for all three
    // (/api/customodes/mode, /api/customodes/multisport, tools/sport_mode_manage.py, all
    // byte-exact and hardware-proven) but no UI to reach them - dead endpoints, the same
    // class of gap as the Training Program routes found earlier today. The dialogs and the
    // CustomModesService properties they need are ported verbatim; only the page wiring is
    // new, kept minimal so main's own newer page work is untouched.
    CreateSportModeDialog {
        id: createModeDialog
        anchors.centerIn: Overlay.overlay
        // The Ambit1/2 family gets SuuntoLink's own create list, Adventure Racing among it.
        suuntoLinkList: DeviceCapabilities.supportsLegacySportModeManage
        maxNameLength: root.maxModeNameLength
        onCreateRequested: (name, activityId) =>
            CustomModesService.createMode(name, activityId, DeviceService.model)
    }

    // Delete one sport mode or multisport (Ambit1/2, watch-protocol/10 L3; the Ambit3 family as
    // Android, 2026-11-26): the watch's region is saved first, then rewritten without it.
    ThemedDialog {
        id: deleteDialog
        property string targetName: ""
        property bool multisport: false
        function ask(name, isMultisport) {
            targetName = name
            multisport = isMultisport
            open()
        }
        title: qsTr("Delete this sport mode?")
        parent: Overlay.overlay
        anchors.centerIn: Overlay.overlay
        width: Math.min(440, (parent ? parent.width : 440) - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Text {
            // An Ambit2 multisport takes the modes only it uses with it, as SuuntoLink's capture
            // shows; an Ambit3's leaves them (tools/sport_mode_manage.py delete_multisport).
            text: deleteDialog.multisport && DeviceCapabilities.supportsLegacySportModeManage
                  ? qsTr("\"%1\" and the sport modes only it uses are removed from the watch. "
                         + "A copy of the watch's sport modes is saved first.").arg(deleteDialog.targetName)
                  : deleteDialog.multisport
                  ? qsTr("\"%1\" is removed from the watch; the sport modes it uses stay. "
                         + "A copy of the watch's sport modes is saved first.").arg(deleteDialog.targetName)
                  : qsTr("\"%1\" is removed from the watch. A copy of the watch's sport modes "
                         + "is saved first.").arg(deleteDialog.targetName)
            wrapMode: Text.WordWrap
            color: Theme.text
            font.pixelSize: Theme.fontSizeBody
        }
        onAccepted: {
            root.manageMessage = ""
            if (multisport)
                CustomModesService.deleteMultisport(targetName)
            else
                CustomModesService.deleteMode(targetName)
        }
    }

    MultisportEditorDialog {
        id: multisportEditor
        anchors.centerIn: Overlay.overlay
        maxNameLength: root.maxModeNameLength
        onSaveRequested: (action, originalName, name, activityId, legs) => {
            // Editing sends the combo's ORIGINAL name as the one to find and the new one as a
            // rename, since a rename and a leg change arrive together from one Save.
            if (action === "edit")
                CustomModesService.saveMultisport("edit", originalName, activityId, legs,
                                                   originalName === name ? "" : name)
            else
                CustomModesService.saveMultisport("create", name, activityId, legs)
        }
    }

    DataPickerDialog {
        id: dataPicker
        modeName: root.selectedMode ? root.selectedMode.name : ""
        modeIndex: root.selectedModeIndex
        hasPendingEdits: root.hasPendingEdits
        appCount: root.selectedMode ? (root.selectedMode.appCount || 0) : 0
        anchors.centerIn: Overlay.overlay

        // Staged, not written - one Save means one region write, the same as every other
        // display edit on this page.
        onRowChosen: (displayIndex, rowName, fieldIds) => root.stageEdit({
            "op": "setRow",
            "display": displayIndex,
            "row": rowName.charAt(0) + rowName.slice(1).toLowerCase(),
            "values": fieldIds
        })
    }
}
