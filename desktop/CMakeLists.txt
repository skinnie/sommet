cmake_minimum_required(VERSION 3.21)
project(Sommet VERSION 0.2.75 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.5 REQUIRED COMPONENTS Core Gui Qml Quick QuickControls2 QuickDialogs2
    Network Sql)

# Webcam barcode scanning for Ember meals (André, 2026-09-27; issue #20): Qt Multimedia grabs the
# webcam, ZXing-C++ (Apache-2.0, fetched and built static here) reads EAN/UPC. Optional - a kit
# without Qt Multimedia still builds, the meal dialog just has no Scan button. CI/release installs
# the module (install-qt-action `modules: qtmultimedia`, aqt `-m qtmultimedia`).
option(SOMMET_WEBCAM_SCAN "Webcam barcode scanning in Ember (needs Qt Multimedia)" ON)
set(SOMMET_HAS_WEBCAM_SCAN OFF)
set(SOMMET_SCAN_QML "")
set(SOMMET_SCAN_SOURCES "")
if(SOMMET_WEBCAM_SCAN)
    find_package(Qt6 QUIET COMPONENTS Multimedia)
    if(TARGET Qt6::Multimedia)
        include(FetchContent)
        set(ZXING_READERS ON CACHE BOOL "" FORCE)
        set(ZXING_WRITERS OFF CACHE STRING "" FORCE)
        set(ZXING_C_API OFF CACHE BOOL "" FORCE)
        set(ZXING_EXAMPLES OFF CACHE BOOL "" FORCE)
        set(ZXING_BLACKBOX_TESTS OFF CACHE BOOL "" FORCE)
        set(ZXING_UNIT_TESTS OFF CACHE BOOL "" FORCE)
        set(ZXING_PYTHON_MODULE OFF CACHE BOOL "" FORCE)
        set(_sommet_shared ${BUILD_SHARED_LIBS})
        set(BUILD_SHARED_LIBS OFF)   # static: nothing extra to ship next to the app
        # ZXing's own sources need C++20 (its public headers are C++17, which the app stays on).
        set(CMAKE_CXX_STANDARD 20)
        # ...and it is plain C++: our AUTOMOC would try to moc its optional ZXingQt.h.
        set(_sommet_automoc ${CMAKE_AUTOMOC})
        set(CMAKE_AUTOMOC OFF)
        FetchContent_Declare(zxing
            GIT_REPOSITORY https://github.com/zxing-cpp/zxing-cpp.git
            GIT_TAG v3.1.1
            GIT_SHALLOW TRUE)
        FetchContent_MakeAvailable(zxing)
        set(BUILD_SHARED_LIBS ${_sommet_shared})
        set(CMAKE_CXX_STANDARD 17)
        set(CMAKE_AUTOMOC ${_sommet_automoc})
        set(SOMMET_HAS_WEBCAM_SCAN ON)
        set(SOMMET_SCAN_QML qml/components/EmberScanView.qml)
        set(SOMMET_SCAN_SOURCES src/services/barcodescanner.h src/services/barcodescanner.cpp
            src/services/barcodedecode.h src/services/barcodedecode.cpp)
        message(STATUS "Webcam barcode scanning: ON (Qt Multimedia + ZXing-C++ v3.1.1)")
    else()
        message(STATUS "Webcam barcode scanning: OFF (Qt Multimedia not in this Qt kit)")
    endif()
endif()

# Optional, local-only extensions. OFF by default, so the public app and every CI/release
# build contain nothing from it. Turn ON (-DSOMMET_PERSONAL=ON) to compile in private modules
# dropped under desktop/personal/ (a git-ignored, never-shipped directory) via AppExtensions.
# The wiring here is generic and content-free; nothing about any specific extension is tracked.
option(SOMMET_PERSONAL "Build local-only personal extensions from desktop/personal/" OFF)

# Step 6 (Maps) - two real backends tried and abandoned, both after real hardware testing:
# maplibre-native-qt (a separate ~1.7GB build) crashed outright (std::bad_alloc, reproducible
# even under forced software OpenGL, so not a driver quirk); Qt's own built-in "osm"
# GeoServices plugin kept showing a "missing API key" watermark that its documented
# parameters couldn't clear (this Qt 6.12 build's plugin binary has none of the documented
# "osm.mapping.*" parameter strings at all - checked directly with `strings`, not guessed a
# third time). MapView.qml is now a plain direct XYZ tile renderer instead - no
# GeoServices plugin, no Qt6::Location/Qt6::Positioning dependency at all. See MapView.qml
# and V3_CHANGELOG.md, 2026-08-07.

qt_standard_project_setup(REQUIRES 6.5)

qt_add_executable(sommet_app
    src/main.cpp
)

# The QML module URI is "SommetUi" (below), which Qt materialises as a "SommetUi" directory
# in the build tree. The module is deliberately NOT named "Sommet": the program file is named
# "Sommet" (OUTPUT_NAME below), and a file and a directory of the same name can't share the
# build folder (on macOS APFS / Windows the case-insensitive match is enough - the linker failed
# with "ld: open() failed, errno=21 (Is a directory)" on the first Mac build). The CMake target
# is "sommet_app" for the same reason. MACOSX_BUNDLE makes the
# macOS output a real Sommet.app (the release .dmg wraps it); WIN32_EXECUTABLE drops the
# console window on the Windows GUI build. All three are no-ops on Linux except the rename.
set_target_properties(sommet_app PROPERTIES
    OUTPUT_NAME Sommet
    MACOSX_BUNDLE TRUE
    WIN32_EXECUTABLE TRUE
    # Without these, Qt stamps the macOS Info.plist with its placeholders: CFBundleIdentifier
    # com.yourcompany.sommet_app and CFBundleName sommet_app (the internal target name). The app
    # already brands itself Sommet everywhere else and writes QSettings under com.sommet.Sommet,
    # so align the bundle identity to match (spotted on the first Mac build, 2026-08-27).
    MACOSX_BUNDLE_GUI_IDENTIFIER com.sommet.Sommet
    MACOSX_BUNDLE_BUNDLE_NAME Sommet
    # Finder/Dock icon for Sommet.app. Names the icon file Qt stamps into Info.plist as
    # CFBundleIconFile; the matching packaging/icon.icns is copied into Contents/Resources by
    # the if(APPLE) block below. Without this the .app showed a blank/generic icon even though
    # the running window icon (setWindowIcon, icon.png) was correct.
    MACOSX_BUNDLE_ICON_FILE icon.icns
    # Qt defaults CFBundleShortVersionString to major.minor only ("0.2"), so 0.2.0/0.2.1/0.2.2
    # all showed as "0.2" in Finder Get Info and the About box - users couldn't tell builds
    # apart when reporting bugs. Stamp the full project version into both version keys.
    MACOSX_BUNDLE_SHORT_VERSION_STRING ${PROJECT_VERSION}
    MACOSX_BUNDLE_BUNDLE_VERSION ${PROJECT_VERSION}
    # Qt's default keys + NSCameraUsageDescription for the webcam barcode scanner.
    MACOSX_BUNDLE_INFO_PLIST ${CMAKE_CURRENT_SOURCE_DIR}/macos/Info.plist.in
)

# OS-level app icon (Finder/Dock on macOS, .exe/Explorer/taskbar on Windows). Both slots are
# fed by the same artwork as the runtime window icon - regenerate all three files with
# tools/packaging/make_desktop_app_icon.py. Linux has no per-binary icon slot; it uses the
# runtime setWindowIcon(icon.png) in main.cpp (and a .desktop file's Icon= at install time).
if(APPLE)
    # Copy icon.icns into Sommet.app/Contents/Resources (where CFBundleIconFile points).
    target_sources(sommet_app PRIVATE packaging/icon.icns)
    set_source_files_properties(packaging/icon.icns PROPERTIES
        MACOSX_PACKAGE_LOCATION "Resources")
elseif(WIN32)
    # Compile the .ico into the executable's resources so Explorer/taskbar show it. CMake
    # routes .rc files to the platform resource compiler (windres for MinGW, rc for MSVC).
    target_sources(sommet_app PRIVATE packaging/sommet.rc)
endif()

# Pure-QML singletons - see qml/Theme.qml's own header comment for why these are QML, not
# C++ types: no native state or backend calls belong in any of them. MUST be set before
# qt_add_qml_module() below, not after: it reads this property while generating qmldir, so
# setting it later writes every one of these as a plain type instead of `singleton NAME ...`
# - real bug, found 2026-08-07 on the first real build (every Theme/Icons property came back
# undefined at runtime, see V3_CHANGELOG.md for the full symptom and how it was traced).
set_source_files_properties(qml/Theme.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/FeatureFlags.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/DeviceCapabilities.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/Icons.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/ActivityTypes.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/WatchUnits.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/ActivityMetrics.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/TotalsFacts.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/NavBus.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/KailashSync.qml qml/BikeDevices.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/DateFormat.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/SunTimes.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/FunFacts.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/viewmodels/HomeViewModel.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/viewmodels/WeatherViewModel.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/MapService.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/viewmodels/ActivityViewModel.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/viewmodels/RouteViewModel.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/PlanStore.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)
set_source_files_properties(qml/TrainingPlanSync.qml PROPERTIES
    QT_QML_SINGLETON_TYPE true
)

qt_add_qml_module(sommet_app
    URI SommetUi
    VERSION 1.0
    QML_FILES
        qml/Main.qml
        qml/Theme.qml
        qml/FeatureFlags.qml
        qml/DeviceCapabilities.qml
        qml/Icons.qml
        qml/ActivityTypes.qml
        qml/ActivityViewLogic.js
        qml/ActivityChartDraw.js
        qml/SwimWorkout.js
        qml/SportPicture.js
        qml/components/Card.qml
        qml/components/SommetMark.qml
        qml/components/PageFlickable.qml
        qml/components/ErrorBanner.qml
        qml/components/MapWindow.qml
        qml/components/LayoutPickerDialog.qml
        qml/components/CreateSportModeDialog.qml
        qml/components/MultisportEditorDialog.qml
        qml/components/ThemedDialog.qml
        qml/components/BrytonProfileDialog.qml
        qml/components/ClockSyncDialog.qml
        qml/components/ActivityRow.qml
        qml/components/DemoDevicePicker.qml
        qml/components/LoadingPill.qml
        qml/components/PoiHowTo.qml
        qml/WatchUnits.qml
        qml/ActivityMetrics.qml
        qml/TotalsFacts.qml
        qml/NavBus.qml
        qml/BikeDevices.qml
        qml/KailashSync.qml
        qml/DateFormat.qml
        qml/SunTimes.qml
        qml/FunFacts.qml
        qml/components/TotalsCard.qml
        qml/components/HomeLocationDialog.qml
        qml/components/LoadCompareDialog.qml
        qml/components/PlaceSearchBar.qml
        qml/pages/TotalsPage.qml
        qml/pages/CalendarPage.qml
        qml/pages/GearPage.qml
        qml/pages/CoachPage.qml
        qml/components/Icon.qml
        qml/components/RoundedComboBox.qml
        qml/components/ThemedMenu.qml
        qml/components/ThemedMenuItem.qml
        qml/components/ViewModeToggle.qml
        qml/components/RoundedButton.qml
        qml/components/RoundedSlider.qml
        qml/components/RoundedTextField.qml
        qml/components/RoundedCheckBox.qml
        qml/components/RoundedRadioButton.qml
        qml/components/RoundedSwitch.qml
        qml/components/PulseDots.qml
        qml/components/StatusChip.qml
        qml/components/StatusNote.qml
        qml/components/UpdateNotice.qml
        qml/components/SearchField.qml
        qml/components/ThemedToolTip.qml
        qml/components/InfoDot.qml
        qml/components/EmptyState.qml
        qml/components/StatTile.qml
        qml/components/SegmentedControl.qml
        qml/components/SkeletonList.qml
        qml/components/SettingsSection.qml
        qml/components/ActivityBadge.qml
        qml/components/SportPicture.qml
        qml/components/WatchFacePreview.qml
        qml/components/DataPickerDialog.qml
        qml/components/NavItem.qml
        qml/components/NavRail.qml
        qml/components/PagePlaceholder.qml
        qml/components/WeatherCard.qml
        qml/components/ActivityWeather.qml
        qml/components/EmberMealDialog.qml
        qml/components/SuuntoLinkWarning.qml
        qml/components/SyncProgressBanner.qml
        ${SOMMET_SCAN_QML}
        qml/components/MapView.qml
        qml/components/ActivityCard.qml
        qml/components/ActivityDetail.qml
        qml/components/ActivityOverview.qml
        qml/components/OverlayChart.qml
        qml/components/SwimLengthsChart.qml
        qml/components/RuleOutputChart.qml
        qml/components/EtrexIcon.qml
        qml/components/BikeComputerIcon.qml
        qml/components/EdgeIcon.qml
        qml/components/KarooIcon.qml
        qml/components/MageneIcon.qml
        qml/components/ProfileSyncPrompt.qml
        qml/components/ScaleSetupDialog.qml
        qml/components/MageneSettingsPanel.qml
        qml/components/BrytonBackupSection.qml
        qml/components/BrytonBleSettingsPanel.qml
        qml/components/MageneScreensPanel.qml
        qml/components/BrytonScreensPanel.qml
        qml/components/RouteLibraryView.qml
        qml/components/BrytonIcon.qml
        qml/components/WahooIcon.qml
        qml/components/WahooScreensPanel.qml
        qml/components/WahooSettingsPanel.qml
        qml/components/WahooRoutesPanel.qml
        qml/components/WahooWorkoutsPanel.qml
        qml/components/WahooMapsPanel.qml
        qml/components/IntervalsIcon.qml
        qml/MapService.qml
        qml/PlanStore.qml
        qml/TrainingPlanSync.qml
        qml/viewmodels/HomeViewModel.qml
        qml/viewmodels/WeatherViewModel.qml
        qml/viewmodels/ActivityViewModel.qml
        qml/viewmodels/RouteViewModel.qml
        qml/pages/HomePage.qml
        qml/pages/ActivitiesPage.qml
        qml/pages/PlanRoutePage.qml
        qml/pages/RacePlanPage.qml
        qml/pages/PoisPage.qml
        qml/pages/OfflineMapsPage.qml
        qml/pages/BackupPage.qml
        qml/pages/SyncPage.qml
        qml/pages/FirmwarePage.qml
        qml/pages/WatchSettingsPage.qml
        qml/pages/GpsSettingsPage.qml
        qml/pages/EdgeScreensPage.qml
        qml/pages/CiqUpdatesPage.qml
        qml/pages/SmartSensorPage.qml
        qml/pages/SettingsPage.qml
        qml/pages/SportModesPage.qml
        qml/pages/WeightPage.qml
        qml/pages/HealthPage.qml
        qml/pages/EmberPage.qml
        qml/components/EmberBars.qml
        qml/components/MetricChart.qml
        qml/pages/AppZonePage.qml
        qml/pages/TrainingProgramPage.qml
        qml/pages/GpsTrackPodPage.qml
        qml/pages/SuuntoT6Page.qml
    # Step 10+ pages/components get added here as they're built - each spec step should
    # compile independently, so this list grows incrementally rather than all at once.
    SOURCES
        src/appextensions.h
        src/appextensions.cpp
        src/services/backendprocess.h
        src/services/backendprocess.cpp
        src/services/deviceservice.h
        src/services/deviceservice.cpp
        src/services/logservice.h
        src/services/logservice.cpp
        src/services/weatherservice.h
        src/services/weatherservice.cpp
        src/services/activityweatherservice.h
        src/services/activityweatherservice.cpp
        src/services/sleepscore.h
        src/services/sleepscore.cpp
        src/services/emberfoodservice.h
        src/services/emberfoodservice.cpp
        ${SOMMET_SCAN_SOURCES}
        src/services/activityservice.h
        src/services/activityservice.cpp
        src/services/gearservice.h
        src/services/gearservice.cpp
        src/services/raceservice.h
        src/services/raceservice.cpp
        src/services/coachservice.h
        src/services/coachservice.cpp
        src/services/routeservice.h
        src/services/routeservice.cpp
        src/services/poiservice.h
        src/services/poiservice.cpp
        src/services/backupservice.h
        src/services/backupservice.cpp
        src/services/syncservice.h
        src/services/syncservice.cpp
        src/services/connectionsservice.h
        src/services/connectionsservice.cpp
        src/services/freefilename.h
        src/services/localfileservice.h
        src/services/localfileservice.cpp
        src/services/garminservice.h
        src/services/garminservice.cpp
        src/services/weightservice.h
        src/services/weightservice.cpp
        src/services/healthservice.h
        src/services/healthservice.cpp
        src/services/intervalsservice.h
        src/services/intervalsservice.cpp
        src/services/appzoneservice.h
        src/services/appzoneservice.cpp
        src/services/kailashservice.h
        src/services/kailashservice.cpp
        src/services/settingswriteservice.h
        src/services/settingswriteservice.cpp
        src/services/customodesservice.h
        src/services/customodesservice.cpp
        src/services/appsservice.h
        src/services/appsservice.cpp
        src/services/tilecachepaths.h
        src/services/tilecacheservice.h
        src/services/tilecacheservice.cpp
        src/services/smartsensorservice.h
        src/services/smartsensorservice.cpp
        src/services/edgescreensservice.h
        src/services/edgescreensservice.cpp
        src/services/ciqupdatesservice.h
        src/services/ciqupdatesservice.cpp
        src/services/updateservice.h
        src/services/updateservice.cpp
        src/services/trainingprogramservice.h
        src/services/trainingprogramservice.cpp
    RESOURCES
        assets/fonts/MaterialSymbolsRounded.ttf
        # Apache-2.0 asks every binary to carry the licence of the ZXing-C++ code linked in
        # (webcam barcode scan) - embedded here, so it ships inside the app on every platform.
        licenses/zxing-cpp-LICENSE.txt
        packaging/icon.png
        # Coach's bundled catalogue (2026-08-21) - a copy of coach/data/systm-sample.json.
        # coach/ itself is gitignored / not part of this public repo (its own README says
        # so explicitly), so CoachService reads its own tracked copy here, not that path.
        assets/coach/systm-sample.json
        # What the activity screen shows per sport - a copy of shared/activity_view.json made by
        # tools/gen_activity_view.py (the same copy Android bundles). Edit shared/, not this.
        assets/activity_view.json
        # assets/map/osm-raster-style.json was MapLibre's own style file - unused since the
        # 2026-08-07 switch to Qt's built-in "osm" plugin, left on disk but out of the build
)

target_link_libraries(sommet_app PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Qml
    Qt6::Quick
    Qt6::QuickControls2
    Qt6::Network
    Qt6::Sql
)
if(SOMMET_HAS_WEBCAM_SCAN)
    target_link_libraries(sommet_app PRIVATE Qt6::Multimedia ZXing::ZXing)
    target_compile_definitions(sommet_app PRIVATE SOMMET_HAS_WEBCAM_SCAN)
endif()

# qt_add_qml_module's auto-generated type-registration file (sommet_app_qmltyperegistrations.cpp)
# looks up each QML_ELEMENT header by bare filename (__has_include(<deviceservice.h>)), not by
# its path under src/services/ - needs that directory on the include path explicitly, or every
# one of those checks silently fails and the include gets skipped (2026-08-07, first real build).
target_include_directories(sommet_app PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/services
)

# IntervalsService's own repo-root path for launching tools/workout_gui.py / dist/<os>/ - see
# that Service's own header comment for why this is baked in at configure time rather than
# guessed at runtime.
target_compile_definitions(sommet_app PRIVATE
    SOMMET_REPO_ROOT="${CMAKE_CURRENT_SOURCE_DIR}/.."
    # Single source of truth for the app version: the CMake project() version,
    # surfaced to QML via QCoreApplication::applicationVersion (Qt.application.version).
    # Previously the About card hardcoded "v0.2.1" and silently drifted from PROJECT_VERSION.
    APP_VERSION="${PROJECT_VERSION}"
)

# Local-only extensions (see the SOMMET_PERSONAL option above). When ON, define the guard for
# main.cpp's hook and pull in every desktop/personal/*.cmake, which add their own sources / QML
# to the sommet target. When OFF (public + CI + release default) this whole block is skipped,
# so the build is byte-for-byte the public app. CONFIGURE_DEPENDS re-globs when files change.
if(SOMMET_PERSONAL)
    target_compile_definitions(sommet_app PRIVATE SOMMET_PERSONAL)
    file(GLOB _sommet_personal_ext CONFIGURE_DEPENDS
        "${CMAKE_CURRENT_SOURCE_DIR}/personal/*.cmake")
    foreach(_ext ${_sommet_personal_ext})
        message(STATUS "Sommet: including local extension ${_ext}")
        include(${_ext})
    endforeach()
endif()
