#include "activityservice.h"
#include "backenderror.h"
#include "sport_names_generated.h"
#include "apppaths.h"
#include "freefilename.h"

#include <QDebug>
#include <QRegularExpression>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QTimer>
#include <QPointer>
#include <QSqlDatabase>
#include <QThreadPool>
#include <QThread>
#include <QCoreApplication>
#include <QtMath>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QDateTime>
#include <QHash>
#include <QMap>
#include <QNetworkReply>
#include <QHttpMultiPart>
#include <QNetworkRequest>
#include <QSet>
#include <QSettings>
#include <QSqlError>
#include <QSqlQuery>
#include <QStandardPaths>
#include <QUrl>
#include <QUrlQuery>
#include <QXmlStreamReader>
#include <QXmlStreamWriter>

#include "samemove.h"

// Short test entry: under two minutes AND under 100 m. Hiding them was for the developer's own
// testing (2026-08-24: "it was tests for our app"), so it is off here: everyone sees every
// recording, as the Suunto app does. The personal build turns it on. Android's twin is
// SportNames.HIDE_SHORT_TEST_ACTIVITIES / isJunkActivity.
static constexpr bool kHideShortTestActivities = false;
static bool isJunkActivity(int durationS, double distanceM)
{
    return kHideShortTestActivities && durationS < 120 && distanceM < 100.0;
}

// Done indoors (Zwift, trainer, treadmill, indoor rower, gym, pool): no real GPS track. A Zwift
// ride does carry positions, but they are the virtual world's, laid over the Pacific - its map,
// that ocean's weather and "hours outside" in Totals were all wrong (André, 2026-10-24). Same
// words as Android's SportNames.isIndoorSport; an intervals.icu import keeps its sport in `name`
// ("Indoor cycling"). SQLite's LIKE ignores ASCII case.
// Start minute ("yyyy-MM-ddTHH:mm") before which a move counts as older (sync/13: 90 days).
static QString lightCutoffMinute()
{
    return QDateTime::currentDateTimeUtc().addDays(-90).toString(Qt::ISODate).left(16);
}

static const QString kNotIndoorName = QStringLiteral(
    "COALESCE(name,'') NOT LIKE '%indoor%' AND COALESCE(name,'') NOT LIKE '%virtual%' "
    "AND COALESCE(name,'') NOT LIKE '%trainer%' AND COALESCE(name,'') NOT LIKE '%treadmill%' "
    "AND COALESCE(name,'') NOT LIKE '%pool%'");

// Indoor intervals.icu imports keep no track: drops the ones fetched before that rule, and any a
// shared-store pull brings back. They came from intervals.icu, so nothing is lost for good.
static void dropIndoorImportTracks(QSqlDatabase &db)
{
    QSqlQuery q(db);
    q.exec(QStringLiteral(
        "UPDATE activities SET track_json = '' WHERE source = 'intervals' "
        "AND COALESCE(track_json,'') NOT IN ('', '[]') AND NOT (%1)").arg(kNotIndoorName));
}

// An intervals.icu activity that has no positions there: the track backfill skips it from now on.
static void markNoTrack(QSqlDatabase &db, const QString &externalId)
{
    QSqlQuery q(db);
    q.prepare(QStringLiteral("INSERT OR IGNORE INTO intervals_no_track (external_id) VALUES (?)"));
    q.addBindValue(externalId);
    q.exec();
}


static const QString kBackendBase = QStringLiteral("http://127.0.0.1:8766");

ActivityService::ActivityService(QObject *parent) : QObject(parent)
{
    openDatabase();
    // The watch the last read was about, kept across launches: without it the first read of
    // a session asked with known_count 0, and over Bluetooth that re-read the whole move log
    // (~430 KB, several minutes) to find one new move (P5Q, 2026-11-21).
    m_lastDevice = QSettings().value(QStringLiteral("activities/lastDevice")).toString();
    QFile cfg(QStringLiteral(":/qt/qml/SommetUi/assets/activity_view.json"));
    if (cfg.open(QIODevice::ReadOnly))
        m_viewConfig = QJsonDocument::fromJson(cfg.readAll()).object().toVariantMap();
    else
        qWarning() << "activity_view.json missing from resources";
    const QByteArray zones = QSettings().value(QStringLiteral("activity/zoneGroups")).toByteArray();
    if (!zones.isEmpty())
        m_zoneGroups = QJsonDocument::fromJson(zones).array().toVariantList();
}

void ActivityService::setLoading(bool value)
{
    if (m_loading == value)
        return;
    m_loading = value;
    emit loadingChanged();
}

void ActivityService::setLastError(const QString &message)
{
    m_lastError = message;
    emit lastErrorChanged();
}

// Parses exactly the shape tools/exercise_log.py's to_gpx() produces - see this class's own
// header comment. Deliberately narrow (no namespace-prefix handling, no alternate GPX
// dialects) since this only ever reads GPX this project generated itself, not arbitrary
// third-party files - that's a different, real need (Routes' "Import GPX" in Step 8) with
// its own, more defensive parser, not this one.
QVariantMap ActivityService::parseGpx(const QString &gpxText)
{
    QVariantMap result;
    result[QStringLiteral("name")] = QString();
    result[QStringLiteral("durationSeconds")] = 0;
    result[QStringLiteral("distanceMeters")] = 0;
    result[QStringLiteral("ascentMeters")] = 0;
    // kcal straight off the watch (see exercise_log.py's own comment on the unit). 0 means
    // "not recorded" - an older GPX in the cache predates this field entirely, and the UI
    // hides the figure rather than claiming the move cost nothing.
    result[QStringLiteral("energyKcal")] = 0;
    result[QStringLiteral("sportTypeRaw")] = -1;
    result[QStringLiteral("startTime")] = QString();
    // Richer summary metrics carried through from the watch log header (exercise_log.py).
    // -1 / 0 mean "not recorded" so the UI can hide the figure rather than show a false 0.
    result[QStringLiteral("avgHr")] = 0;
    result[QStringLiteral("maxHr")] = 0;
    result[QStringLiteral("avgCadence")] = 0;
    result[QStringLiteral("maxCadence")] = 0;
    result[QStringLiteral("avgSpeedMh")] = 0;     // metres/hour, watch's own unit
    result[QStringLiteral("maxSpeedMh")] = 0;
    result[QStringLiteral("descentMeters")] = 0;
    result[QStringLiteral("recoverySeconds")] = 0;
    result[QStringLiteral("peakTrainingEffect")] = 0;   // value*10 (35 -> 3.5)
    result[QStringLiteral("poolLengths")] = 0;
    result[QStringLiteral("maxAltitudeMeters")] = 0;
    // Shots a Suunto Traverse Alpha counted while hunting (exercise_log.py: <shots> in the
    // extensions, one <wpt> of <type>shot</type> per shot that has a position). 0 = none.
    result[QStringLiteral("shots")] = 0;
    // HRV (rMSSD, ms) computed by exercise_log.py from this move's raw R-R (needs a Smart
    // Sensor belt); 0 = none recorded. hrvResting flags a lie-still HRV test (a 5+5 or similar)
    // vs a workout that merely logged R-R - only resting ones feed the Health HRV series.
    // hrvOrthoDrop is the standing-vs-lying RMSSD drop % for a 5+5 (0 when not an orthostatic).
    result[QStringLiteral("hrvRmssd")] = 0;
    result[QStringLiteral("hrvResting")] = 0;
    result[QStringLiteral("hrvOrthoDrop")] = 0;

    QVariantList track;
    QVariantList shotPoints;          // [{lat, lon, time}] - where each shot was counted
    QXmlStreamReader xml(gpxText);
    QString currentTag;
    QString pendingLat, pendingLon, pendingEle;
    QString wptLat, wptLon, wptTime, wptType;
    bool inExtensions = false;
    bool inWpt = false;

    while (!xml.atEnd()) {
        const auto token = xml.readNext();
        if (token == QXmlStreamReader::StartElement) {
            const QString tag = xml.name().toString();
            if (tag == QStringLiteral("extensions")) {
                inExtensions = true;
            } else if (tag == QStringLiteral("trkpt")) {
                pendingLat = xml.attributes().value(QStringLiteral("lat")).toString();
                pendingLon = xml.attributes().value(QStringLiteral("lon")).toString();
                pendingEle.clear();
            } else if (tag == QStringLiteral("wpt")) {
                inWpt = true;
                wptLat = xml.attributes().value(QStringLiteral("lat")).toString();
                wptLon = xml.attributes().value(QStringLiteral("lon")).toString();
                wptTime.clear();
                wptType.clear();
            }
            currentTag = tag;
        } else if (token == QXmlStreamReader::EndElement) {
            const QString tag = xml.name().toString();
            if (tag == QStringLiteral("extensions"))
                inExtensions = false;
            if (tag == QStringLiteral("trkpt")) {
                QVariantMap point;
                point[QStringLiteral("lat")] = pendingLat.toDouble();
                point[QStringLiteral("lon")] = pendingLon.toDouble();
                point[QStringLiteral("ele")] = pendingEle.toDouble();
                track.append(point);
            }
            if (tag == QStringLiteral("wpt")) {
                inWpt = false;
                if (wptType == QStringLiteral("shot")) {
                    QVariantMap shot;
                    shot[QStringLiteral("lat")] = wptLat.toDouble();
                    shot[QStringLiteral("lon")] = wptLon.toDouble();
                    shot[QStringLiteral("time")] = wptTime;
                    shotPoints.append(shot);
                }
            }
            currentTag.clear();
        } else if (token == QXmlStreamReader::Characters && !xml.isWhitespace()) {
            const QString text = xml.text().toString();
            if (inWpt) {
                // A waypoint's own name, time and type stay with the waypoint: they are not the
                // move's name or start time.
                if (currentTag == QStringLiteral("time"))
                    wptTime = text;
                else if (currentTag == QStringLiteral("type"))
                    wptType = text;
            } else if (currentTag == QStringLiteral("name")) {
                result[QStringLiteral("name")] = text;
            } else if (currentTag == QStringLiteral("ele")) {
                pendingEle = text;
            } else if (currentTag == QStringLiteral("time")
                       && result[QStringLiteral("startTime")].toString().isEmpty()) {
                result[QStringLiteral("startTime")] = text;
            } else if (inExtensions && currentTag == QStringLiteral("duration")) {
                result[QStringLiteral("durationSeconds")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("distance")) {
                result[QStringLiteral("distanceMeters")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("ascent")) {
                result[QStringLiteral("ascentMeters")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("energy")) {
                result[QStringLiteral("energyKcal")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("sport_type")) {
                result[QStringLiteral("sportTypeRaw")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("avg_hr")) {
                result[QStringLiteral("avgHr")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("max_hr")) {
                result[QStringLiteral("maxHr")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("avg_cadence")) {
                result[QStringLiteral("avgCadence")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("max_cadence")) {
                result[QStringLiteral("maxCadence")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("avg_speed")) {
                result[QStringLiteral("avgSpeedMh")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("max_speed")) {
                result[QStringLiteral("maxSpeedMh")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("descent")) {
                result[QStringLiteral("descentMeters")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("recovery_time")) {
                result[QStringLiteral("recoverySeconds")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("peak_training_effect")) {
                result[QStringLiteral("peakTrainingEffect")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("pool_lengths")) {
                result[QStringLiteral("poolLengths")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("shots")) {
                result[QStringLiteral("shots")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("max_altitude")) {
                result[QStringLiteral("maxAltitudeMeters")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("hrv_rmssd")) {
                result[QStringLiteral("hrvRmssd")] = text.toDouble();
            } else if (inExtensions && currentTag == QStringLiteral("hrv_resting")) {
                result[QStringLiteral("hrvResting")] = text.toInt();
            } else if (inExtensions && currentTag == QStringLiteral("hrv_ortho_drop")) {
                result[QStringLiteral("hrvOrthoDrop")] = text.toDouble();
            }
        }
    }

    // Derived: average pace (seconds per km). Prefer the watch's own avg speed; fall back to
    // distance/duration. 0 when there's no distance to pace against.
    const double distM = result.value(QStringLiteral("distanceMeters")).toDouble();
    const double durS = result.value(QStringLiteral("durationSeconds")).toDouble();
    const double avgSpeedMh = result.value(QStringLiteral("avgSpeedMh")).toDouble();
    double paceSecPerKm = 0;
    if (avgSpeedMh > 0)
        paceSecPerKm = 3600.0 * 1000.0 / avgSpeedMh;   // (s/h)*(m/km) / (m/h) = s/km
    else if (distM > 0 && durS > 0)
        paceSecPerKm = durS / (distM / 1000.0);
    result[QStringLiteral("paceSecPerKm")] = paceSecPerKm;

    // If the watch didn't record an average speed (older GPX, or a sport that doesn't), derive
    // it from distance/duration so the Avg-speed column still has something to show. The watch's
    // own value (moving average) is preferred when present.
    if (avgSpeedMh <= 0 && distM > 0 && durS > 0)
        result[QStringLiteral("avgSpeedMh")] = distM / (durS / 3600.0);

    result[QStringLiteral("track")] = track;
    result[QStringLiteral("shotPoints")] = shotPoints;
    return result;
}

void ActivityService::refresh()
{
    setLoading(true);
    setLastError(QString());
    // Read EVERY connected watch, each scoped to its own USB serial, so two watches of the same
    // model (two Ambit3 Peaks) don't collapse into one identity and clobber each other's history
    // (André, 2026-09-04). Falls back to the single pinned read when the device list isn't
    // available (BLE, or an older/erroring backend).
    refreshAllWatches();
}

void ActivityService::refreshAllWatches()
{
    const QUrl url(kBackendBase + QStringLiteral("/api/devices"));
    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    connect(reply, &QNetworkReply::finished, this, [this, reply] {
        reply->deleteLater();
        const bool netOk = reply->error() == QNetworkReply::NoError;
        const auto root = netOk ? QJsonDocument::fromJson(reply->readAll()).object()
                                : QJsonObject{};
        const auto watches = root.value(QStringLiteral("watches")).toArray();
        // No watch at all - nothing on the cable, no Bluetooth link, not Testing mode: there is
        // nothing to read, so show what's saved straight away. Asking the backend anyway took
        // seconds and ended in an error a new user without a watch could do nothing about
        // (desktop audit 2026-10-29).
        if (netOk && root.value(QStringLiteral("ok")).toBool() && watches.isEmpty()
            && root.contains(QStringLiteral("readsWithoutUsb"))
            && !root.value(QStringLiteral("readsWithoutUsb")).toBool()) {
            const bool reload = m_activities.isEmpty();
            const bool flagsMoved = !m_ok;
            if (reload)
                dbLoadAll();
            m_ok = true;                     // no watch is not a failure to load
            setLoading(false);
            // Only when something moved: every page visit calls refresh(), and a needless
            // activitiesChanged makes every page re-total the whole history (P5Q, 2026-11-20).
            if (reload || flagsMoved)
                emit activitiesChanged();
            return;
        }
        if (!netOk || !root.value(QStringLiteral("ok")).toBool() || watches.isEmpty()) {
            // No enumerable USB watches (BLE handshake, no watch, or backend error): keep the
            // original single-read behaviour, which also covers the BLE path server-side.
            // One at a time: the read under way ends with the list up to date, and whoever
            // asked meanwhile sees that (m_watchReadsInFlight).
            if (m_watchReadsInFlight > 0)
                return;
            requestActivities(dbKnownCount(m_lastDevice), false);
            return;
        }
        m_pendingWatchReads = watches.size();
        m_watchReadsChanged = false;
        for (const auto &wv : watches) {
            const auto w = wv.toObject();
            readWatchActivities(w.value(QStringLiteral("productId")).toInt(),
                                w.value(QStringLiteral("serial")).toString());
        }
    });
}

void ActivityService::readWatchActivities(int productId, const QString &serial,
                                          bool retriedFromZero)
{
    // Identity for this physical watch: its serial when we have one (unique even between two
    // same-model watches), else the product-id hex as a fallback. The backend echoes this same
    // string back as the response "device", so rows key to it consistently.
    const QString tag = !serial.isEmpty()
        ? serial
        : QStringLiteral("0x") + QString::number(productId, 16);
    QString path = QStringLiteral("/api/activities?known_count=%1&device=%2")
                       .arg(retriedFromZero ? 0 : dbKnownCount(tag)).arg(productId);
    if (!serial.isEmpty())
        path += QStringLiteral("&serial=") + QString::fromUtf8(QUrl::toPercentEncoding(serial));

    QNetworkReply *reply = m_network.get(QNetworkRequest(QUrl(kBackendBase + path)));
    connect(reply, &QNetworkReply::finished, this,
            [this, reply, productId, serial, tag, retriedFromZero] {
        reply->deleteLater();
        auto finishOne = [this] {
            if (--m_pendingWatchReads <= 0) {
                m_pendingWatchReads = 0;
                setLoading(false);
                const bool flagsMoved = !m_ok || m_showingCachedData;
                m_ok = true;                 // an empty result is a valid "no activities" state
                m_showingCachedData = false;
                // One reload + de-dupe after every watch is in, and only when a watch brought
                // something: the reload takes 1-2 s on an old PC, and with a watch plugged in
                // every visit to Activities, Calendar or Totals read the watch again and paid it
                // (2026-11-20, André: "i click on a menu and it takes like 3s to open").
                const bool reload = m_watchReadsChanged || m_activities.isEmpty();
                if (reload)
                    dbLoadAll();
                if (reload || flagsMoved)
                    emit activitiesChanged();
            }
        };
        if (reply->error() != QNetworkReply::NoError) { finishOne(); return; }
        const auto root = QJsonDocument::fromJson(reply->readAll()).object();
        if (!root.value(QStringLiteral("ok")).toBool()) { finishOne(); return; }

        // Watch log wrapped/reset since our cache was built: our cached indices for this watch no
        // longer mean the same moves. Re-read this one watch from scratch, once.
        const int totalEntries = root.value(QStringLiteral("total_entries")).toInt();
        if (!retriedFromZero && totalEntries < dbKnownCount(tag)) {
            dbClear(tag);
            m_watchReadsChanged = true;
            readWatchActivities(productId, serial, /*retriedFromZero=*/true);
            return;                          // this slot's finishOne fires on the retry's reply
        }

        // A real watch always names itself (serial); only Testing mode's sample reply may not.
        QString device = root.value(QStringLiteral("device")).toString();
        if (device.isEmpty())
            device = QStringLiteral("demo");
        const auto rawList = root.value(QStringLiteral("activities")).toArray();
        if (!rawList.isEmpty())
            m_watchReadsChanged = true;
        for (const auto &rawValue : rawList) {
            const auto rawObj = rawValue.toObject();
            const int index = rawObj.value(QStringLiteral("index")).toInt();
            const QString gpxText = rawObj.value(QStringLiteral("gpx")).toString();
            const QString fitBase64 = rawObj.value(QStringLiteral("fit_base64")).toString();
            const QVariantMap parsed = parseGpx(gpxText);
            const QJsonValue ruleOutputs = rawObj.value(QStringLiteral("rule_outputs"));
            const QString ruleOutputsJson = ruleOutputs.isObject()
                ? QString::fromUtf8(QJsonDocument(ruleOutputs.toObject()).toJson(
                      QJsonDocument::Compact))
                : QString();
            dbInsert(index, device, parsed, gpxText, fitBase64, ruleOutputsJson);
        }
        readWatchSteps(productId, serial);
        finishOne();
    });
}

// Each watch's own days, kept apart: {watch: {date: value}} at byKey (André, 2026-10-26: "it
// should import from any, so we can merge"). The list Health shows (mergedKey, [{date, value}])
// is, per day:
//  - steps (sum = true): the SUM of every watch's count. André, 2026-12-13: he wears one watch at
//    a time and changes watch during the week, even within a day ("no one wears two watches");
//    a watch left on the desk adds its 0.
//  - activity kcal (sum = false): the highest value any watch has, as before.
// A newer read of a day replaces that watch's older one (today's count grows). The list kept
// before watches were told apart stays, as "earlier": a day it has counts as at least that much.
// Same rule as Android's AmbitSteps.ts storeByWatch().
static QJsonObject storeByWatch(QSettings &s, const QString &byKey, const QString &mergedKey,
                                const QString &watch, const QMap<QString, double> &days,
                                bool sum = false)
{
    QJsonObject all = QJsonDocument::fromJson(s.value(byKey).toString().toUtf8()).object();
    if (!s.contains(byKey)) {
        QJsonObject earlier;
        for (const auto &v : QJsonDocument::fromJson(
                 s.value(mergedKey).toString().toUtf8()).array()) {
            const auto o = v.toObject();
            const QString d = o.value(QStringLiteral("date")).toString();
            if (!d.isEmpty() && o.value(QStringLiteral("value")).isDouble())
                earlier.insert(d, o.value(QStringLiteral("value")));
        }
        if (!earlier.isEmpty())
            all.insert(QStringLiteral("earlier"), earlier);
    }
    QJsonObject mine = all.value(watch).toObject();
    for (auto it = days.constBegin(); it != days.constEnd(); ++it)
        mine.insert(it.key(), it.value());
    all.insert(watch, mine);
    s.setValue(byKey, QString::fromUtf8(QJsonDocument(all).toJson(QJsonDocument::Compact)));

    QMap<QString, double> merged;
    const QString earlierKey = QStringLiteral("earlier");
    for (auto w = all.constBegin(); w != all.constEnd(); ++w) {
        if (sum && w.key() == earlierKey)
            continue;
        const QJsonObject perDay = w.value().toObject();
        for (auto d = perDay.constBegin(); d != perDay.constEnd(); ++d) {
            const double v = d.value().toDouble();
            if (sum)
                merged.insert(d.key(), merged.value(d.key(), 0.0) + v);
            else if (!merged.contains(d.key()) || v > merged.value(d.key()))
                merged.insert(d.key(), v);
        }
    }
    if (sum) {
        const QJsonObject earlier = all.value(earlierKey).toObject();
        for (auto d = earlier.constBegin(); d != earlier.constEnd(); ++d)
            if (!merged.contains(d.key()) || d.value().toDouble() > merged.value(d.key()))
                merged.insert(d.key(), d.value().toDouble());
    }
    QJsonArray out;
    for (auto it = merged.constBegin(); it != merged.constEnd(); ++it)
        out.append(QJsonObject{{QStringLiteral("date"), it.key()},
                               {QStringLiteral("value"), it.value()}});
    s.setValue(mergedKey, QString::fromUtf8(QJsonDocument(out).toJson(QJsonDocument::Compact)));
    return all;
}

void ActivityService::readWatchSteps(int productId, const QString &serial)
{
    QString path = QStringLiteral("/api/watch/steps");
    if (productId > 0) {
        path += QStringLiteral("?device=%1").arg(productId);
        if (!serial.isEmpty())
            path += QStringLiteral("&serial=") + QString::fromUtf8(QUrl::toPercentEncoding(serial));
    }
    QNetworkReply *reply = m_network.get(QNetworkRequest(QUrl(kBackendBase + path)));
    const QString lastDevice = m_lastDevice;
    connect(reply, &QNetworkReply::finished, this, [reply, serial, lastDevice] {
        reply->deleteLater();
        if (reply->error() != QNetworkReply::NoError)
            return;
        const auto root = QJsonDocument::fromJson(reply->readAll()).object();
        // Testing mode's sample days are never stored: they would mix into the real history.
        if (!root.value(QStringLiteral("ok")).toBool() || root.value(QStringLiteral("demo")).toBool())
            return;
        // Which watch this read is: the serial asked for (cable), the backend's "device" (its
        // serial over Bluetooth), else the watch the activity read just named.
        QString watch = !serial.isEmpty() ? serial
                                          : root.value(QStringLiteral("device")).toString();
        if (watch.isEmpty())
            watch = !lastDevice.isEmpty() ? lastDevice : QStringLiteral("watch");
        QSettings s;

        // health/watchSteps: one count per day, kept beyond the watch's own 30 days.
        QMap<QString, double> steps;
        for (const auto &v : root.value(QStringLiteral("days")).toArray()) {
            const auto o = v.toObject();
            const QString d = o.value(QStringLiteral("date")).toString();
            if (!d.isEmpty() && o.value(QStringLiteral("steps")).isDouble())
                steps.insert(d, o.value(QStringLiteral("steps")).toDouble());
        }
        const QJsonObject stepsByWatch = storeByWatch(
            s, QStringLiteral("health/watchStepsByWatch"), QStringLiteral("health/watchSteps"),
            watch, steps, /*sum=*/true);

        // The same read carries the watch's "Activity" display (tools/ambit_steps.py):
        // health/watchActivity = [{date, value kcal}], one per day (the watch keeps 7 days).
        QMap<QString, double> kcal;
        const auto activity = root.value(QStringLiteral("activity")).toObject();
        for (const auto &v : activity.value(QStringLiteral("week")).toArray()) {
            const auto o = v.toObject();
            const QString d = o.value(QStringLiteral("date")).toString();
            if (!d.isEmpty() && o.value(QStringLiteral("kcal")).isDouble())
                kcal.insert(d, o.value(QStringLiteral("kcal")).toDouble());
        }
        storeByWatch(s, QStringLiteral("health/watchActivityByWatch"),
                     QStringLiteral("health/watchActivity"), watch, kcal);

        // health/watchRecovery = a recovery snapshot {time, hours, peak, spanHours} (time = the
        // watch's newest quarter-hour sample), kept per watch. Health shows the one from the
        // watch with the most steps on its snapshot's day - the one that was worn, not one left
        // on the desk at 0 h - and the newest on a tie.
        const auto recovery = root.value(QStringLiteral("recovery")).toObject();
        const auto samples = recovery.value(QStringLiteral("samples")).toArray();
        QJsonObject snaps = QJsonDocument::fromJson(
            s.value(QStringLiteral("health/watchRecoveryByWatch")).toString().toUtf8()).object();
        if (recovery.value(QStringLiteral("hours")).isDouble() && !samples.isEmpty()) {
            double peak = 0;
            for (const auto &v : samples)
                peak = qMax(peak, v.toObject().value(QStringLiteral("hours")).toDouble());
            snaps.insert(watch, QJsonObject{
                {QStringLiteral("time"),
                 samples.last().toObject().value(QStringLiteral("time")).toString()},
                {QStringLiteral("hours"), recovery.value(QStringLiteral("hours")).toDouble()},
                {QStringLiteral("peak"), peak},
                {QStringLiteral("spanHours"), samples.size() * 0.25}});
            s.setValue(QStringLiteral("health/watchRecoveryByWatch"),
                       QString::fromUtf8(QJsonDocument(snaps).toJson(QJsonDocument::Compact)));
        }
        // Only snapshots from the newest day compete: steps from different days don't compare,
        // and a watch last read days ago on a long day would otherwise keep winning.
        QString newestDay;
        for (auto it = snaps.constBegin(); it != snaps.constEnd(); ++it)
            newestDay = qMax(newestDay,
                             it.value().toObject().value(QStringLiteral("time")).toString().left(10));
        QJsonObject best;
        double bestSteps = -1;
        for (auto it = snaps.constBegin(); it != snaps.constEnd(); ++it) {
            const QJsonObject snap = it.value().toObject();
            const QString time = snap.value(QStringLiteral("time")).toString();
            if (time.left(10) != newestDay)
                continue;
            const double daySteps = stepsByWatch.value(it.key()).toObject()
                                        .value(time.left(10)).toDouble();
            if (daySteps > bestSteps || (daySteps == bestSteps
                    && time > best.value(QStringLiteral("time")).toString())) {
                best = snap;
                bestSteps = daySteps;
            }
        }
        if (!best.isEmpty())
            s.setValue(QStringLiteral("health/watchRecovery"),
                       QString::fromUtf8(QJsonDocument(best).toJson(QJsonDocument::Compact)));

        // health/watchAscent = the Ambit3 Vertical's ascent history at its last read (week, this
        // year, total, since the reset; tools/ambit_steps.py decode_ascent), with the watch's
        // time. The newest read wins: it is that watch's own running record, not a daily count.
        const auto ascent = root.value(QStringLiteral("ascent")).toObject();
        if (!ascent.isEmpty()) {
            QJsonObject snap = ascent;
            snap.insert(QStringLiteral("time"), root.value(QStringLiteral("timestamp")).toString().left(16));
            snap.insert(QStringLiteral("watch"), watch);
            s.setValue(QStringLiteral("health/watchAscent"),
                       QString::fromUtf8(QJsonDocument(snap).toJson(QJsonDocument::Compact)));
        }
    });
}

QVariantMap ActivityService::intervalsStreamMap() const
{
    const QString raw = QSettings().value(
        QStringLiteral("intervals/streamMap")).toString();
    if (raw.isEmpty())
        return {};
    const auto doc = QJsonDocument::fromJson(raw.toUtf8());
    return doc.isObject() ? doc.object().toVariantMap() : QVariantMap{};
}

QString ActivityService::intervalsStreamFor(const QString &app) const
{
    return intervalsStreamMap().value(app).toString();
}

void ActivityService::setIntervalsStreamFor(const QString &app, const QString &stream)
{
    QVariantMap map = intervalsStreamMap();
    // Empty / "custom" (the default) means "developer field only" - drop the key entirely so
    // the request carries no mapping for this app.
    if (stream.isEmpty() || stream == QStringLiteral("custom"))
        map.remove(app);
    else
        map.insert(app, stream);
    QSettings().setValue(QStringLiteral("intervals/streamMap"),
                         QString::fromUtf8(QJsonDocument(QJsonObject::fromVariantMap(map))
                                               .toJson(QJsonDocument::Compact)));
}

void ActivityService::requestActivities(int knownCount, bool alreadyRetried)
{
    // Experimental "mark synced workouts as synced" toggle (DeviceService persists it to
    // this same QSettings key; read here rather than coupling the two services). When on,
    // ask the backend to write the watch's per-move synced flag after this read. Off by
    // default - see DeviceService::markSyncedEnabled's header comment.
    const bool markSynced =
        QSettings().value(QStringLiteral("experimental/markSynced"), false).toBool();
    QString path = QStringLiteral("/api/activities?known_count=%1").arg(knownCount);
    if (markSynced)
        path += QStringLiteral("&mark_synced=1");
    // Optional per-app "send this logged Suunto App output to intervals.icu as <native stream>"
    // mapping (off by default; the custom developer field is always emitted regardless). Stored
    // as a JSON object {appName: stream}; passed to exercise_log.py as repeated ?map=APP=STREAM
    // so the generated FIT already carries the native stream for those apps.
    const auto streamMap = intervalsStreamMap();
    for (auto it = streamMap.constBegin(); it != streamMap.constEnd(); ++it) {
        const QString pair = it.key() + QStringLiteral("=") + it.value().toString();
        path += QStringLiteral("&map=") + QString::fromUtf8(
            QUrl::toPercentEncoding(pair));
    }
    const QUrl url(kBackendBase + path);
    ++m_watchReadsInFlight;
    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    connect(reply, &QNetworkReply::finished, this, [this, reply, knownCount, alreadyRetried] {
        reply->deleteLater();
        --m_watchReadsInFlight;

        if (reply->error() != QNetworkReply::NoError) {
            setLoading(false);
            // Show whatever cache we have; only re-parse if it isn't loaded yet (avoids a full
            // re-parse on a revisit while the watch is unreachable - André, 2026-09-20).
            const bool wasOk = m_ok, reload = m_activities.isEmpty();
            m_ok = reload ? dbLoadAll() : true;
            if (!m_ok)
                setLastError(backendErrorText(reply));
            if (reload || wasOk != m_ok)     // see refreshAllWatches(): no needless re-totals
                emit activitiesChanged();
            return;
        }

        const auto doc = QJsonDocument::fromJson(reply->readAll());
        const auto root = doc.object();
        const bool liveOk = root.value(QStringLiteral("ok")).toBool();
        if (!liveOk) {
            setLoading(false);
            const bool wasOk = m_ok, reload = m_activities.isEmpty();
            m_ok = reload ? dbLoadAll() : true;
            if (!m_ok)
                setLastError(root.value(QStringLiteral("stderr")).toString());
            if (reload || wasOk != m_ok)
                emit activitiesChanged();
            return;
        }

        // Real total entry count straight from the watch (exercise_log.py's own
        // master.json, see server.py's own comment) - if it's LESS than what we already
        // knew, the watch's log wrapped/reset since our database was built, so our cached
        // indices no longer mean the same activities. One automatic retry from scratch
        // (known_count 0) rather than silently mixing old and new data under the same idx.
        // Which watch this response is about (backend device_key()). If it differs from the
        // watch our known_count was computed against, the backend may have skipped the wrong
        // activities - re-fetch once, scoped to the real watch, before touching the cache.
        // A real watch always names itself (serial); only Testing mode's sample reply may not.
        QString device = root.value(QStringLiteral("device")).toString();
        if (device.isEmpty())
            device = QStringLiteral("demo");
        if (!alreadyRetried && knownCount > 0 && !device.isEmpty()
            && device != m_lastDevice) {
            m_lastDevice = device;
            QSettings().setValue(QStringLiteral("activities/lastDevice"), device);
            requestActivities(dbKnownCount(device), true);
            return;
        }
        if (device != m_lastDevice)
            QSettings().setValue(QStringLiteral("activities/lastDevice"), device);
        m_lastDevice = device;

        const int totalEntries = root.value(QStringLiteral("total_entries")).toInt();
        if (totalEntries < knownCount && !alreadyRetried) {
            dbClear(device);            // only this watch's rows; other watches' histories stay
            requestActivities(0, true);
            return;
        }

        const auto rawList = root.value(QStringLiteral("activities")).toArray();
        for (const auto &rawValue : rawList) {
            const auto rawObj = rawValue.toObject();
            const int index = rawObj.value(QStringLiteral("index")).toInt();
            const QString gpxText = rawObj.value(QStringLiteral("gpx")).toString();
            const QString fitBase64 = rawObj.value(QStringLiteral("fit_base64")).toString();
            const QVariantMap parsed = parseGpx(gpxText);
            // Logged Suunto App outputs (ruleoutput1..5), when present: stored verbatim as the
            // backend's compact JSON, re-emitted to QML as `ruleOutputs` from the cache.
            const QJsonValue ruleOutputs = rawObj.value(QStringLiteral("rule_outputs"));
            const QString ruleOutputsJson = ruleOutputs.isObject()
                ? QString::fromUtf8(QJsonDocument(ruleOutputs.toObject()).toJson(
                      QJsonDocument::Compact))
                : QString();
            dbInsert(index, device, parsed, gpxText, fitBase64, ruleOutputsJson);
        }

        setLoading(false);
        // The fetch succeeded, so ok is true even if the list is empty: an empty result is
        // "no recorded activities on the watch", a valid state the page renders as such - NOT
        // "couldn't load". Real, 2026-08-16: a reset/empty watch (a freshly-flashed Kailash,
        // whose ExerciseLog region is absent) came back with 0 activities, and because
        // dbLoadAll() returns false for an empty database, ok flipped to false and the page
        // showed the error banner. Load the (possibly empty) rows, but don't let that decide ok.
        //
        // Only re-parse the whole cache when the watch actually returned rows (dbInsert above
        // wrote them) or nothing is loaded yet. ActivitiesPage.onCompleted re-runs refresh() on
        // every visit, and re-parsing the entire history each time - even with 0 new rows - is
        // what made opening the page slow with a large cache (André, 2026-09-20). Other sources
        // (intervals/Garmin imports) rebuild via their own dbLoadAll + activitiesChanged.
        const bool reload = !rawList.isEmpty() || m_activities.isEmpty();
        const bool flagsMoved = !m_ok || m_showingCachedData;
        if (reload)
            dbLoadAll();
        m_ok = true;
        m_showingCachedData = false;
        if (reload || flagsMoved)
            emit activitiesChanged();

        if (device != QStringLiteral("demo"))
            readWatchSteps();

        // Auto-export new watch moves to intervals.icu when the scope opts in (suunto/all).
        // exportToIntervals() only uploads rows not already marked exported, so this is a
        // no-op when nothing is new. eTrex auto-export is handled on GarminService's own sync.
        const QString scope = intervalsExportScope();
        if (scope == QStringLiteral("suunto") || scope == QStringLiteral("all"))
            exportToIntervals();

        // Sommet Sync (#SYNC-2): after a watch read, converge with the user's own shared store -
        // push these moves and pull any logged on another device. No-op when unconfigured/busy.
        sommetSyncNow();
    });
}

void ActivityService::openDatabase()
{
    // A named connection (not the default one) - QML_SINGLETON means exactly one instance
    // of this class ever exists, but naming it anyway avoids the classic Qt trap where a
    // second addDatabase() call with the default connection name silently steals the first.
    m_db = QSqlDatabase::addDatabase(QStringLiteral("QSQLITE"), QStringLiteral("activities"));
    const QString dir = AppPaths::databaseDir();   // user-chosen data location (Settings -> Database)
    QDir().mkpath(dir);
    m_db.setDatabaseName(dir + QStringLiteral("/activities.db"));
    if (!m_db.open()) {
        setLastError(m_db.lastError().text());
        return;
    }
    QSqlQuery q(m_db);
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS activities ("
        "idx INTEGER PRIMARY KEY, name TEXT, duration_s INTEGER, distance_m REAL, "
        "ascent_m REAL, energy_kcal INTEGER, sport_type_raw INTEGER, start_time TEXT, "
        "track_json TEXT, gpx_text TEXT, fit_base64 TEXT)"));
    // Migration for caches created before logged-Suunto-App outputs (ruleoutput1..5) existed:
    // add the column if absent. ALTER fails harmlessly with "duplicate column name" on an
    // already-migrated DB, so the ignored error is by design (same no-op-on-exists idiom).
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN rule_outputs_json TEXT"));
    // Blended imports (André, 2026-08-18): where a row came from. NULL/'watch' = read off the
    // watch (the default and everything that already exists); 'intervals' = pulled from
    // intervals.icu. external_id is the remote id, used to de-dup on re-import. Both ALTERs are
    // no-ops (ignored "duplicate column name") on an already-migrated DB.
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN source TEXT"));
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN external_id TEXT"));
    // The device/app a move was recorded on (André, 2026-08-24) - meaningful for imports
    // (Garmin, Zwift, a phone app…); watch moves leave it empty (the watch is implied).
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN device TEXT"));
    // Whether a watch activity has been uploaded to intervals.icu (export), so we don't
    // re-upload it every sync. 1 = uploaded. Imports never set this.
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN exported INTEGER"));
    // Multi-watch keying (André, 2026-08-26: "can we interchange watches?"). The table was
    // keyed by idx alone, so watch B's index-0 REPLACE'd watch A's index-0. Re-key to
    // (idx, device) so several watches' histories coexist. Detect the old idx-only PK via
    // pragma and rebuild once. Watch rows that predate the device tag (device NULL/empty) are
    // dropped here and re-read from the watch on the next sync; imports (device set, negative
    // idx) copy across unchanged.
    {
        bool tableExists = false, deviceInPk = false;
        QSqlQuery info(m_db);
        info.exec(QStringLiteral("PRAGMA table_info(activities)"));
        while (info.next()) {
            tableExists = true;
            if (info.value(1).toString() == QStringLiteral("device")
                && info.value(5).toInt() > 0)
                deviceInPk = true;
        }
        if (tableExists && !deviceInPk) {
            q.exec(QStringLiteral("BEGIN TRANSACTION"));
            q.exec(QStringLiteral(
                "CREATE TABLE activities_rekey ("
                "idx INTEGER, name TEXT, duration_s INTEGER, distance_m REAL, ascent_m REAL, "
                "energy_kcal INTEGER, sport_type_raw INTEGER, start_time TEXT, track_json TEXT, "
                "gpx_text TEXT, fit_base64 TEXT, rule_outputs_json TEXT, source TEXT, "
                "external_id TEXT, device TEXT, exported INTEGER, PRIMARY KEY(idx, device))"));
            q.exec(QStringLiteral(
                "INSERT INTO activities_rekey SELECT idx, name, duration_s, distance_m, "
                "ascent_m, energy_kcal, sport_type_raw, start_time, track_json, gpx_text, "
                "fit_base64, rule_outputs_json, source, external_id, device, exported "
                "FROM activities WHERE device IS NOT NULL AND device != ''"));
            q.exec(QStringLiteral("DROP TABLE activities"));
            q.exec(QStringLiteral("ALTER TABLE activities_rekey RENAME TO activities"));
            q.exec(QStringLiteral("COMMIT"));
        }
    }
    // Sommet Sync (#SYNC-2): last-modified time (ms) driving last-writer-wins against the shared
    // self-hosted store. Set on every dbInsert; a pulled row carries the origin's value. Added
    // AFTER the re-key above, whose rebuild column list doesn't include it - adding it before would
    // be silently dropped when the re-key rebuilds the table (the bug that made a fresh DB pull 0).
    // No-op ("duplicate column") once present. Rows predating it read as 0 and push once (harmless).
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN updated_at INTEGER"));
    // The move's start as a true UTC instant (epoch s), for rows whose start_time is a local time
    // without a zone (intervals.icu's start_date_local). The duplicate check (samemove.h) compares
    // starts in UTC only, so a copy never depends on this computer's time zone. NULL = start_time
    // already carries its zone (watch, FIT, Suunto). Same rule as updated_at: after the re-key.
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN start_utc INTEGER"));
    // Moving time (s): the FIT's timer time, beside duration_s (its total time) - sync/06,
    // 2026-11-18. An Edge 500 file held 9 min of riding and a 16 h stop, and the Coach counted
    // 16.5 h; a brevet's sleep stops aren't training either. NULL = not known (watch moves, rows
    // from before; a stored FIT is read once to fill it, see backfillMovingTimes()).
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN moving_s INTEGER"));
    // Testing mode's sample moves used to arrive with no device, so the (idx, device) key never
    // matched and each demo sync added them again (3 moves x 14 on André's cache, 2026-09-27),
    // and their tracks never loaded. Only that reply is device-less: keep one copy, tag it "demo".
    q.exec(QStringLiteral(
        "DELETE FROM activities WHERE device IS NULL AND rowid NOT IN "
        "(SELECT MIN(rowid) FROM activities WHERE device IS NULL GROUP BY idx)"));
    q.exec(QStringLiteral("UPDATE OR REPLACE activities SET device = 'demo' WHERE device IS NULL"));
    // Deleted-activity tombstones (André, 2026-08-25). One row per deleted activity, keyed by
    // start-time|name (the same identity dedupeActivities() collapses on), so a deleted move
    // stays gone across every future watch re-sync and intervals/Garmin re-import - the watch's
    // circular log has no delete of its own, so this is the only durable way to keep it gone.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS deleted_activities (key TEXT PRIMARY KEY)"));

    // Sommet Sync (#SYNC-2): tombstones keyed by the cross-device sync uid (device|start-minute),
    // separate from deleted_activities (start-time|name) because the shared store identifies a
    // record by uid. A delete pushes its uid here + to the server's `deleted` set; a pulled delete
    // lands here so a later watch re-read can't resurrect it. dbLoadAll skips rows whose uid is in
    // here, same protection as the start|name tombstones.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS sommet_deleted (uid TEXT PRIMARY KEY)"));
    // Sync ledger (#SYNC-8, docs/sync-ledger-plan.md): what the NAS already holds of each move, so
    // a push sends only the records whose updated_at moved since, not the whole library. A pulled
    // record is entered too, so it isn't echoed back. sommet_deleted_sent: deletions already sent.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS sommet_ledger (uid TEXT PRIMARY KEY, sent_updated_at INTEGER NOT NULL)"));
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS sommet_deleted_sent (uid TEXT PRIMARY KEY)"));
    // intervals.icu activities the last import didn't list, with when that was first seen
    // (ms). One missing reply isn't a delete: the prune waits for a second import a day later.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS intervals_missing (external_id TEXT PRIMARY KEY, since INTEGER)"));
    // Original FITs the NAS has confirmed (Sommet Sync uid). Only these may be dropped locally in
    // "nas" originals mode; a row not in here keeps its FIT until the NAS has it.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS sommet_fit_pushed (uid TEXT PRIMARY KEY)"));
    // sync/14: Tracks ("gpx") and original FITs ("fit") still only on the previous Sommet Sync
    // server after a move to another one; copied back at the start of each sync.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS sommet_rescue (uid TEXT, fmt TEXT, PRIMARY KEY (uid, fmt))"));
    emit sommetRescueChanged();
    // sync/08: each move's track version (Sommet Sync uid -> ms). A "Split here" raises it, so the
    // other devices fetch the shortened track and FIT again instead of keeping the whole file.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS sommet_track_rev (uid TEXT PRIMARY KEY, rev INTEGER)"));
    // sync/06: the file a "Split here" cut, kept as it was recorded.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS split_originals (idx INTEGER, device TEXT, start_time TEXT, "
        "fit_base64 TEXT, split_at INTEGER, split_on INTEGER)"));

    // One-time migration to serial-based watch identity (2026-09-04): watch activities used to
    // be tagged by product-id hex ("0x1b"); they are now tagged by the watch's USB serial so two
    // same-model watches stay distinct. Old product-id-tagged watch rows would otherwise show as
    // duplicates of the freshly re-read serial-tagged ones (different device -> both survive the
    // de-dupe). Clear those old rows ONCE; they re-read from the watch on the next sync. Imports
    // (device 'intervals'/'garmin'/…) and already-serial rows are untouched. Matched by the
    // product-id-hex shape: "0x" + up to four hex digits.
    if (!QSettings().value(QStringLiteral("activities/serialTagMigrationDone"), false).toBool()) {
        q.exec(QStringLiteral(
            "DELETE FROM activities WHERE device GLOB '0x[0-9a-fA-F]*' "
            "AND length(device) <= 6"));
        QSettings().setValue(QStringLiteral("activities/serialTagMigrationDone"), true);
    }

    // Bike-computer sync history (André, 2026-09-04): every device ride file we've already
    // handled (imported OR skipped as a duplicate), keyed "kind|filename". Next sync pulls only
    // files NOT in here, so a re-sync doesn't re-pull and re-decode all 50 rides to add 3 - the
    // "history like FreeFileSync" idea. Cheap and separate from the activities table (duplicates
    // leave no activity row but must still be remembered so they aren't re-processed).
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS bike_seen (key TEXT PRIMARY KEY)"));

    // intervals.icu activities found to have no positions (a trainer ride filed as "Ride", a
    // pool swim): asked once, not on every backfill run. Without this they stayed pending for
    // good, and once the newest pending were all such rides the backfill never reached an older
    // outdoor one. Android's twin is IntervalsTracks' intervals_no_track_v1.
    q.exec(QStringLiteral(
        "CREATE TABLE IF NOT EXISTS intervals_no_track (external_id TEXT PRIMARY KEY)"));
    // The list figures parseGpx() reads from a watch move's GPX (HR, cadence, pace, ...), kept so
    // the library load doesn't parse every GPX again: 2 s of a 3 s load (P5Q library, 2026-11-20).
    // Tagged with a hash of the GPX it came from, so any write of gpx_text makes it stale.
    // Added after every table rebuild above, so none of them drops it.
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN gpx_extras_json TEXT"));
    // Light library (sync/13): track_remote = 1 when this move's Track is kept on the server (the
    // NAS or intervals.icu) and not here; track_cached_at = when an opened older move's Track was
    // fetched back (those count against the size limit, oldest dropped first).
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN track_remote INTEGER"));
    q.exec(QStringLiteral("ALTER TABLE activities ADD COLUMN track_cached_at INTEGER"));
    // Sommet Sync finds a move by (device, start minute) for every record it applies, deletes,
    // fetches or sends. Without this index each lookup read the whole table (0.4 s on 4,700
    // moves), and a full pull of 4,800 records held the window for half an hour: the P5Q "hang",
    // 2026-11-20. The expression must stay exactly substr(start_time,1,16) for SQLite to use it.
    q.exec(QStringLiteral(
        "CREATE INDEX IF NOT EXISTS activities_device_minute "
        "ON activities(device, substr(start_time,1,16))"));
    dropIndoorImportTracks(m_db);

    // Light library: Tracks left on the server free their space inside the file, not on disk.
    // When more than 100 MB and a third of the file is free, rewrite it once at start (VACUUM
    // copies only the live rows: ~40 MB of a 535 MB file after the trim, 2026-11-20).
    {
        QSqlQuery fl(m_db);
        qint64 freePages = 0, pages = 0, pageSize = 4096;
        if (fl.exec(QStringLiteral("PRAGMA freelist_count")) && fl.next()) freePages = fl.value(0).toLongLong();
        if (fl.exec(QStringLiteral("PRAGMA page_count")) && fl.next()) pages = fl.value(0).toLongLong();
        if (fl.exec(QStringLiteral("PRAGMA page_size")) && fl.next()) pageSize = fl.value(0).toLongLong();
        if (freePages * pageSize > 100LL * 1024 * 1024 && freePages * 3 > pages) {
            QElapsedTimer vt; vt.start();
            fl.exec(QStringLiteral("VACUUM"));
            qInfo().noquote() << QStringLiteral("[library] database compacted: %1 MB freed in %2 ms")
                                     .arg(freePages * pageSize / (1024 * 1024)).arg(vt.elapsed());
        }
    }
    loadTombstones();
    // Moving times for rows stored before sync/06; the backend may still be starting.
    QTimer::singleShot(15000, this, &ActivityService::backfillMovingTimes);
    // Light library: older Tracks the server holds leave this device a minute after start.
    QTimer::singleShot(60000, this, &ActivityService::trimOldTracks);
}

void ActivityService::backfillMovingTimes()
{
    if (m_movingBackfillRunning || !m_db.isOpen())
        return;
    QJsonArray fits;
    QVector<QPair<int, QString>> keys;
    {
        QSqlQuery q(QStringLiteral(
            "SELECT idx, COALESCE(device, ''), fit_base64 FROM activities "
            "WHERE moving_s IS NULL AND fit_base64 IS NOT NULL AND fit_base64 <> '' LIMIT 20"), m_db);
        while (q.next()) {
            keys.append({q.value(0).toInt(), q.value(1).toString()});
            fits.append(q.value(2).toString());
        }
    }
    if (keys.isEmpty())
        return;
    m_movingBackfillRunning = true;
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/fit/times")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(60000);
    QNetworkReply *reply = m_network.post(req, QJsonDocument(QJsonObject{{QStringLiteral("fits"), fits}})
                                                   .toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, keys]() {
        reply->deleteLater();
        m_movingBackfillRunning = false;
        const QJsonArray times = QJsonDocument::fromJson(reply->readAll()).object()
                                     .value(QStringLiteral("times")).toArray();
        if (times.size() != keys.size())
            return;                               // backend not up yet: try again next start
        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        m_db.transaction();
        for (int i = 0; i < keys.size(); ++i) {
            // toDouble: the FIT's timer time has milliseconds (QJsonValue::toInt() gives 0 then)
            const int moving = qRound(times.at(i).toObject().value(QStringLiteral("timer_s")).toDouble());
            QSqlQuery up(m_db);
            // A real value moves updated_at so Sommet Sync passes it on; 0 only marks "done".
            up.prepare(QStringLiteral("UPDATE activities SET moving_s = ?, "
                                      "updated_at = CASE WHEN ? > 0 THEN ? ELSE updated_at END "
                                      "WHERE idx = ? AND COALESCE(device, '') = ?"));
            up.addBindValue(std::max(moving, 0));
            up.addBindValue(moving);
            up.addBindValue(now);
            up.addBindValue(keys.at(i).first);
            up.addBindValue(keys.at(i).second);
            up.exec();
        }
        m_db.commit();
        qInfo("[moving-time] filled %lld stored moves from their FIT", static_cast<long long>(keys.size()));
        dbLoadAll();
        emit activitiesChanged();
        QTimer::singleShot(0, this, &ActivityService::backfillMovingTimes);   // the next few
    });
}

// Stable identity for a deleted activity - the same start-time|name key dedupeActivities()
// uses to collapse the same move arriving from more than one source, so tombstoning it hides
// every copy (watch, intervals, Garmin) at once.
QString ActivityService::tombstoneKey(const QString &startTime, const QString &name)
{
    return startTime + QLatin1Char('|') + name;
}

void ActivityService::loadTombstones()
{
    m_tombstones.clear();
    m_sommetTombstones.clear();
    if (!m_db.isOpen())
        return;
    QSqlQuery q(QStringLiteral("SELECT key FROM deleted_activities"), m_db);
    while (q.next())
        m_tombstones.insert(q.value(0).toString());
    QSqlQuery qs(QStringLiteral("SELECT uid FROM sommet_deleted"), m_db);
    while (qs.next())
        m_sommetTombstones.insert(qs.value(0).toString());
}

int ActivityService::dbKnownCount(const QString &device)
{
    if (!m_db.isOpen())
        return 0;
    // Only watch rows drive "how many the app already has" - imported rows use negative idx
    // and must not inflate this (they'd make the watch skip reading real activities). Scoped
    // to the given device so each watch's known_count is its own (multi-watch keying).
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral(
        "SELECT MAX(idx) FROM activities WHERE (source IS NULL OR source = 'watch') "
        "AND device = ?"));
    q.addBindValue(device);
    q.exec();
    if (q.next())
        return q.value(0).toInt();  // NULL (empty table) -> QVariant().toInt() == 0
    return 0;
}

void ActivityService::dbClear(const QString &device)
{
    if (!m_db.isOpen())
        return;
    // Only THIS watch's own rows - imported intervals.icu activities and other watches' moves
    // must survive a log-wrap re-read (this runs when the selected watch's log reset since our
    // cache).
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral(
        "DELETE FROM activities WHERE (source IS NULL OR source = 'watch') AND device = ?"));
    q.addBindValue(device);
    q.exec();
}

void ActivityService::dbInsert(int index, const QString &device, const QVariantMap &parsed,
                                const QString &gpxText, const QString &fitBase64,
                                const QString &ruleOutputsJson)
{
    if (!m_db.isOpen())
        return;
    const QJsonDocument trackDoc(QJsonArray::fromVariantList(parsed.value(
        QStringLiteral("track")).toList()));

    QSqlQuery q(m_db);
    q.prepare(QStringLiteral(
        "INSERT OR REPLACE INTO activities "
        "(idx, device, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
        " start_time, track_json, gpx_text, fit_base64, rule_outputs_json, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"));
    q.addBindValue(index);
    q.addBindValue(device);
    q.addBindValue(parsed.value(QStringLiteral("name")));
    q.addBindValue(parsed.value(QStringLiteral("durationSeconds")));
    q.addBindValue(parsed.value(QStringLiteral("distanceMeters")));
    q.addBindValue(parsed.value(QStringLiteral("ascentMeters")));
    q.addBindValue(parsed.value(QStringLiteral("energyKcal")));
    q.addBindValue(parsed.value(QStringLiteral("sportTypeRaw")));
    q.addBindValue(parsed.value(QStringLiteral("startTime")));
    q.addBindValue(QString::fromUtf8(trackDoc.toJson(QJsonDocument::Compact)));
    q.addBindValue(gpxText);
    q.addBindValue(fitBase64);
    q.addBindValue(ruleOutputsJson.isEmpty() ? QVariant() : ruleOutputsJson);
    q.addBindValue(QDateTime::currentMSecsSinceEpoch());
    q.exec();
}

bool ActivityService::dbLoadAll()
{
    static int s_dbLoadAllCalls = 0;
    QElapsedTimer _t; _t.start();
    ++s_dbLoadAllCalls;
    m_activities.clear();
    if (!m_db.isOpen())
        return false;
    qint64 _gpxMs = 0; int _gpxN = 0;   // PERF: time spent on watch GPX extras, files parsed
    static const QStringList kGpxExtraKeys = {
        QStringLiteral("avgHr"), QStringLiteral("maxHr"),
        QStringLiteral("avgCadence"), QStringLiteral("maxCadence"),
        QStringLiteral("avgSpeedMh"), QStringLiteral("maxSpeedMh"),
        QStringLiteral("descentMeters"), QStringLiteral("recoverySeconds"),
        QStringLiteral("peakTrainingEffect"), QStringLiteral("poolLengths"),
        QStringLiteral("maxAltitudeMeters"), QStringLiteral("paceSecPerKm"),
        QStringLiteral("hrvRmssd"), QStringLiteral("hrvResting"),
        QStringLiteral("hrvOrthoDrop"),
        QStringLiteral("shots"), QStringLiteral("shotPoints") };
    struct ExtrasRow { int idx; QString device; QString json; };
    QList<ExtrasRow> extrasToStore;

    // The GPS track (track_json, up to ~650 KB and 45k points) is BY FAR the most expensive column
    // to parse - measured 3.2 s across a 4700-activity cache and the reason opening the app / the
    // Activities page stalled. It is only ever needed to DRAW a map (the list's card thumbnails and
    // the detail view), never for totals/calendar/sort/HRV, which use the summary numbers below. So
    // we DON'T select or parse it here; instead we expose a cheap has_gps flag, eager-parse only the
    // first screens' worth (kEagerTracks) right after this loop, and parse the rest on demand via
    // trackFor() (André, 2026-09-20: "load 2-3 scrolls, not re-parse the 4722 rides"). fit_base64/
    // gpx_text stay (gpx is empty on all but a handful of rows; fit is needed for export).
    QSqlQuery q(QStringLiteral(
        "SELECT idx, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
        "start_time, (COALESCE(track_json,'') NOT IN ('','[]')) AS has_gps, "
        "CASE WHEN source = 'intervals' THEN NULL ELSE gpx_text END, "   // see fromIntervals below
        "fit_base64, rule_outputs_json, source, device, COALESCE(start_utc, 0), "
        "COALESCE(moving_s, 0), gpx_extras_json, COALESCE(track_remote, 0) "
        // By date (newest first) rather than log index, so imported intervals.icu moves blend
        // in chronologically with watch moves instead of clumping by idx. Real watch rows all
        // carry an ISO start_time (sortable as text); the idx tiebreak keeps a stable order.
        "FROM activities ORDER BY start_time DESC, idx DESC"),
        m_db);
    while (q.next()) {
        // Skip anything the user has deleted (tombstoned) - however it got back into the table
        // (a watch re-sync re-inserts every move; an import re-adds its rows), a deleted move
        // never re-appears in the list. Keyed by start-time|name, matching dedupeActivities().
        if (!m_tombstones.isEmpty()
                && m_tombstones.contains(tombstoneKey(q.value(7).toString(), q.value(1).toString())))
            continue;
        // Same for Sommet Sync uid-tombstones (device|start-minute): a move deleted on another
        // device stays gone here even if a watch re-read re-inserted its row.
        if (!m_sommetTombstones.isEmpty()
                && m_sommetTombstones.contains(sommetUid(q.value(13).toString(), q.value(7).toString())))
            continue;
        // Testing mode's sample moves only show while Testing mode is on.
        if (!m_showDemo && q.value(13).toString() == QStringLiteral("demo"))
            continue;
        // Junk/test entries never show, whatever put the row there - a watch read re-inserts
        // every move on the watch, so they are hidden here rather than deleted. Demo rows are
        // exempt (Testing mode's samples are what they are).
        if (q.value(13).toString() != QStringLiteral("demo")
                && isJunkActivity(q.value(2).toInt(), q.value(3).toDouble()))
            continue;
        QVariantMap parsed;
        parsed[QStringLiteral("index")] = q.value(0).toInt();
        parsed[QStringLiteral("name")] = q.value(1).toString();
        parsed[QStringLiteral("durationSeconds")] = q.value(2).toInt();
        parsed[QStringLiteral("distanceMeters")] = q.value(3).toDouble();
        parsed[QStringLiteral("ascentMeters")] = q.value(4).toDouble();
        parsed[QStringLiteral("energyKcal")] = q.value(5).toInt();
        parsed[QStringLiteral("sportTypeRaw")] = q.value(6).toInt();
        parsed[QStringLiteral("startTime")] = q.value(7).toString();
        // Track is DEFERRED (see the query comment): start empty, expose a cheap has_gps flag, and
        // remember this row's position so eager-loading below / trackFor() can fill it in later.
        parsed[QStringLiteral("track")] = QVariantList();
        // A Track kept on the server only (light library) still counts: the card fetches it.
        parsed[QStringLiteral("hasGps")] = q.value(8).toInt() != 0 || q.value(17).toInt() == 1;
        parsed[QStringLiteral("trackPointCount")] = 0;   // filled when the track is actually parsed
        // An intervals.icu import's GPX, when it has one, is the points-only file Sommet built for
        // the NAS (sync/10): nothing in it the list needs, and holding/parsing ~3,700 of them made
        // this load take 50 s and every page crawl (2026-11-19). Its track is track_json.
        const bool fromIntervals = q.value(12).toString() == QStringLiteral("intervals");
        parsed[QStringLiteral("gpxText")] = fromIntervals ? QString() : q.value(9).toString();
        parsed[QStringLiteral("fitBase64")] = q.value(10).toString();
        // "watch" (or NULL for pre-migration rows) vs "intervals" - QML shows a small marker on
        // imported ones so you can tell them apart while they blend into the same lists.
        parsed[QStringLiteral("source")] = q.value(12).toString().isEmpty()
            ? QStringLiteral("watch") : q.value(12).toString();
        parsed[QStringLiteral("device")] = q.value(13).toString();
        parsed[QStringLiteral("startUtc")] = q.value(14).toLongLong();   // 0 = start_time has its zone
        parsed[QStringLiteral("movingSeconds")] = q.value(15).toInt();   // 0 = not known (sync/06)
        // Logged Suunto App outputs (ruleoutput1..5) - {slot: {label, times, values}} - handed
        // to QML as `ruleOutputs` for the per-app graph. Absent on moves recorded without app
        // logging (older caches too, where the column is NULL): left unset.
        const QString ruleOutputsJson = q.value(11).toString();
        if (!ruleOutputsJson.isEmpty()) {
            const auto doc = QJsonDocument::fromJson(ruleOutputsJson.toUtf8());
            if (doc.isObject())
                parsed[QStringLiteral("ruleOutputs")] = doc.object().toVariantMap();
        }
        // The richer metrics (HR/cadence/speed/pace/descent/…) aren't stored as their own DB
        // columns - re-parse the cached GPX text for them so the configurable Activities
        // columns work offline too, without a schema migration. Cheap: a local in-memory
        // string parse, and the extras just merge onto the fast DB core fields above.
        const QString gpx = fromIntervals ? QString() : q.value(9).toString();
        if (!gpx.isEmpty()) {
            QElapsedTimer _g; _g.start();
            const QString gpxKey = QString::number(qHash(gpx), 16);
            const QJsonObject cached =
                QJsonDocument::fromJson(q.value(16).toString().toUtf8()).object();
            QVariantMap extra;
            if (cached.value(QStringLiteral("_k")).toString() == gpxKey) {
                extra = cached.toVariantMap();
            } else {
                extra = parseGpx(gpx);
                QJsonObject keep;
                for (const QString &key : kGpxExtraKeys)   // only real values: an absent one
                    if (extra.value(key).isValid())         // must stay absent, not null
                        keep.insert(key, QJsonValue::fromVariant(extra.value(key)));
                keep.insert(QStringLiteral("_k"), gpxKey);
                extrasToStore.append({q.value(0).toInt(), q.value(13).toString(),
                                      QString::fromUtf8(QJsonDocument(keep).toJson(QJsonDocument::Compact))});
                ++_gpxN;
            }
            _gpxMs += _g.elapsed();
            for (const QString &key : kGpxExtraKeys)
                parsed[key] = extra.value(key);
        } else if (q.value(17).toInt() == 1 && !q.value(16).toString().isEmpty()) {
            // Its GPX now lives on the server only (light library): the figures kept from it.
            const QVariantMap extra = QJsonDocument::fromJson(q.value(16).toString().toUtf8())
                                          .object().toVariantMap();
            for (const QString &key : kGpxExtraKeys)
                parsed[key] = extra.value(key);
        }
        m_activities.append(parsed);
    }
    if (!extrasToStore.isEmpty()) {
        const bool tx = m_db.transaction();
        QSqlQuery up(m_db);
        up.prepare(QStringLiteral("UPDATE activities SET gpx_extras_json = ? "
                                  "WHERE idx = ? AND COALESCE(device, '') = ?"));
        for (const ExtrasRow &r : std::as_const(extrasToStore)) {
            up.bindValue(0, r.json);
            up.bindValue(1, r.idx);
            up.bindValue(2, r.device);
            up.exec();
        }
        if (tx) m_db.commit();
    }
    const qint64 _beforeDedupe = _t.elapsed();
    dedupeActivities();
    const qint64 _summaryMs = _t.elapsed();
    const qint64 _dedupeMs = _summaryMs - _beforeDedupe;
    // Eager-parse GPS tracks for the first screens' worth so the initial list shows map thumbnails
    // immediately; every other row's track is parsed on demand by trackFor() when it's opened or
    // scrolled into view. This is what keeps opening the app / the Activities page fast with a big
    // history (was 3.2 s to parse all tracks up front).
    constexpr int kEagerTracks = 24;   // was 60: ~1 s on a Core 2 Quad, more than one screen of cards
    int eager = 0;
    for (int i = 0; i < m_activities.size() && eager < kEagerTracks; ++i) {
        QVariantMap a = m_activities.at(i).toMap();
        if (!a.value(QStringLiteral("hasGps")).toBool())
            continue;
        const QVariantMap t = fetchTrack(a.value(QStringLiteral("index")).toInt(),
                                         a.value(QStringLiteral("device")).toString());
        a[QStringLiteral("track")] = t.value(QStringLiteral("track"));
        a[QStringLiteral("trackPointCount")] = t.value(QStringLiteral("count"));
        m_activities[i] = a;
        ++eager;
    }
    const qint64 _afterLoad = _t.elapsed();
    updateWatchHrvStore();
    m_showingCachedData = !m_activities.isEmpty();
    qWarning().noquote() << QStringLiteral("[PERF] dbLoadAll #%1: %2 rows, summary %3 ms, "
        "+%4 eager tracks %5 ms, +hrv %6 ms (gpx extras: %7 files %8 ms, dedupe %9 ms)")
        .arg(s_dbLoadAllCalls).arg(m_activities.size()).arg(_summaryMs)
        .arg(eager).arg(_afterLoad - _summaryMs).arg(_t.elapsed() - _afterLoad)
        .arg(_gpxN).arg(_gpxMs).arg(_dedupeMs);
    return !m_activities.isEmpty();
}

QVariantMap ActivityService::fetchTrack(int idx, const QString &device)
{
    // Parse and decimate ONE activity's GPS track straight from the DB (track_json isn't kept in
    // the in-memory rows any more - see dbLoadAll's query comment). Decimation matches MapView: a
    // ~40k-point ultra ride is visually identical at 2000 points and draws instantly.
    if (!m_db.isOpen())
        return {};
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral(
        "SELECT track_json FROM activities WHERE idx = ? AND COALESCE(device, '') = ?"));
    q.addBindValue(idx);
    q.addBindValue(device);
    if (!q.exec() || !q.next())
        return {};
    const QJsonArray arr = QJsonDocument::fromJson(q.value(0).toString().toUtf8()).array();
    const int count = arr.size();
    constexpr int kTrackDrawCap = 2000;
    QVariantList track;
    if (count <= kTrackDrawCap) {
        track = arr.toVariantList();
    } else {
        const int stride = (count + kTrackDrawCap - 1) / kTrackDrawCap;
        for (int k = 0; k < count; k += stride)
            track.append(arr.at(k).toVariant());
        track.append(arr.at(count - 1).toVariant());
    }
    return QVariantMap{{QStringLiteral("track"), track}, {QStringLiteral("count"), count}};
}

QString ActivityService::trackGpx(int idx, const QString &device, const QString &name) const
{
    if (!m_db.isOpen())
        return {};
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral(
        "SELECT track_json FROM activities WHERE idx = ? AND COALESCE(device, '') = ?"));
    q.addBindValue(idx);
    q.addBindValue(device);
    if (!q.exec() || !q.next())
        return {};
    const QJsonArray arr = QJsonDocument::fromJson(q.value(0).toString().toUtf8()).array();
    if (arr.isEmpty())
        return {};
    QString out;
    QXmlStreamWriter w(&out);
    w.setAutoFormatting(true);
    w.writeStartDocument();
    w.writeStartElement(QStringLiteral("gpx"));
    w.writeAttribute(QStringLiteral("version"), QStringLiteral("1.1"));
    w.writeAttribute(QStringLiteral("creator"), QStringLiteral("Sommet"));
    w.writeDefaultNamespace(QStringLiteral("http://www.topografix.com/GPX/1/1"));
    w.writeStartElement(QStringLiteral("trk"));
    w.writeTextElement(QStringLiteral("name"), name);
    w.writeStartElement(QStringLiteral("trkseg"));
    for (const auto &v : arr) {
        const QJsonObject p = v.toObject();
        if (!p.contains(QStringLiteral("lat")) || !p.contains(QStringLiteral("lon")))
            continue;
        w.writeStartElement(QStringLiteral("trkpt"));
        w.writeAttribute(QStringLiteral("lat"), QString::number(p.value(QStringLiteral("lat")).toDouble(), 'f', 7));
        w.writeAttribute(QStringLiteral("lon"), QString::number(p.value(QStringLiteral("lon")).toDouble(), 'f', 7));
        if (p.contains(QStringLiteral("ele")))
            w.writeTextElement(QStringLiteral("ele"), QString::number(p.value(QStringLiteral("ele")).toDouble(), 'f', 1));
        w.writeEndElement();
    }
    w.writeEndElement(); w.writeEndElement(); w.writeEndElement();
    w.writeEndDocument();
    return out;
}

void ActivityService::exportAllToFolder(const QUrl &folder, const QVariantList &activities,
                                        bool gpx, bool fit)
{
    if (m_exportAll.running)
        return;
    const QString dir = folder.toLocalFile();
    if (dir.isEmpty() || !QFileInfo(dir).isDir()) {
        emit exportAllFinished(0, 0, 0, tr("That folder doesn't exist."));
        return;
    }
    m_exportAll = ExportAllJob{};
    m_exportAll.dir = dir;
    m_exportAll.gpx = gpx;
    m_exportAll.fit = fit;
    for (const QVariant &v : activities) {
        const QVariantMap a = v.toMap();
        if (!a.contains(QStringLiteral("index")))
            continue;
        m_exportAll.queue.append({a.value(QStringLiteral("index")).toInt(),
                                  a.value(QStringLiteral("device")).toString()});
    }
    m_exportAll.total = m_exportAll.queue.size();
    m_exportAll.running = true;
    emit exportAllProgress(0, m_exportAll.total);
    QTimer::singleShot(0, this, &ActivityService::exportAllStep);
}

void ActivityService::cancelExportAll()
{
    if (m_exportAll.running)
        m_exportAll.cancelled = true;
}

void ActivityService::exportAllStep()
{
    ExportAllJob &job = m_exportAll;
    auto finish = [this, &job](const QString &error) {
        job.running = false;
        emit exportAllFinished(job.gpxFiles, job.fitFiles, job.skipped, error);
    };
    if (job.cancelled) {
        finish(tr("Stopped."));
        return;
    }
    auto write = [](const QString &path, const QByteArray &data) {
        QFile f(path);
        return f.open(QIODevice::WriteOnly) && f.write(data) == data.size();
    };
    // ~25 activities per pass keeps each pass well under a frame budget on an old PC.
    for (int n = 0; n < 25 && !job.queue.isEmpty(); ++n) {
        const auto [idx, device] = job.queue.takeFirst();
        ++job.done;
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral(
            "SELECT name, start_time, gpx_text, fit_base64 FROM activities "
            "WHERE idx = ? AND COALESCE(device, '') = ?"));
        q.addBindValue(idx);
        q.addBindValue(device);
        if (!m_db.isOpen() || !q.exec() || !q.next()) {
            ++job.skipped;
            continue;
        }
        const QString name = q.value(0).toString();
        const QDateTime start = QDateTime::fromString(q.value(1).toString(), Qt::ISODateWithMs);
        const QString stamp = start.isValid() ? start.toLocalTime().toString(QStringLiteral("yyyy-MM-dd HHmm"))
                                              : QString::number(idx);
        const QString base = name.isEmpty() ? stamp : stamp + QLatin1Char(' ') + name;
        bool wrote = false;
        if (job.gpx) {
            QString text = q.value(2).toString();
            if (text.isEmpty())
                text = trackGpx(idx, device, name);
            if (!text.isEmpty()) {
                if (!write(freeFileName(job.dir, base + QStringLiteral(".gpx")), text.toUtf8())) {
                    finish(tr("Couldn't write to %1.").arg(job.dir));
                    return;
                }
                ++job.gpxFiles;
                wrote = true;
            }
        }
        if (job.fit) {
            const QByteArray fitBytes = QByteArray::fromBase64(q.value(3).toString().toLatin1());
            if (!fitBytes.isEmpty()) {
                if (!write(freeFileName(job.dir, base + QStringLiteral(".fit")), fitBytes)) {
                    finish(tr("Couldn't write to %1.").arg(job.dir));
                    return;
                }
                ++job.fitFiles;
                wrote = true;
            }
        }
        if (!wrote)
            ++job.skipped;
    }
    emit exportAllProgress(job.done, job.total);
    if (job.queue.isEmpty())
        finish(QString());
    else
        QTimer::singleShot(0, this, &ActivityService::exportAllStep);
}

void ActivityService::fetchIntervalsFit(int idx, const QString &device)
{
    fetchFitThen(idx, device, [this, idx, device](const QString &fit, const QString &err) {
        emit intervalsFitReady(idx, device, fit, err);
    });
}

void ActivityService::fetchIntervalsFitThen(int idx, const QString &device,
                                            std::function<void(const QString &, const QString &)> done)
{
    const QString key = QSettings().value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    QString extId;
    if (m_db.isOpen()) {
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral(
            "SELECT external_id FROM activities WHERE idx = ? AND COALESCE(device, '') = ?"));
        q.addBindValue(idx);
        q.addBindValue(device);
        if (q.exec() && q.next())
            extId = q.value(0).toString();
    }
    if (key.isEmpty() || extId.isEmpty()) {
        done(QString(), key.isEmpty()
            ? tr("Connect intervals.icu in Settings to get this activity's FIT.")
            : tr("This activity has no intervals.icu id to fetch its FIT with."));
        return;
    }
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/intervals/activity-fit")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(90000);
    const QByteArray body = QJsonDocument(QJsonObject{
        {QStringLiteral("api_key"), key}, {QStringLiteral("id"), extId}}).toJson(QJsonDocument::Compact);
    QNetworkReply *reply = m_network.post(req, body);
    connect(reply, &QNetworkReply::finished, this, [this, reply, idx, device, done]() {
        reply->deleteLater();
        const QJsonObject o = QJsonDocument::fromJson(reply->readAll()).object();
        const QString fit = o.value(QStringLiteral("fit_base64")).toString();
        if (!o.value(QStringLiteral("ok")).toBool() || fit.isEmpty()) {
            const QString err = o.value(QStringLiteral("error")).toString();
            done(QString(), err.isEmpty() ? backendErrorText(reply) : err);
            return;
        }
        // Keep it, so the next export (and an intervals-off day) doesn't need the network. The
        // next Sommet Sync copies it to the NAS too, so the user owns it once it was opened.
        storeFitLocally(idx, device, fit);
        done(fit, QString());
    });
}

void ActivityService::storeFitLocally(int idx, const QString &device, const QString &fit)
{
    if (m_db.isOpen()) {
        QSqlQuery u(m_db);
        u.prepare(QStringLiteral(
            "UPDATE activities SET fit_base64 = ? WHERE idx = ? AND COALESCE(device, '') = ?"));
        u.addBindValue(fit);
        u.addBindValue(idx);
        u.addBindValue(device);
        u.exec();
    }
    for (int i = 0; i < m_activities.size(); ++i) {
        QVariantMap a = m_activities.at(i).toMap();
        if (a.value(QStringLiteral("index")).toInt() == idx
                && a.value(QStringLiteral("device")).toString() == device) {
            a[QStringLiteral("fitBase64")] = fit;
            m_activities[i] = a;
            break;
        }
    }
}

void ActivityService::fetchFitThen(int idx, const QString &device,
                                   std::function<void(const QString &, const QString &)> done)
{
    QString fit, start, source;
    if (m_db.isOpen()) {
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral("SELECT fit_base64, start_time, COALESCE(source, '') FROM activities "
                                 "WHERE idx = ? AND COALESCE(device, '') = ?"));
        q.addBindValue(idx);
        q.addBindValue(device);
        if (q.exec() && q.next()) {
            fit = q.value(0).toString();
            start = q.value(1).toString();
            source = q.value(2).toString();
        }
    }
    if (!fit.isEmpty()) {
        QTimer::singleShot(0, this, [done, fit]() { done(fit, QString()); });
        return;
    }
    auto fallback = [this, idx, device, source, done]() {
        if (source == QStringLiteral("intervals"))
            fetchIntervalsFitThen(idx, device, done);
        else
            done(QString(), tr("This activity has no recorded data to chart."));
    };
    if (!sommetSyncConfigured() || start.isEmpty()) {
        QTimer::singleShot(0, this, fallback);
        return;
    }
    // The user's own copy on the NAS comes before any third party.
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
    QUrlQuery qq;
    qq.addQueryItem(QStringLiteral("blob"), QStringLiteral("1"));
    qq.addQueryItem(QStringLiteral("uid"), sommetUid(device, start));
    qq.addQueryItem(QStringLiteral("fmt"), QStringLiteral("fit"));
    u.setQuery(qq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token",
                     s.value(QStringLiteral("connections/sommet_sync/token")).toString().toUtf8());
    req.setTransferTimeout(60000);
    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, idx, device, done, fallback]() {
        reply->deleteLater();
        const QByteArray raw = reply->error() == QNetworkReply::NoError ? reply->readAll() : QByteArray();
        if (raw.isEmpty()) {
            fallback();
            return;
        }
        const QString fit = QString::fromLatin1(raw.toBase64());
        storeFitLocally(idx, device, fit);   // a cache in "nas" mode: trimmed again when old
        done(fit, QString());
    });
}

// "nas" = light library (sync/13, the default since 2026-11-20): Tracks and FITs of moves older
// than 90 days stay on the server and load when opened. "device" = keep everything here.
QString ActivityService::originalsLocation() const
{
    const QString v = QSettings().value(QStringLiteral("storage/originals")).toString();
    return v == QStringLiteral("device") ? v : QStringLiteral("nas");
}

int ActivityService::libraryCacheMb() const
{
    return QSettings().value(QStringLiteral("storage/cacheMb"), kDefaultCacheMb).toInt();
}

void ActivityService::setLibraryCacheMb(int mb)
{
    QSettings().setValue(QStringLiteral("storage/cacheMb"), qBound(100, mb, 2000));
    evictTrackCache();
}


bool ActivityService::keepRecentOnly() const
{
    return originalsLocation() == QStringLiteral("nas");
}

void ActivityService::setOriginalsLocation(const QString &where)
{
    QSettings().setValue(QStringLiteral("storage/originals"),
                         where == QStringLiteral("nas") ? QStringLiteral("nas") : QStringLiteral("device"));
}

void ActivityService::requestStreams(int idx, const QString &device)
{
    const QString key = QString::number(idx) + QLatin1Char('|') + device;
    if (m_streamsCache.contains(key)) {
        const QVariantMap cached = m_streamsCache.value(key);
        QTimer::singleShot(0, this, [this, idx, device, cached]() {
            emit streamsReady(idx, device, cached, QString());
        });
        return;
    }
    QString fit, source;
    for (const QVariant &v : std::as_const(m_activities)) {
        const QVariantMap a = v.toMap();
        if (a.value(QStringLiteral("index")).toInt() == idx
                && a.value(QStringLiteral("device")).toString() == device) {
            fit = a.value(QStringLiteral("fitBase64")).toString();
            source = a.value(QStringLiteral("source")).toString();
            break;
        }
    }
    if (fit.isEmpty() && m_db.isOpen()) {        // rows past the eager-loaded screens
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral("SELECT fit_base64, COALESCE(source, '') FROM activities "
                                 "WHERE idx = ? AND COALESCE(device, '') = ?"));
        q.addBindValue(idx);
        q.addBindValue(device);
        if (q.exec() && q.next()) {
            fit = q.value(0).toString();
            source = q.value(1).toString();
        }
    }
    if (!fit.isEmpty()) {
        decodeStreams(idx, device, fit);
        return;
    }
    if (source == QStringLiteral("intervals") || sommetSyncConfigured()) {
        fetchFitThen(idx, device, [this, idx, device](const QString &f, const QString &err) {
            if (f.isEmpty())
                emit streamsReady(idx, device, QVariantMap(), err);
            else
                decodeStreams(idx, device, f);
        });
        return;
    }
    QTimer::singleShot(0, this, [this, idx, device]() {
        emit streamsReady(idx, device, QVariantMap(),
                          tr("This activity has no recorded data to chart."));
    });
}

void ActivityService::decodeStreams(int idx, const QString &device, const QString &fitBase64)
{
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/activity/streams")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(60000);
    const QByteArray body = QJsonDocument(QJsonObject{
        {QStringLiteral("fit_base64"), fitBase64}, {QStringLiteral("points"), 2000}})
        .toJson(QJsonDocument::Compact);
    QNetworkReply *reply = m_network.post(req, body);
    connect(reply, &QNetworkReply::finished, this, [this, reply, idx, device]() {
        reply->deleteLater();
        const QJsonObject o = QJsonDocument::fromJson(reply->readAll()).object();
        if (!o.value(QStringLiteral("ok")).toBool()) {
            const QString err = o.value(QStringLiteral("error")).toString();
            emit streamsReady(idx, device, QVariantMap(),
                              err.isEmpty() ? backendErrorText(reply) : err);
            return;
        }
        const QVariantMap streams = o.toVariantMap();
        const QString key = QString::number(idx) + QLatin1Char('|') + device;
        m_streamsCache.insert(key, streams);
        m_streamsOrder.removeAll(key);
        m_streamsOrder.append(key);
        while (m_streamsOrder.size() > 12)
            m_streamsCache.remove(m_streamsOrder.takeFirst());
        emit streamsReady(idx, device, streams, QString());
    });
}

void ActivityService::splitMove(int idx, const QString &device, int atS)
{
    QString fit, startTime, name, source, extId;
    int exported = 0;
    {
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral("SELECT fit_base64, start_time, name, COALESCE(source, ''), "
                                 "COALESCE(external_id, ''), COALESCE(exported, 0) FROM activities "
                                 "WHERE idx = ? AND COALESCE(device, '') = ?"));
        q.addBindValue(idx);
        q.addBindValue(device);
        if (q.exec() && q.next()) {
            fit = q.value(0).toString(); startTime = q.value(1).toString(); name = q.value(2).toString();
            source = q.value(3).toString(); extId = q.value(4).toString(); exported = q.value(5).toInt();
        }
    }
    if (fit.isEmpty()) {
        QTimer::singleShot(0, this, [this, idx, device]() {
            emit splitDone(idx, device, false, tr("This move has no file on this computer to split."));
        });
        return;
    }
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/fit/split")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(60000);
    QNetworkReply *reply = m_network.post(req, QJsonDocument(QJsonObject{
        {QStringLiteral("fit_base64"), fit}, {QStringLiteral("at_s"), atS}}).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this,
            [this, reply, idx, device, fit, startTime, name, source, extId, exported, atS]() {
        reply->deleteLater();
        const QJsonObject o = QJsonDocument::fromJson(reply->readAll()).object();
        const QJsonArray parts = o.value(QStringLiteral("parts")).toArray();
        if (!o.value(QStringLiteral("ok")).toBool() || parts.size() != 2) {
            const QString err = o.value(QStringLiteral("error")).toString();
            emit splitDone(idx, device, false, err.isEmpty() ? backendErrorText(reply) : err);
            return;
        }
        auto trackOf = [](const QString &gpx) {
            if (gpx.isEmpty()) return QString();
            return QString::fromUtf8(QJsonDocument(QJsonArray::fromVariantList(
                parseGpx(gpx).value(QStringLiteral("track")).toList())).toJson(QJsonDocument::Compact));
        };
        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        const QJsonObject a = parts.at(0).toObject(), b = parts.at(1).toObject();
        auto movingOf = [](const QJsonObject &p) {
            const int m = p.value(QStringLiteral("movingSeconds")).toInt();
            return m > 0 ? QVariant(m) : QVariant(QMetaType(QMetaType::Int));
        };
        m_db.transaction();
        bool ok = true;
        {
            QSqlQuery keep(m_db);
            keep.prepare(QStringLiteral("INSERT INTO split_originals VALUES (?, ?, ?, ?, ?, ?)"));
            keep.addBindValue(idx); keep.addBindValue(device); keep.addBindValue(startTime);
            keep.addBindValue(fit); keep.addBindValue(atS); keep.addBindValue(now);
            ok = keep.exec() && ok;
        }
        {   // the first ride keeps the row: same start, so the same Sommet Sync uid
            QSqlQuery up(m_db);
            up.prepare(QStringLiteral(
                "UPDATE activities SET duration_s = ?, moving_s = ?, distance_m = ?, ascent_m = ?, "
                "energy_kcal = ?, track_json = ?, gpx_text = ?, fit_base64 = ?, updated_at = ? "
                "WHERE idx = ? AND COALESCE(device, '') = ?"));
            up.addBindValue(a.value(QStringLiteral("durationSeconds")).toInt());
            up.addBindValue(movingOf(a));
            up.addBindValue(a.value(QStringLiteral("distanceMeters")).toDouble());
            up.addBindValue(a.value(QStringLiteral("ascentMeters")).toDouble());
            up.addBindValue(a.value(QStringLiteral("energyKcal")).toInt());
            up.addBindValue(trackOf(a.value(QStringLiteral("gpx")).toString()));
            up.addBindValue(a.value(QStringLiteral("gpx")).toString());
            up.addBindValue(a.value(QStringLiteral("fit")).toString());
            up.addBindValue(now);
            up.addBindValue(idx); up.addBindValue(device);
            ok = up.exec() && ok;
        }
        int newIdx = -1;
        {
            QSqlQuery mn(QStringLiteral("SELECT MIN(idx) FROM activities"), m_db);
            if (mn.next()) newIdx = std::min(-1, mn.value(0).toInt() - 1);
        }
        {   // the second ride: a new move from the same device
            QSqlQuery ins(m_db);
            ins.prepare(QStringLiteral(
                "INSERT INTO activities (idx, name, duration_s, distance_m, ascent_m, energy_kcal, "
                "sport_type_raw, start_time, track_json, gpx_text, fit_base64, source, external_id, "
                "device, exported, updated_at, moving_s) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"));
            ins.addBindValue(newIdx);
            ins.addBindValue(name);
            ins.addBindValue(b.value(QStringLiteral("durationSeconds")).toInt());
            ins.addBindValue(b.value(QStringLiteral("distanceMeters")).toDouble());
            ins.addBindValue(b.value(QStringLiteral("ascentMeters")).toDouble());
            ins.addBindValue(b.value(QStringLiteral("energyKcal")).toInt());
            ins.addBindValue(b.value(QStringLiteral("startTime")).toString());
            ins.addBindValue(trackOf(b.value(QStringLiteral("gpx")).toString()));
            ins.addBindValue(b.value(QStringLiteral("gpx")).toString());
            ins.addBindValue(b.value(QStringLiteral("fit")).toString());
            ins.addBindValue(source.isEmpty() ? QVariant() : QVariant(source));
            ins.addBindValue(extId.isEmpty() ? QVariant() : QVariant(extId + QStringLiteral("#2")));
            ins.addBindValue(device);
            // The whole file may already be on intervals.icu; don't upload the halves again.
            ins.addBindValue(exported);
            ins.addBindValue(now);
            ins.addBindValue(movingOf(b));
            ok = ins.exec() && ok;
        }
        if (!ok) {
            m_db.rollback();
            emit splitDone(idx, device, false, tr("The two moves couldn't be saved. Nothing was changed."));
            return;
        }
        {   // the first ride's FIT changed: send it to the shared database again
            QSqlQuery fp(m_db);
            fp.prepare(QStringLiteral("DELETE FROM sommet_fit_pushed WHERE uid = ?"));
            fp.addBindValue(sommetUid(device, startTime));
            fp.exec();
        }
        {   // sync/08: a new track version for both rides, so other devices fetch them again
            const QString secondStart = b.value(QStringLiteral("startTime")).toString();
            for (const QString &u : {sommetUid(device, startTime), sommetUid(device, secondStart)}) {
                QSqlQuery tr(m_db);
                tr.prepare(QStringLiteral("INSERT OR REPLACE INTO sommet_track_rev (uid, rev) VALUES (?, ?)"));
                tr.addBindValue(u);
                tr.addBindValue(now);
                tr.exec();
            }
            QSettings st;
            QStringList pushedGpx = st.value(QStringLiteral("connections/sommet_sync/blobsPushed")).toStringList();
            pushedGpx.removeAll(sommetUid(device, startTime));
            st.setValue(QStringLiteral("connections/sommet_sync/blobsPushed"), pushedGpx);
        }
        m_db.commit();
        const QString key = QString::number(idx) + QLatin1Char('|') + device;
        m_streamsCache.remove(key);
        m_streamsOrder.removeAll(key);
        qInfo("[split] move %d|%s split into two at %d s", idx, qPrintable(device), atS);
        dbLoadAll();
        emit activitiesChanged();
        emit splitDone(idx, device, true, QString());
    });
}

void ActivityService::requestZones()
{
    QSettings settings;
    const QString key = settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    const QString athlete =
        settings.value(QStringLiteral("connections/intervals_icu/athleteId")).toString();
    if (key.isEmpty() || athlete.isEmpty())
        return;                                   // keep whatever is cached
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/intervals/zones")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(40000);
    const QByteArray body = QJsonDocument(QJsonObject{
        {QStringLiteral("athlete_id"), athlete}, {QStringLiteral("api_key"), key}})
        .toJson(QJsonDocument::Compact);
    QNetworkReply *reply = m_network.post(req, body);
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        reply->deleteLater();
        const QJsonObject o = QJsonDocument::fromJson(reply->readAll()).object();
        const QJsonArray groups = o.value(QStringLiteral("groups")).toArray();
        if (!o.value(QStringLiteral("ok")).toBool() || groups.isEmpty())
            return;                               // offline or not connected: keep the cache
        m_zoneGroups = groups.toVariantList();
        QSettings().setValue(QStringLiteral("activity/zoneGroups"),
                             QJsonDocument(groups).toJson(QJsonDocument::Compact));
        emit zoneGroupsChanged();
    });
}

void ActivityService::requestPlanned(const QString &date)
{
    QSettings settings;
    const QString key = settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    const QString athlete =
        settings.value(QStringLiteral("connections/intervals_icu/athleteId")).toString();
    if (key.isEmpty() || athlete.isEmpty() || date.size() != 10)
        return;
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/intervals/planned")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(40000);
    const QByteArray body = QJsonDocument(QJsonObject{
        {QStringLiteral("athlete_id"), athlete}, {QStringLiteral("api_key"), key},
        {QStringLiteral("date"), date}}).toJson(QJsonDocument::Compact);
    QNetworkReply *reply = m_network.post(req, body);
    connect(reply, &QNetworkReply::finished, this, [this, reply, date]() {
        reply->deleteLater();
        const QJsonObject o = QJsonDocument::fromJson(reply->readAll()).object();
        if (!o.value(QStringLiteral("ok")).toBool())
            return;
        emit plannedReady(date, o.value(QStringLiteral("workouts")).toArray().toVariantList());
    });
}

QVariantMap ActivityService::trackFor(int idx, const QString &device)
{
    const QVariantMap t = fetchTrack(idx, device);
    if (t.value(QStringLiteral("track")).toList().isEmpty() && m_db.isOpen()) {
        // Light library: kept on the server only - fetch it; trackFetched() follows (sync/13).
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral("SELECT track_remote FROM activities WHERE idx = ? AND COALESCE(device,'') = ?"));
        q.addBindValue(idx);
        q.addBindValue(device);
        if (q.exec() && q.next() && q.value(0).toInt() == 1)
            fetchRemoteTrack(idx, device);
    }
    return t;
}

void ActivityService::updateWatchHrvStore()
{
    // m_activities is ordered newest-first, so the first row we see for a given calendar date
    // is that day's latest measurement - which we keep if a day happens to hold more than one
    // resting test. Only resting tests (hrvResting == 1) with a real rMSSD qualify; workout
    // R-R never reaches the Health series.
    QJsonArray out;
    QSet<QString> seenDates;
    for (const QVariant &v : std::as_const(m_activities)) {
        const QVariantMap a = v.toMap();
        if (a.value(QStringLiteral("hrvResting")).toInt() != 1)
            continue;
        const double rmssd = a.value(QStringLiteral("hrvRmssd")).toDouble();
        if (rmssd <= 0)
            continue;
        // start_time is ISO (e.g. 2026-08-24T07:00:00Z); the date is its first 10 chars.
        const QString date = a.value(QStringLiteral("startTime")).toString().left(10);
        if (date.size() != 10 || seenDates.contains(date))
            continue;
        seenDates.insert(date);
        out.append(QJsonObject{{QStringLiteral("date"), date},
                               {QStringLiteral("value"), rmssd}});
    }
    QSettings().setValue(QStringLiteral("health/watchHrv"),
                         QString::fromUtf8(QJsonDocument(out).toJson(QJsonDocument::Compact)));
}

void ActivityService::dedupeActivities()
{
    // Cross-source de-duplication (André, 2026-08-24): the same real move can arrive from
    // several sources - a Garmin Edge ride shows up both in a direct Garmin import AND via the
    // intervals.icu aggregator; a Karoo ride reaches Suunto and onward. Collapse rows that share
    // a start minute, keeping the highest-priority source. Priority favours DIRECT sources over
    // the intervals aggregator, so turning intervals off (the stated goal) loses nothing that a
    // direct source already provides. Watch-native moves (empty source) always win.
    //   watch(empty) > garmin > suunto > eltrex/garmin-usb > intervals > other
    // Device-aware (André, 2026-09-04: "two Ambit3 plugged, same sport, only one loads... some
    // filter for identical/duplicates?"). Two DIFFERENT watches recording the same minute (a
    // Peak and a Sport on the same ride) are two real, separate recordings - keep BOTH. What we
    // still collapse is the SAME move arriving from more than one source: a watch move plus its
    // Garmin/intervals copy, or two aggregator copies. So: a start-minute that has any watch move
    // keeps every distinct watch device and drops the non-watch copies; a start-minute with no
    // watch move keeps the single highest-priority source.
    //   watch(empty) > garmin > suunto > etrex/garmin-usb > intervals > other
    // The same ride reaches the library from several sources (a Suunto/Edge/Karoo move AND its
    // intervals.icu / Garmin Connect copy), and their recorded start times rarely match to the
    // second - so an exact start-minute key missed real duplicates. This matches within a time
    // WINDOW instead (André, 2026-09-04: "huge chance some rides are already in our library").
    // Rules:
    //   * A duplicate is kept once, as its highest-priority source (direct device beats the
    //     intervals aggregator). watch > garmin > edge > karoo > bryton > wahoo > c406 > suunto > etrex > intervals.
    //   * Two DIFFERENT physical watches recording at the same time are NOT duplicates (a Peak
    //     and a Sport on one ride) - both kept, keyed by device.
    //   * Two rides that start close together but have very different durations are treated as
    //     different rides, not merged (e.g. a stop/restart), guarding against false merges.
    auto priority = [](const QString &src) -> int {
        if (src.isEmpty() || src == QStringLiteral("watch")) return 100;
        if (src == QStringLiteral("garmin")) return 80;
        if (src == QStringLiteral("edge")) return 76;      // direct-from-Edge (USB/MTP)
        if (src == QStringLiteral("karoo")) return 75;     // direct-from-Karoo (USB/MTP)
        if (src == QStringLiteral("bryton")) return 74;    // direct-from-Bryton (USB mass storage)
        if (src == QStringLiteral("wahoo")) return 74;     // direct-from-Wahoo ELEMNT (USB/adb)
        if (src == QStringLiteral("c406")) return 73;      // direct-from-Magene C406 (BLE)
        if (src == QStringLiteral("suunto")) return 70;
        if (src == QStringLiteral("etrex")) return 60;
        if (src == QStringLiteral("intervals")) return 20;
        return 10;
    };
    auto isWatch = [](const QVariantMap &a) -> bool {
        const QString src = a.value(QStringLiteral("source")).toString();
        return src.isEmpty() || src == QStringLiteral("watch");
    };
    auto startEpoch = [](const QVariantMap &a) -> qint64 {
        const QString s = a.value(QStringLiteral("startTime")).toString();
        if (s.isEmpty())
            return -1;
        const QDateTime dt = QDateTime::fromString(s, Qt::ISODate);
        return dt.isValid() ? dt.toSecsSinceEpoch() : -1;
    };
    // The match itself is the shared rule in samemove.h (also used by the imports and the phone).
    auto rowOf = [&](const QVariantMap &a) -> SameMoveRow {
        SameMoveRow r;
        const qint64 utc = a.value(QStringLiteral("startUtc")).toLongLong();
        r.start = utc > 0 ? utc : startEpoch(a);
        r.durationS = a.value(QStringLiteral("durationSeconds")).toInt();
        r.distanceM = a.value(QStringLiteral("distanceMeters")).toDouble();
        r.watch = isWatch(a);
        r.device = a.value(QStringLiteral("device")).toString().toStdString();
        return r;
    };
    const qint64 kReachSecs = 14 * 3600 + 5;   // widest start gap sameMove() accepts

    // Sorted by start so each move is only compared with the few kept ones near it. Rows are
    // tracked by their position in m_activities, so the list keeps its order afterwards.
    QList<QPair<SameMoveRow, int>> rows;
    rows.reserve(m_activities.size());
    for (int i = 0; i < m_activities.size(); ++i)
        rows.append({rowOf(m_activities.at(i).toMap()), i});
    std::stable_sort(rows.begin(), rows.end(),
                     [](const auto &x, const auto &y) { return x.first.start < y.first.start; });

    QList<int> keptPos;
    QList<SameMoveRow> meta;
    auto sourceAt = [&](int pos) {
        return m_activities.at(pos).toMap().value(QStringLiteral("source")).toString();
    };
    for (const auto &[row, pos] : std::as_const(rows)) {
        int match = -1;
        if (row.start >= 0) {
            for (int j = meta.size() - 1; j >= 0; --j) {
                if (meta[j].start < 0) continue;
                if (row.start - meta[j].start > kReachSecs) break;
                if (sameMove(row, meta[j])) { match = j; break; }
            }
        }
        if (match < 0) {
            keptPos.append(pos);
            meta.append(row);
        } else if (priority(sourceAt(pos)) > priority(sourceAt(keptPos[match]))) {
            keptPos[match] = pos;          // a higher-priority source for the same move wins
            meta[match] = row;
        }
    }
    std::sort(keptPos.begin(), keptPos.end());
    QVariantList kept;
    kept.reserve(keptPos.size());
    for (int pos : std::as_const(keptPos))
        kept.append(m_activities.at(pos));
    m_activities = kept;
}

void ActivityService::deleteActivity(const QVariantMap &activity)
{
    if (!m_db.isOpen())
        openDatabase();

    const int idx = activity.value(QStringLiteral("index"), -1).toInt();
    const QString shownDevice = activity.value(QStringLiteral("device")).toString();

    // Resolve the row's real identity from the DB - the QML activity map carries `index` and
    // `device` but not external_id/source. A move is (idx, device): moves from different watches,
    // and old bike imports, share an idx, so reading by idx alone could pick another move (sync/07).
    QString source, extId, start, name, device;
    {
        QSqlQuery sel(m_db);
        sel.prepare(QStringLiteral(
            "SELECT source, external_id, start_time, name, device FROM activities "
            "WHERE idx = ? AND COALESCE(device, '') = ?"));
        sel.addBindValue(idx);
        sel.addBindValue(shownDevice);
        if (sel.exec() && sel.next()) {
            source = sel.value(0).toString();
            extId = sel.value(1).toString();
            start = sel.value(2).toString();
            name = sel.value(3).toString();
            device = sel.value(4).toString();
        }
    }
    if (device.isEmpty())
        device = shownDevice;
    // Fall back to the map's own fields if the row isn't in the DB (e.g. the shown copy was a
    // deduped winner from a source whose row is gone) - the tombstone still needs a real key.
    if (start.isEmpty())
        start = activity.value(QStringLiteral("startTime")).toString();
    if (name.isEmpty())
        name = activity.value(QStringLiteral("name")).toString();
    if (source.isEmpty())
        source = activity.value(QStringLiteral("source")).toString();

    // 1) Tombstone it, so it stays gone across every future watch re-sync / import.
    const QString key = tombstoneKey(start, name);
    m_tombstones.insert(key);
    QSqlQuery ins(m_db);
    ins.prepare(QStringLiteral("INSERT OR IGNORE INTO deleted_activities (key) VALUES (?)"));
    ins.addBindValue(key);
    ins.exec();
    // Sommet Sync (#SYNC-2): also tombstone by the cross-device uid and push it, so the delete
    // propagates to the shared store and to the user's other devices. (Rows deleted before this
    // feature existed have no device recorded, so their uid can't be formed - they stay deleted
    // locally but don't back-propagate; only a real device+start yields a meaningful uid.)
    if (!device.isEmpty() && !start.isEmpty()) {
        const QString uid = sommetUid(device, start);
        m_sommetTombstones.insert(uid);
        QSqlQuery su(m_db);
        su.prepare(QStringLiteral("INSERT OR IGNORE INTO sommet_deleted (uid) VALUES (?)"));
        su.addBindValue(uid);
        su.exec();
        if (sommetSyncConfigured()) {
            const QSettings s;
            QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
            QUrlQuery cq;
            cq.addQueryItem(QStringLiteral("c"), QStringLiteral("activities"));
            u.setQuery(cq);
            QNetworkRequest req(u);
            req.setRawHeader("X-Sommet-Token",
                s.value(QStringLiteral("connections/sommet_sync/token")).toString().toUtf8());
            req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
            QJsonObject body{{QStringLiteral("records"), QJsonArray()},
                             {QStringLiteral("deleted"), QJsonArray{uid}}};
            QNetworkReply *reply = m_network.post(req, QJsonDocument(body).toJson(QJsonDocument::Compact));
            connect(reply, &QNetworkReply::finished, reply, &QNetworkReply::deleteLater);
        }
    }

    // 2) Remove the local row(s) - by (idx, device) AND by the shared key, so a deduped duplicate
    //    from another source goes too (deleting the whole activity, not just the copy on screen).
    QSqlQuery del(m_db);
    del.prepare(QStringLiteral(
        "DELETE FROM activities WHERE (idx = ? AND COALESCE(device, '') = ?) "
        "OR (start_time = ? AND name = ?)"));
    del.addBindValue(idx);
    del.addBindValue(shownDevice);
    del.addBindValue(start);
    del.addBindValue(name);
    del.exec();

    // 3) When it came from intervals.icu, delete it there too - permanent, per André's choice.
    //    /api/v1/activity/{id} is intervals' single-activity endpoint (same Basic API_KEY auth
    //    as every other intervals call here); a 404 means it is already gone, which is fine.
    if (source == QStringLiteral("intervals") && !extId.isEmpty()) {
        QSettings settings;
        const QString apiKey =
            settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
        if (!apiKey.isEmpty()) {
            QNetworkRequest req(QUrl(
                QStringLiteral("https://intervals.icu/api/v1/activity/%1").arg(extId)));
            const QByteArray basic = QByteArrayLiteral("API_KEY:") + apiKey.toUtf8();
            req.setRawHeader("Authorization", "Basic " + basic.toBase64());
            QNetworkReply *reply = m_network.deleteResource(req);
            connect(reply, &QNetworkReply::finished, this, [this, reply]() {
                const int status =
                    reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
                if (reply->error() != QNetworkReply::NoError
                        && status != 200 && status != 204 && status != 404)
                    setLastError(tr("Removed here, but deleting it on intervals.icu failed: %1")
                                 .arg(backendErrorText(reply)));
                reply->deleteLater();
            });
        }
    }

    // 4) Drop it from the in-memory list now (no full reload needed) and tell the UI.
    for (int i = m_activities.size() - 1; i >= 0; --i) {
        const QVariantMap a = m_activities.at(i).toMap();
        if (tombstoneKey(a.value(QStringLiteral("startTime")).toString(),
                         a.value(QStringLiteral("name")).toString()) == key)
            m_activities.removeAt(i);
    }
    emit activityDeleted(name);
    emit activitiesChanged();
}

void ActivityService::backfillIntervalsTracks(int maxCount)
{
    if (m_trackBusy) return;               // a run is already walking the queue
    if (!m_db.isOpen()) openDatabase();
    if (!m_db.isOpen()) return;

    // Only rows that genuinely need it: an intervals import, a real distance (so it plausibly
    // has positions), no track stored yet, not done indoors (kNotIndoorName), and not already
    // found to have none. Newest first, because that is what the user is actually looking at.
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral(
        "SELECT external_id FROM activities "
        "WHERE source = 'intervals' AND COALESCE(external_id,'') <> '' "
        "  AND COALESCE(distance_m,0) > 0 "
        "  AND COALESCE(track_json,'') IN ('', '[]') "
        "  AND %1 "
        "  AND external_id NOT IN (SELECT external_id FROM intervals_no_track) "
        // Light library: only the last 90 days; older ones load when opened (sync/13).
        "  AND (? = '' OR substr(start_time,1,16) >= ?) "
        "ORDER BY start_time DESC LIMIT ?").arg(kNotIndoorName));
    {
        const QString cut = keepRecentOnly() ? lightCutoffMinute() : QString();
        q.addBindValue(cut);
        q.addBindValue(cut);
    }
    q.addBindValue(maxCount > 0 ? maxCount : 200);
    if (!q.exec()) return;

    m_trackQueue.clear();
    while (q.next())
        m_trackQueue.append(q.value(0).toString());
    if (m_trackQueue.isEmpty()) {
        emit trackBackfillFinished(0, 0);
        return;
    }
    m_trackTotal = m_trackQueue.size();
    m_trackDone = 0;
    m_trackFilled = 0;
    m_trackBusy = true;
    fetchNextTrack();
}

void ActivityService::fetchNextTrack()
{
    if (m_trackQueue.isEmpty()) {
        m_trackBusy = false;
        // How many still need a track after this run, so the caller can decide to continue.
        int remaining = 0;
        if (m_db.isOpen()) {
            QSqlQuery c(QStringLiteral(
                "SELECT COUNT(*) FROM activities WHERE source = 'intervals' "
                "AND COALESCE(external_id,'') <> '' AND COALESCE(distance_m,0) > 0 "
                "AND COALESCE(track_json,'') IN ('', '[]') AND %1 "
                "AND external_id NOT IN (SELECT external_id FROM intervals_no_track) "
                "AND ('%2' = '' OR substr(start_time,1,16) >= '%2')")
                .arg(kNotIndoorName, keepRecentOnly() ? lightCutoffMinute() : QString()), m_db);
            if (c.next()) remaining = c.value(0).toInt();
        }
        if (m_trackFilled > 0) {
            dbLoadAll();                    // republish activities[] with the new tracks
            emit activitiesChanged();
        }
        emit trackBackfillFinished(m_trackFilled, remaining);
        return;
    }

    const QString id = m_trackQueue.takeFirst();
    QSettings settings;
    const QString key =
        settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    if (key.isEmpty()) { m_trackQueue.clear(); fetchNextTrack(); return; }

    // types=latlng,altitude - the only two streams a map trace needs. Verified against the real
    // API (2026-08-25): the response is an ARRAY of stream objects, and for "latlng" the
    // positions are split across TWO parallel arrays - `data` holds the latitudes and `data2`
    // the longitudes (NOT [lat,lon] pairs, which is the obvious wrong assumption).
    QNetworkRequest req(QUrl(QStringLiteral(
        "https://intervals.icu/api/v1/activity/%1/streams?types=latlng,altitude").arg(id)));
    const QByteArray basic = QByteArrayLiteral("API_KEY:") + key.toUtf8();
    req.setRawHeader("Authorization", "Basic " + basic.toBase64());
    // Same Cloudflare workaround as the other intervals calls: an empty UA is 1010-banned.
    req.setRawHeader("User-Agent",
                     "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Sommet/1.0");

    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, id]() {
        reply->deleteLater();
        ++m_trackDone;

        if (reply->error() == QNetworkReply::NoError) {
            const QJsonDocument streamsDoc = QJsonDocument::fromJson(reply->readAll());
            const bool answered = streamsDoc.isArray();   // else not a streams reply: next run
            const QJsonArray streams = streamsDoc.array();
            QJsonArray lat, lon, alt;
            for (const QJsonValue &v : streams) {
                const QJsonObject s = v.toObject();
                const QString type = s.value(QStringLiteral("type")).toString();
                if (type == QLatin1String("latlng")) {
                    lat = s.value(QStringLiteral("data")).toArray();
                    lon = s.value(QStringLiteral("data2")).toArray();
                } else if (type == QLatin1String("altitude")) {
                    alt = s.value(QStringLiteral("data")).toArray();
                }
            }
            // Build the same {lat, lon, ele} shape parseGpx() produces, so every existing
            // consumer (MapView, ActivityCard's preview, the detail map) works unchanged.
            QJsonArray track;
            const int n = qMin(lat.size(), lon.size());
            for (int i = 0; i < n; ++i) {
                if (lat.at(i).isNull() || lon.at(i).isNull()) continue;   // real gaps in a trace
                QJsonObject p{{QStringLiteral("lat"), lat.at(i).toDouble()},
                              {QStringLiteral("lon"), lon.at(i).toDouble()}};
                if (i < alt.size() && !alt.at(i).isNull())
                    p.insert(QStringLiteral("ele"), alt.at(i).toDouble());
                track.append(p);
            }
            if (!track.isEmpty()) {
                QSqlQuery up(m_db);
                up.prepare(QStringLiteral(
                    "UPDATE activities SET track_json = ? WHERE external_id = ?"));
                up.addBindValue(QString::fromUtf8(
                    QJsonDocument(track).toJson(QJsonDocument::Compact)));
                up.addBindValue(id);
                if (up.exec()) ++m_trackFilled;
            } else if (answered) {
                markNoTrack(m_db, id);      // answered, no positions: don't ask again
            }
        } else {
            // No streams for it, gone, or refused for good: don't ask again. Login, rate-limit
            // and server errors can clear up, so those are asked again on the next run.
            const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            if (status == 400 || status == 404 || status == 410 || status == 422)
                markNoTrack(m_db, id);
        }
        // Deliberately continues past a failed activity rather than aborting the whole run -
        // one bad/streamless activity should not stop the rest of the backfill.
        emit trackBackfillProgress(m_trackDone, m_trackTotal);
        fetchNextTrack();
    });
}

void ActivityService::importFromIntervals(int oldestDays)
{
    const QSettings settings;
    const QString athlete =
        settings.value(QStringLiteral("connections/intervals_icu/athleteId")).toString();
    const QString key =
        settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    if (athlete.isEmpty() || key.isEmpty()) {
        emit importError(tr("Connect Intervals.icu in Settings first."));
        return;
    }

    QUrl url(QStringLiteral("https://intervals.icu/api/v1/athlete/%1/activities").arg(athlete));
    // intervals.icu requires BOTH oldest and newest (a date range) or it 422s. "Everything"
    // (oldestDays<=0) uses a far-past oldest; otherwise the last N days. newest is today.
    QUrlQuery query;
    const QDate today = QDate::currentDate();
    // Once after an update that needs it, the whole history is asked for, whatever window the
    // caller wanted: 2026-10-04 to remove old activities deleted on intervals.icu and rename rows
    // stored under a raw sport type; 2026-11-07 (fullPass3) to give every row its UTC start
    // (start_utc). Marked done when the reply has been applied.
    const bool fullPass = !settings.value(QStringLiteral("connections/intervals_icu/fullPass3")).toBool();
    if (fullPass)
        oldestDays = 0;
    const QDate oldest = oldestDays > 0 ? today.addDays(-oldestDays) : QDate(2005, 1, 1);
    query.addQueryItem(QStringLiteral("oldest"), oldest.toString(Qt::ISODate));
    query.addQueryItem(QStringLiteral("newest"), today.toString(Qt::ISODate));
    url.setQuery(query);
    QNetworkRequest req(url);
    const QByteArray basic = QByteArrayLiteral("API_KEY:") + key.toUtf8();
    req.setRawHeader("Authorization", "Basic " + basic.toBase64());
    // Same Cloudflare workaround as GearService: the empty default UA is 1010-banned.
    req.setRawHeader("User-Agent",
                     "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Sommet/1.0");

    setLoading(true);
    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, fullPass]() {
        reply->deleteLater();
        setLoading(false);
        if (reply->error() != QNetworkReply::NoError) {
            // importError has no listener on most pages, so a failed sync used to leave no trace.
            qWarning().noquote() << "[intervals] activity import failed:" << backendErrorText(reply);
            emit importError(backendErrorText(reply));
            return;
        }
        const QJsonDocument doc = QJsonDocument::fromJson(reply->readAll());
        if (!doc.isArray()) {
            emit importError(tr("Unexpected response from Intervals.icu."));
            return;
        }
        importActivitiesInto(doc.array());
        if (fullPass)
            QSettings().setValue(QStringLiteral("connections/intervals_icu/fullPass3"), true);
    });
}

// intervals.icu (Strava-style) activity "type" -> this app's canonical ActivityTypes name, so
// an imported move gets the right sport icon and reads consistently with watch moves (which put
// the sport in the name too). Unknown types fall back to the raw type, then "Unspecified sport"
// resolves a generic badge. André, 2026-08-24: "assign imported activities with the good icons".
// A readable name for the intervals.icu upload source connector, when there's no device_name.
static QString friendlySource(const QString &source)
{
    static const QHash<QString, QString> map = {
        {QStringLiteral("GARMIN_CONNECT"), QStringLiteral("Garmin")},
        {QStringLiteral("STRAVA"), QStringLiteral("Strava")},
        {QStringLiteral("ZWIFT"), QStringLiteral("Zwift")},
        {QStringLiteral("WAHOO"), QStringLiteral("Wahoo")},
        {QStringLiteral("POLAR"), QStringLiteral("Polar")},
        {QStringLiteral("SUUNTO"), QStringLiteral("Suunto")},
        {QStringLiteral("COROS"), QStringLiteral("COROS")},
        {QStringLiteral("UPLOAD"), QStringLiteral("Manual upload")},
        {QStringLiteral("MANUAL"), QStringLiteral("Manual entry")},
    };
    const QString mapped = map.value(source);
    if (!mapped.isEmpty())
        return mapped;
    return source;  // unknown connector: show it verbatim rather than nothing
}

// A readable form of a sport type no table knows: "EMountainBikeRide" -> "E mountain bike ride",
// "resort_skiing" -> "Resort skiing". Never the raw key (André, 2026-10-03: the list showed
// "EMountainBikeRide" and "HighIntensityIntervalTraining").
static QString humanizeSportType(const QString &type)
{
    QString out;
    for (int i = 0; i < type.size(); ++i) {
        const QChar c = type.at(i);
        if (c == QLatin1Char('_')) { out += QLatin1Char(' '); continue; }
        if (c.isUpper() && i > 0 && !out.endsWith(QLatin1Char(' ')))
            out += QLatin1Char(' ');
        out += (i == 0) ? c.toUpper() : c.toLower();
    }
    out = out.simplified();
    return out.isEmpty() ? QStringLiteral("Unspecified sport") : out;
}

// intervals.icu activity type -> Suunto's sport name. The table is shared/sport_names.json (the
// same one Android uses), so a move reads the same in both apps whatever recorded it.
static QString sportNameForIntervalsType(const QString &type)
{
    const QString mapped = SportNames::intervals().value(type);
    return mapped.isEmpty() ? humanizeSportType(type) : mapped;
}

void ActivityService::importActivitiesInto(const QJsonArray &arr)
{
    if (!m_db.isOpen()) {
        emit importError(tr("Local activity store isn't open."));
        return;
    }
    // Pull-only refresh: replace the previous intervals.icu snapshot wholesale (de-dup by
    // simply clearing it first), then re-insert. Watch rows are never touched.
    // One transaction around the whole refresh - without it each of the (often thousands of)
    // inserts is its own fsync, which took tens of seconds and held the DB lock the whole time.
    m_db.transaction();

    // Incremental import (was: DELETE every intervals row + re-insert the whole history on every
    // sync, which re-imported thousands each time, reported them all as "imported", and on the
    // 15-min auto-sync re-parsed the entire cache repeatedly - André, 2026-09-20: "it said it
    // imported 4722 activities... most were already here"). Now we only insert activities we don't
    // already have (keyed by the intervals id), so a routine sync with nothing new inserts 0 and
    // reports 0, and the periodic churn is gone.
    // id -> (row key, stored name). The name and key are kept so the two corrections below - a
    // raw sport name, an activity deleted remotely - touch exactly the rows that need it, by
    // primary key. (A first version ran one UPDATE per activity filtered on external_id: no
    // index, 4,700 scans of a 240 MB table on the UI thread - the app froze for minutes.)
    struct Held { int idx; QString device; QString name; QString start; bool hasUtc; };
    QHash<QString, Held> existing;
    QSqlQuery ex(m_db);
    if (ex.exec(QStringLiteral("SELECT external_id, idx, device, name, start_time, start_utc IS NOT NULL "
                               "FROM activities "
                               "WHERE source = 'intervals' AND COALESCE(external_id,'') <> ''")))
        while (ex.next())
            existing.insert(ex.value(0).toString(),
                            {ex.value(1).toInt(), ex.value(2).toString(), ex.value(3).toString(),
                             ex.value(4).toString(), ex.value(5).toBool()});
    // intervals.icu's start_date is the true UTC start (start_date_local is what the list shows).
    auto utcOf = [](const QJsonObject &o) -> QVariant {
        const QString iso = o.value(QStringLiteral("start_date")).toString();
        static const QRegularExpression zoned(QStringLiteral("(Z|[+-]\\d\\d:?\\d\\d)$"));
        if (!zoned.match(iso).hasMatch())
            return QVariant();                        // no zone: not a UTC instant, leave unknown
        const QDateTime dt = QDateTime::fromString(iso, Qt::ISODate);
        return dt.isValid() ? QVariant(dt.toSecsSinceEpoch()) : QVariant();
    };

    // New rows use negative idx, below the lowest existing imported idx, so (idx, device) never
    // collides with an intervals row already stored.
    int idx = -1;
    QSqlQuery mn(m_db);
    if (mn.exec(QStringLiteral("SELECT MIN(idx) FROM activities WHERE source = 'intervals'"))
            && mn.next() && !mn.value(0).isNull())
        idx = mn.value(0).toInt() - 1;

    // What this reply holds, and from when: an activity we have inside that window that the
    // reply no longer lists was deleted on intervals.icu (see the removal after the loop).
    QSet<QString> fetched;
    QString windowStart;

    int count = 0;
    // Did this import change any row the list shows? A routine 15-minute import with nothing
    // new used to reload the whole library anyway: 2 s with the window held on a Core 2 Quad,
    // then every page re-totalled it (P5Q, 2026-11-20).
    bool listChanged = false;
    for (const QJsonValue &v : arr) {
        const QJsonObject o = v.toObject();
        const QString extId = o.value(QStringLiteral("id")).toVariant().toString();
        if (!extId.isEmpty())
            fetched.insert(extId);
        const QString startLocal = o.value(QStringLiteral("start_date_local")).toString();
        if (!startLocal.isEmpty() && (windowStart.isEmpty() || startLocal < windowStart))
            windowStart = startLocal;
        // Already have this one (or saw it earlier in this same batch) - skip, don't re-insert.
        // One thing does follow intervals.icu on a row we already hold: its sport. A sport
        // changed there (André, 2026-10-05: 23 handheld tracks retyped from Run to Hike still
        // read "Running" here and counted under Running in Totals) or a name stored raw before
        // the shared sport table ("EMountainBikeRide") is brought in line. Neither app lets the
        // sport of an imported activity be edited locally, so there is nothing of the user's to
        // overwrite. By primary key, and only for rows that actually differ.
        if (!extId.isEmpty() && existing.contains(extId)) {
            const Held &h = existing[extId];
            const QString rawType = o.value(QStringLiteral("type")).toString();
            const QString proper = sportNameForIntervalsType(rawType);
            if (h.idx != INT_MIN && !rawType.isEmpty() && h.name != proper) {
                QSqlQuery fix(m_db);
                fix.prepare(QStringLiteral("UPDATE activities SET name = ? WHERE idx = ? AND device = ?"));
                fix.addBindValue(proper); fix.addBindValue(h.idx); fix.addBindValue(h.device);
                fix.exec();
                listChanged = true;
            }
            // Rows imported before start_utc existed get their UTC start (the one-time full
            // pass below asks for the whole history so every row is reached once).
            if (h.idx != INT_MIN && !h.hasUtc) {
                const QVariant utc = utcOf(o);
                if (utc.isValid()) {
                    QSqlQuery fix(m_db);
                    // updated_at moves too, so the shared database passes the UTC start on to
                    // devices that only pull from it (once per row).
                    fix.prepare(QStringLiteral("UPDATE activities SET start_utc = ?, updated_at = ? "
                                               "WHERE idx = ? AND device = ?"));
                    fix.addBindValue(utc); fix.addBindValue(QDateTime::currentMSecsSinceEpoch());
                    fix.addBindValue(h.idx); fix.addBindValue(h.device);
                    fix.exec();
                    listChanged = true;
                }
            }
            continue;
        }
        // Store the mapped SPORT as the name so the badge shows the right icon and it reads
        // like a watch move. (The intervals.icu free-text title isn't kept - the sport is what
        // every other activity in the app shows.)
        const QString type = o.value(QStringLiteral("type")).toString();
        const QString name = sportNameForIntervalsType(type);
        const QString start = o.value(QStringLiteral("start_date_local")).toString();
        int duration = o.value(QStringLiteral("moving_time")).toInt();
        if (duration == 0)
            duration = o.value(QStringLiteral("elapsed_time")).toInt();
        const double distance = o.value(QStringLiteral("distance")).toDouble();
        const double ascent = o.value(QStringLiteral("total_elevation_gain")).toDouble();
        const int calories = o.value(QStringLiteral("calories")).toInt();
        // Skip junk/test entries - isJunkActivity() (planned/manual/test uploads
        // with no real recorded activity, André 2026-08-24: "it was tests for our app"). An
        // activity needs at least ~1 min OR ~100 m to count; these live on intervals.icu so the
        // filter has to run on every import, not just a one-off local delete.
        if (isJunkActivity(duration, distance))
            continue;
        // Prefer the real device name; fall back to a friendly form of the source connector.
        QString device = o.value(QStringLiteral("device_name")).toString();
        if (device.isEmpty())
            device = friendlySource(o.value(QStringLiteral("source")).toString());

        QSqlQuery ins(m_db);
        ins.prepare(QStringLiteral(
            "INSERT INTO activities "
            "(idx, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
            " start_time, source, external_id, device, start_utc) "
            "VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'intervals', ?, ?, ?)"));
        ins.addBindValue(idx--);
        ins.addBindValue(name);
        ins.addBindValue(duration);
        ins.addBindValue(distance);
        ins.addBindValue(ascent);
        ins.addBindValue(calories);
        ins.addBindValue(start);
        ins.addBindValue(extId);
        ins.addBindValue(device);
        ins.addBindValue(utcOf(o));
        if (ins.exec() && !extId.isEmpty())
            m_intervalsFitQueue.append({idx + 1, device});   // sync/09: its FIT goes to the NAS too
        if (!extId.isEmpty())
            existing.insert(extId, {INT_MIN, QString(), QString(), QString(), true});   // new this run
        ++count;
    }
    // An activity deleted on intervals.icu goes here too. The import has only ADDED since
    // 2026-09-20, so a deleted one stayed for good (André, 2026-10-04: 14 multi-day GPS track
    // logs deleted there - up to 39,310 h each - were still in Home's "1,280 h this year"). The
    // reply covers [windowStart, now] completely, so what we hold in that window and it does not
    // list is gone there. Guard: never more than half of the window at once - a cut-short reply
    // must not empty the list.
    if (!windowStart.isEmpty() && !fetched.isEmpty()) {
        QList<Held> gone;
        QStringList goneIds;
        int inWindow = 0;
        for (auto it = existing.cbegin(); it != existing.cend(); ++it) {
            if (it->idx == INT_MIN || it->start < windowStart)
                continue;                       // added in this run, or older than the reply covers
            ++inWindow;
            if (!fetched.contains(it.key())) {
                gone.append(*it);
                goneIds.append(it.key());
            }
        }
        // A prune deletes on the NAS and every synced device for good, so one reply that leaves
        // an activity out (paging, a passing API gap) must not do it: an activity is only pruned
        // when an import at least a day after the first miss still doesn't list it (2026-11-12
        // review). What is listed again is forgotten.
        {
            const qint64 nowMs = QDateTime::currentMSecsSinceEpoch();
            constexpr qint64 kConfirmAfterMs = 24LL * 3600 * 1000;
            QHash<QString, qint64> since;
            QSqlQuery m(m_db);
            if (m.exec(QStringLiteral("SELECT external_id, since FROM intervals_missing")))
                while (m.next())
                    since.insert(m.value(0).toString(), m.value(1).toLongLong());
            QSqlQuery clr(m_db);
            clr.prepare(QStringLiteral("DELETE FROM intervals_missing WHERE external_id = ?"));
            for (auto it = since.cbegin(); it != since.cend(); ++it)
                if (!goneIds.contains(it.key())) {
                    clr.bindValue(0, it.key());
                    clr.exec();
                }
            QSqlQuery add(m_db);
            add.prepare(QStringLiteral("INSERT OR IGNORE INTO intervals_missing (external_id, since) VALUES (?, ?)"));
            QList<Held> confirmed;
            for (int i = 0; i < gone.size(); ++i) {
                const auto f = since.constFind(goneIds.at(i));
                if (f == since.cend()) {
                    add.bindValue(0, goneIds.at(i));
                    add.bindValue(1, nowMs);
                    add.exec();
                } else if (nowMs - f.value() >= kConfirmAfterMs) {
                    confirmed.append(gone.at(i));
                }
            }
            if (confirmed.size() != gone.size())
                qInfo().noquote() << "[intervals] import:" << (gone.size() - confirmed.size())
                                  << "missing for less than a day - kept until the next import confirms";
            gone = confirmed;
        }
        qInfo().noquote() << "[intervals] import:" << fetched.size() << "listed," << count << "new,"
                          << gone.size() << "no longer there, of" << inWindow << "held";
        // Hard cap too: since 0.2.65 a prune also deletes on the NAS and every synced device, so a
        // mass delete on intervals.icu (or an emptied account) must not wipe the user's own copy.
        // A normal week deletes a handful; more than kMaxPrune at once is skipped and logged.
        constexpr int kMaxPrune = 20;
        if (gone.size() > kMaxPrune)
            qWarning().noquote() << "[intervals] import:" << gone.size()
                                 << "activities are gone from intervals.icu - more than" << kMaxPrune
                                 << "at once, so nothing was deleted here. Delete them in Sommet if intended.";
        if (!gone.isEmpty() && gone.size() <= kMaxPrune && gone.size() * 2 <= inWindow) {
            QSqlQuery del(m_db);
            del.prepare(QStringLiteral("DELETE FROM activities WHERE idx = ? AND device = ? AND source = 'intervals'"));
            // Also tombstone it for Sommet Sync, like a delete in the app: otherwise the NAS kept
            // the row, every other device kept it, and this one pulled it back on a full pull and
            // pruned it again (2026-11-08: 81 eTrex rides deleted on intervals.icu lived on in the
            // NAS and on the P5Q). The next sommet push sends every tombstone in the set.
            QSqlQuery tomb(m_db);
            tomb.prepare(QStringLiteral("INSERT OR IGNORE INTO sommet_deleted (uid) VALUES (?)"));
            for (const Held &h : std::as_const(gone)) {
                del.bindValue(0, h.idx);
                del.bindValue(1, h.device);
                del.exec();
                listChanged = true;
                if (!h.device.isEmpty() && !h.start.isEmpty()) {
                    const QString uid = sommetUid(h.device, h.start);
                    m_sommetTombstones.insert(uid);
                    tomb.bindValue(0, uid);
                    tomb.exec();
                }
            }
        }
    }
        m_db.commit();
    if (count > 0 || listChanged || m_activities.isEmpty()) {
        dbLoadAll();
        emit activitiesChanged();
    }
    emit importFinished(count);
    // Pull the GPS traces for what was just imported (André, 2026-08-25 - imported outdoor
    // moves used to show "No GPS track" because the list endpoint carries no positions). Bounded
    // per run so this stays a background trickle rather than thousands of calls at once; the
    // remaining count comes back on trackBackfillFinished for a caller that wants to continue.
    backfillIntervalsTracks(150);
    fetchNextIntervalsFit();
}

// sync/09 (2026-11-19): each move just imported from intervals.icu gets its original FIT, kept
// here, so the next Sommet Sync puts it on the NAS. Before, only opening a move's Charts on the
// desktop fetched it, and the tablet showed a Suunto pool swim as distance and time only (the
// FIT has its 46 lengths, heart rate and stroke rate). One at a time, at most 50 a run.
void ActivityService::fetchNextIntervalsFit()
{
    if (m_intervalsFitRunning)
        return;
    if (m_intervalsFitQueue.isEmpty() || m_intervalsFitDone >= 50) {
        if (m_intervalsFitDone > 0)
            qInfo("[intervals] kept %d original FITs for the NAS", m_intervalsFitDone);
        m_intervalsFitQueue.clear();
        m_intervalsFitDone = 0;
        return;
    }
    const auto next = m_intervalsFitQueue.takeFirst();
    m_intervalsFitRunning = true;
    fetchIntervalsFitThen(next.first, next.second, [this](const QString &fit, const QString &err) {
        m_intervalsFitRunning = false;
        if (!fit.isEmpty())
            ++m_intervalsFitDone;
        else if (!err.isEmpty())
            qInfo().noquote() << "[intervals] no FIT kept:" << err;
        fetchNextIntervalsFit();
    });
}

// Garmin activity typeKey -> Suunto's sport name (shared/sport_names.json, "garmin").
static QString sportNameForGarminType(const QString &typeKey)
{
    const QString mapped = SportNames::garmin().value(typeKey);
    return mapped.isEmpty() ? humanizeSportType(typeKey) : mapped;
}

void ActivityService::importFromGarmin(int days)
{
    const QUrl url(kBackendBase + QStringLiteral("/api/garmin/activities?days=%1")
                   .arg(days > 0 ? days : 3650));
    setLoading(true);
    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        reply->deleteLater();
        setLoading(false);
        if (reply->error() != QNetworkReply::NoError) {
            emit importError(backendErrorText(reply));
            return;
        }
        const auto o = QJsonDocument::fromJson(reply->readAll()).object();
        if (!o.value(QStringLiteral("ok")).toBool(false)) {
            emit importError(o.value(QStringLiteral("needLogin")).toBool(false)
                ? tr("Sign in to Garmin on the Weight page first.")
                : o.value(QStringLiteral("error")).toString(tr("Garmin activity import failed.")));
            return;
        }
        importGarminActivitiesInto(o.value(QStringLiteral("activities")).toArray());
    });
}

void ActivityService::importGarminActivitiesInto(const QJsonArray &arr)
{
    if (!m_db.isOpen()) {
        emit importError(tr("Local activity store isn't open."));
        return;
    }
    m_db.transaction();
    QSqlQuery del(m_db);
    del.exec(QStringLiteral("DELETE FROM activities WHERE source = 'garmin'"));

    int idx = -1000000;   // separate negative range from intervals imports, avoid idx collisions
    int count = 0;
    for (const QJsonValue &v : arr) {
        const QJsonObject o = v.toObject();
        const int duration = o.value(QStringLiteral("duration")).toInt();
        const double distance = o.value(QStringLiteral("distance")).toDouble();
        if (isJunkActivity(duration, distance))   // skip test/junk, same rule as intervals import
            continue;
        QSqlQuery ins(m_db);
        ins.prepare(QStringLiteral(
            "INSERT INTO activities "
            "(idx, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
            " start_time, source, external_id, device) "
            "VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'garmin', ?, ?)"));
        ins.addBindValue(idx--);
        ins.addBindValue(sportNameForGarminType(o.value(QStringLiteral("typeKey")).toString()));
        ins.addBindValue(duration);
        ins.addBindValue(distance);
        ins.addBindValue(o.value(QStringLiteral("ascent")).toDouble());
        ins.addBindValue(o.value(QStringLiteral("calories")).toInt());
        ins.addBindValue(o.value(QStringLiteral("start")).toString());
        ins.addBindValue(o.value(QStringLiteral("id")).toVariant().toString());
        ins.addBindValue(o.value(QStringLiteral("device")).toString());
        ins.exec();
        ++count;
    }
    m_db.commit();
    dbLoadAll();
    emit activitiesChanged();
    emit importFinished(count);
}

int ActivityService::unsyncedBikeCount(const QString &kind, const QStringList &files) const
{
    if (!m_db.isOpen() || files.isEmpty())
        return files.size();
    // Files already pulled from THIS device before (the FreeFileSync-style history) - never new.
    QSet<QString> seen;
    { QSqlQuery q(QStringLiteral("SELECT key FROM bike_seen"), m_db);
      while (q.next()) seen.insert(q.value(0).toString()); }
    // Rides already in the library from ANY source (watch, intervals.icu, a previous sync) - so a
    // ride you already have isn't counted as "new" just because its file also sits on the device
    // (André, 2026-09-20: "66 new when all rides are on intervals"). Device files are timestamp-
    // named (YYYY-MM-DD-HH-MM-SS.fit, see mtp_import.py), so we match by start time WITHOUT pulling
    // or decoding them - the same window importBikeActivitiesInto() uses (±5 min, plus a tight
    // whole-hour arm for tz/DST storage offsets).
    QList<qint64> existing;
    { QSqlQuery q(QStringLiteral("SELECT start_time FROM activities"), m_db);
      while (q.next()) {
          const QDateTime dt = QDateTime::fromString(q.value(0).toString(), Qt::ISODate);
          if (dt.isValid()) existing.append(dt.toSecsSinceEpoch());
      } }
    auto fileEpoch = [](const QString &f) -> qint64 {
        QString base = f;
        const int slash = base.lastIndexOf(QLatin1Char('/'));
        if (slash >= 0) base = base.mid(slash + 1);
        if (base.endsWith(QStringLiteral(".fit"), Qt::CaseInsensitive)) base.chop(4);
        // Bryton Aero: yyMMddHHmmss.fit (12 bare digits, e.g. 260924112533 -> 2026-09-24 11:25:33).
        // Rewrite it into the dashed form below, pinning the century to 2000 (Qt's `yy` pivot is
        // version-dependent), so ONE parse serves both devices and the "N new" badge stays
        // accurate (André, 2026-09-24). Local-time interpretation like the Garmin/Karoo names;
        // the whole-hour arm in alreadyHave() absorbs any tz/DST offset vs the library.
        if (base.size() == 12) {
            bool allDigits = true;
            for (const QChar c : base) { if (!c.isDigit()) { allDigits = false; break; } }
            if (allDigits)
                base = QStringLiteral("20%1-%2-%3-%4-%5-%6")
                           .arg(base.mid(0, 2), base.mid(2, 2), base.mid(4, 2),
                                base.mid(6, 2), base.mid(8, 2), base.mid(10, 2));
        }
        // Garmin/Hammerhead: yyyy-MM-dd-HH-mm-ss.fit (and the rewritten Bryton name above).
        const QDateTime dt = QDateTime::fromString(base, QStringLiteral("yyyy-MM-dd-HH-mm-ss"));
        return dt.isValid() ? dt.toSecsSinceEpoch() : -1;
    };
    auto alreadyHave = [&](qint64 epoch) -> bool {
        if (epoch < 0) return false;                 // filename isn't a timestamp -> can't match
        for (qint64 e : existing) {
            const qint64 dd = qAbs(epoch - e);
            if (dd <= 300) return true;                                  // same instant (±5 min)
            if (qAbs(dd - 3600) <= 120 || qAbs(dd - 7200) <= 120) return true;  // tz/DST hour offset
        }
        return false;
    };
    int n = 0;
    for (const QString &f : files) {
        if (seen.contains(kind + QLatin1Char('|') + f)) continue;   // already pulled from this device
        if (alreadyHave(fileEpoch(f))) continue;                    // already in the library elsewhere
        ++n;
    }
    return n;
}

void ActivityService::importFromBikeComputers()
{
    setLoading(true);
    // Step 1 - list the connected device(s) and their ride files (cheap: listed, not pulled).
    QNetworkReply *list = m_network.get(QNetworkRequest(
        QUrl(kBackendBase + QStringLiteral("/api/mtp/devices"))));
    connect(list, &QNetworkReply::finished, this, [this, list]() {
        list->deleteLater();
        if (list->error() != QNetworkReply::NoError) {
            setLoading(false);
            emit bikeImportError(list->errorString());
            return;
        }
        const auto root = QJsonDocument::fromJson(list->readAll()).object();
        if (!root.value(QStringLiteral("ok")).toBool(false)) {
            setLoading(false);
            emit bikeImportError(root.value(QStringLiteral("error"))
                                 .toString(tr("Couldn't reach the bike computer.")));
            return;
        }
        // The sync history: which device files have we already handled?
        QSet<QString> seen;
        if (m_db.isOpen()) {
            QSqlQuery q(QStringLiteral("SELECT key FROM bike_seen"), m_db);
            while (q.next())
                seen.insert(q.value(0).toString());
        }
        QJsonArray toPull;      // {kind,name} of files not yet handled
        QStringList allKeys;    // "kind|name" of every file currently on the device(s)
        for (const auto &dv : root.value(QStringLiteral("devices")).toArray()) {
            const auto d = dv.toObject();
            const QString kind = d.value(QStringLiteral("kind")).toString();
            for (const auto &fv : d.value(QStringLiteral("files")).toArray()) {
                const QString name = fv.toString();
                const QString key = kind + QLatin1Char('|') + name;
                allKeys << key;
                if (!seen.contains(key)) {
                    QJsonObject f;
                    f.insert(QStringLiteral("kind"), kind);
                    f.insert(QStringLiteral("name"), name);
                    toPull.append(f);
                }
            }
        }
        if (toPull.isEmpty()) {                 // nothing new on any device - instant, no pull
            setLoading(false);
            emit bikeImportFinished(0, 0);   // nothing new on the device since last sync
            return;
        }
        // Step 2 - pull + decode ONLY the new files, then import the non-duplicates.
        QJsonObject payload;
        payload.insert(QStringLiteral("files"), toPull);
        QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/mtp/import")));
        req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
        req.setTransferTimeout(600000);        // pulling/decoding is slow; plenty of headroom
        QNetworkReply *imp = m_network.post(req, QJsonDocument(payload).toJson());
        connect(imp, &QNetworkReply::finished, this, [this, imp, allKeys]() {
            imp->deleteLater();
            setLoading(false);
            if (imp->error() != QNetworkReply::NoError) {
                emit bikeImportError(imp->errorString());
                return;
            }
            const auto o = QJsonDocument::fromJson(imp->readAll()).object();
            if (!o.value(QStringLiteral("ok")).toBool(false)) {
                emit bikeImportError(o.value(QStringLiteral("error"))
                                     .toString(tr("Import from the bike computer failed.")));
                return;
            }
            const bool stored = importBikeActivitiesInto(o.value(QStringLiteral("activities")).toArray());
            // Mark every file now on the device(s) as handled - duplicates included, so they are
            // never pulled/decoded again on the next sync (the FreeFileSync-style history). Not
            // when a ride failed to save: then the next sync tries again.
            if (stored && m_db.isOpen()) {
                m_db.transaction();
                QSqlQuery ins(m_db);
                ins.prepare(QStringLiteral("INSERT OR IGNORE INTO bike_seen (key) VALUES (?)"));
                for (const QString &k : allKeys) {
                    ins.addBindValue(k);
                    ins.exec();
                }
                m_db.commit();
            }
        });
    });
}

void ActivityService::importFromMagene(const QString &address, const QStringList &files)
{
    importFromBleBike(QStringLiteral("c406"), QStringLiteral("/api/magene/import"),
                      tr("Magene"), address, files);
}

void ActivityService::importFromBrytonBle(const QString &address, const QStringList &files)
{
    importFromBleBike(QStringLiteral("bryton"), QStringLiteral("/api/brytonble/import"),
                      tr("Bryton"), address, files);
}

void ActivityService::importFromWahooBle(const QStringList &files)
{
    importFromBleBike(QStringLiteral("wahoo"), QStringLiteral("/api/wahooble/import"),
                      tr("ELEMNT"), QStringLiteral("ELEMNT"), files);
}

// A Bluetooth bike computer: pull only the listed files not yet in the sync history (bike_seen,
// keyed "<tag>|<file name>" - shared with the cable import), decode, insert with the library's
// start-time dedup. tag = library source tag, endpoint = the backend's import route.
void ActivityService::importFromBleBike(const QString &tag, const QString &endpoint,
                                        const QString &deviceName, const QString &address,
                                        const QStringList &files)
{
    if (address.isEmpty()) {
        emit bikeImportError(tr("No %1 device selected.").arg(deviceName));
        return;
    }
    setLoading(true);
    // The client already listed the device's ride files over BLE (the scan step), so - unlike the
    // MTP path - there's no cheap re-list to do here; work straight from `files`. Dedup against
    // the sync history so a slow BLE pull only ever fetches genuinely-new rides.
    QSet<QString> seen;
    if (m_db.isOpen()) {
        QSqlQuery q(QStringLiteral("SELECT key FROM bike_seen"), m_db);
        while (q.next())
            seen.insert(q.value(0).toString());
    }
    QJsonArray toPull;      // {name} of files not yet handled
    QStringList allKeys;    // "<tag>|name" of every file currently on the device
    for (const QString &name : files) {
        const QString key = tag + QLatin1Char('|') + name;
        allKeys << key;
        if (!seen.contains(key)) {
            QJsonObject f;
            f.insert(QStringLiteral("name"), name);
            toPull.append(f);
        }
    }
    if (toPull.isEmpty()) {                 // nothing new on the device - instant, no BLE pull
        setLoading(false);
        emit bikeImportFinished(0, 0);
        return;
    }
    QJsonObject payload;
    payload.insert(QStringLiteral("address"), address);
    payload.insert(QStringLiteral("files"), toPull);
    QNetworkRequest req(QUrl(kBackendBase + endpoint));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setTransferTimeout(600000);        // a BLE pull + decode is slow; plenty of headroom
    QNetworkReply *imp = m_network.post(req, QJsonDocument(payload).toJson());
    connect(imp, &QNetworkReply::finished, this, [this, imp, allKeys, deviceName]() {
        imp->deleteLater();
        setLoading(false);
        if (imp->error() != QNetworkReply::NoError) {
            emit bikeImportError(imp->errorString());
            return;
        }
        const auto o = QJsonDocument::fromJson(imp->readAll()).object();
        if (!o.value(QStringLiteral("ok")).toBool(false)) {
            emit bikeImportError(o.value(QStringLiteral("error"))
                                 .toString(tr("Import from the %1 failed.").arg(deviceName)));
            return;
        }
        const bool stored = importBikeActivitiesInto(o.value(QStringLiteral("activities")).toArray());
        // Mark every file now on the device as handled - duplicates included, so they're never
        // pulled/decoded again on the next sync (the FreeFileSync-style history, shared with MTP).
        // Not when a ride failed to save: then the next sync tries again.
        if (stored && m_db.isOpen()) {
            m_db.transaction();
            QSqlQuery ins(m_db);
            ins.prepare(QStringLiteral("INSERT OR IGNORE INTO bike_seen (key) VALUES (?)"));
            for (const QString &k : allKeys) {
                ins.addBindValue(k);
                ins.exec();
            }
            m_db.commit();
        }
    });
}

bool ActivityService::importBikeActivitiesInto(const QJsonArray &arr)
{
    if (!m_db.isOpen()) {
        emit importError(tr("Local activity store isn't open."));
        return false;
    }
    // Only import rides we DON'T already have (André, 2026-09-04: "only allow to sync non-
    // duplicates... huge chance some rides are already in our library"). Load the start time +
    // duration of every activity already stored, and skip any incoming ride that matches one
    // within a few minutes with a comparable duration - whatever source it came from (a watch,
    // intervals.icu, Garmin, or a previous sync of this same device). This is the same match
    // dedupeActivities() uses for the display, applied here so duplicates never even land.
    auto epochOf = [](const QString &iso) -> qint64 {
        if (iso.isEmpty()) return -1;
        const QDateTime dt = QDateTime::fromString(iso, Qt::ISODate);
        return dt.isValid() ? dt.toSecsSinceEpoch() : -1;
    };
    // Same rule as the list (samemove.h): a true UTC start within 3 min, then distance (or
    // duration) agreeing. Starts without a zone use start_utc (intervals.icu rows).
    QList<SameMoveRow> existing;
    {
        QSqlQuery q(QStringLiteral(
            "SELECT start_time, duration_s, distance_m, COALESCE(source,''), device, "
            "COALESCE(start_utc, 0) FROM activities"), m_db);
        while (q.next()) {
            SameMoveRow r;
            const qint64 utc = q.value(5).toLongLong();
            r.start = utc > 0 ? utc : epochOf(q.value(0).toString());
            r.durationS = q.value(1).toInt();
            r.distanceM = q.value(2).toDouble();
            const QString src = q.value(3).toString();
            r.watch = src.isEmpty() || src == QStringLiteral("watch");
            r.device = q.value(4).toString().toStdString();
            existing.append(r);
        }
    }
    auto alreadyHave = [&](qint64 epoch, int dur, double dist) -> bool {
        SameMoveRow in;
        in.start = epoch;
        in.durationS = dur;
        in.distanceM = dist;
        for (const SameMoveRow &e : std::as_const(existing))
            if (sameMove(in, e))
                return true;
        return false;
    };

    // Its own negative range, clear of intervals and garmin(-1e6) imports, continuing BELOW the
    // lowest bike row already stored. A fixed start (-2000000) re-used the same numbers on every
    // sync, so (idx, device) clashed with the previous sync's rides and the INSERT failed
    // silently (André's Edge, 2026-11-07).
    int idx = -2000000;
    {
        QSqlQuery mn(m_db);
        if (mn.exec(QStringLiteral("SELECT MIN(idx) FROM activities WHERE idx <= -2000000"))
                && mn.next() && !mn.value(0).isNull())
            idx = std::min(idx, mn.value(0).toInt() - 1);
    }
    m_db.transaction();
    int count = 0, skipped = 0, failed = 0;
    for (const QJsonValue &v : arr) {
        const QJsonObject o = v.toObject();
        const int duration = o.value(QStringLiteral("durationSeconds")).toInt();
        const double distance = o.value(QStringLiteral("distanceMeters")).toDouble();
        if (isJunkActivity(duration, distance))   // skip junk/aborted, same rule as other imports
            continue;
        const qint64 epoch = epochOf(o.value(QStringLiteral("startTime")).toString());
        if (alreadyHave(epoch, duration, distance)) {   // already in the library from some source
            ++skipped;
            continue;
        }
        const QString source = o.value(QStringLiteral("kind")).toString();      // edge | karoo
        const QString extId = o.value(QStringLiteral("external_id")).toString();
        const QString gpx = o.value(QStringLiteral("gpx")).toString();
        // A GPS track (when the ride had one) for the map; indoor rides carry an empty gpx.
        QString trackJson;
        if (!gpx.isEmpty()) {
            const QVariantMap parsed = parseGpx(gpx);
            trackJson = QString::fromUtf8(QJsonDocument(QJsonArray::fromVariantList(
                parsed.value(QStringLiteral("track")).toList())).toJson(QJsonDocument::Compact));
        }
        // The device's own FIT, kept so it can be uploaded to intervals.icu verbatim - intervals
        // reads sport/sub_sport straight from it, so the type there matches our library by
        // construction (André, 2026-09-24: outdoor -> Cycling, trainer -> Indoor Cycling). Empty
        // for a source that didn't return one; exportToIntervals() just skips those.
        const QString fitB64 = o.value(QStringLiteral("fit")).toString();
        QSqlQuery ins(m_db);
        ins.prepare(QStringLiteral(
            "INSERT INTO activities "
            "(idx, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
            " start_time, track_json, gpx_text, fit_base64, source, external_id, device, moving_s) "
            "VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)"));
        ins.addBindValue(idx--);
        ins.addBindValue(o.value(QStringLiteral("sport")).toString());
        ins.addBindValue(duration);
        ins.addBindValue(distance);
        ins.addBindValue(o.value(QStringLiteral("ascentMeters")).toDouble());
        ins.addBindValue(o.value(QStringLiteral("energyKcal")).toInt());
        ins.addBindValue(o.value(QStringLiteral("startTime")).toString());
        ins.addBindValue(trackJson);
        ins.addBindValue(gpx);
        ins.addBindValue(fitB64);
        ins.addBindValue(source);
        ins.addBindValue(extId);
        ins.addBindValue(source);            // device = the source tag (edge/karoo/c406)
        {   // the FIT's timer time; NULL when the device didn't record one (sync/06)
            const int moving = o.value(QStringLiteral("movingSeconds")).toInt();
            ins.addBindValue(moving > 0 ? QVariant(moving) : QVariant(QMetaType(QMetaType::Int)));
        }
        if (!ins.exec()) {
            qWarning("[bike-import] could not store ride %s: %s",
                     qPrintable(o.value(QStringLiteral("startTime")).toString()),
                     qPrintable(ins.lastError().text()));
            ++failed;
            continue;
        }
        {   // so two incoming copies of one ride also de-dup
            SameMoveRow r;
            r.start = epoch; r.durationS = duration; r.distanceM = distance;
            existing.append(r);
        }
        ++count;
    }
    m_db.commit();
    dbLoadAll();
    emit activitiesChanged();
    if (failed > 0)
        emit bikeImportError(tr("%n ride(s) couldn't be saved. They stay on the device for the next sync.",
                                nullptr, failed));
    else
        emit bikeImportFinished(count, skipped);

    // Push the new rides to intervals.icu when the export scope is "everything" (bike computers
    // aren't the "suunto" watch scope). exportToIntervals() only uploads rows with a FIT that
    // aren't already marked exported, so this is a no-op when nothing new landed or nothing is
    // configured (André, 2026-09-24: bike rides should reach intervals like watch moves do).
    if (count > 0 && intervalsExportScope() == QStringLiteral("all"))
        exportToIntervals();
    return failed == 0;
}

void ActivityService::exportToIntervals()
{
    const QSettings settings;
    const QString athlete =
        settings.value(QStringLiteral("connections/intervals_icu/athleteId")).toString();
    const QString key =
        settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    if (athlete.isEmpty() || key.isEmpty()) {
        emit exportError(tr("Connect Intervals.icu in Settings first."));
        return;
    }
    if (!m_db.isOpen()) {
        emit exportError(tr("Local activity store isn't open."));
        return;
    }
    // Activities with a FIT we haven't already uploaded: the watch's own moves, plus bike
    // computers (Edge/Karoo/Magene/Bryton/Wahoo) whose device FIT we now keep - uploaded verbatim so
    // intervals reads sport/sub_sport straight from the device (Cycling vs Indoor Cycling etc.).
    // Rows that came FROM a cloud -
    // source='intervals' (this very service) or 'garmin' - are never pushed back; whitelisting
    // the push-able sources (rather than excluding intervals) keeps that safe by construction.
    struct Item { int idx; QString device; QByteArray fit; };
    QList<Item> items;
    QSqlQuery q(QStringLiteral(
        "SELECT idx, COALESCE(device, ''), fit_base64 FROM activities "
        "WHERE (source IS NULL OR source IN ('watch','edge','karoo','c406','bryton','wahoo')) "
        "AND fit_base64 IS NOT NULL AND fit_base64 <> '' "
        "AND (exported IS NULL OR exported = 0)"), m_db);
    while (q.next()) {
        const QByteArray fit = QByteArray::fromBase64(q.value(2).toString().toLatin1());
        if (!fit.isEmpty())
            items.append({q.value(0).toInt(), q.value(1).toString(), fit});
    }
    if (items.isEmpty()) {
        emit exportFinished(0, 0);  // nothing new to push
        return;
    }
    setLoading(true);
    m_exportPending = items.size();
    m_exportUploaded = 0;
    m_exportFailed = 0;
    for (const Item &item : items)
        uploadOneToIntervals(item.idx, item.device, item.fit, athlete, key);
}

void ActivityService::uploadOneToIntervals(int idx, const QString &device, const QByteArray &fit,
                                           const QString &athlete, const QString &key)
{
    QHttpMultiPart *multiPart = new QHttpMultiPart(QHttpMultiPart::FormDataType);
    QHttpPart filePart;
    filePart.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/fit"));
    filePart.setHeader(QNetworkRequest::ContentDispositionHeader,
                       QStringLiteral("form-data; name=\"file\"; filename=\"activity.fit\""));
    filePart.setBody(fit);
    multiPart->append(filePart);

    QNetworkRequest req(QUrl(
        QStringLiteral("https://intervals.icu/api/v1/athlete/%1/activities").arg(athlete)));
    const QByteArray basic = QByteArrayLiteral("API_KEY:") + key.toUtf8();
    req.setRawHeader("Authorization", "Basic " + basic.toBase64());
    req.setRawHeader("User-Agent",
                     "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Sommet/1.0");

    QNetworkReply *reply = m_network.post(req, multiPart);
    multiPart->setParent(reply);  // freed with the reply
    connect(reply, &QNetworkReply::finished, this, [this, reply, idx, device]() {
        reply->deleteLater();
        const int status =
            reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const bool ok = reply->error() == QNetworkReply::NoError
                        && (status == 200 || status == 201);
        if (ok) {
            ++m_exportUploaded;
            QSqlQuery up(m_db);
            up.prepare(QStringLiteral(
                "UPDATE activities SET exported = 1 WHERE idx = ? AND COALESCE(device, '') = ?"));
            up.addBindValue(idx);
            up.addBindValue(device);
            up.exec();
        } else {
            ++m_exportFailed;
        }
        if (--m_exportPending <= 0) {
            setLoading(false);
            emit exportFinished(m_exportUploaded, m_exportFailed);
        }
    });
}

QString ActivityService::intervalsExportScope() const
{
    return QSettings().value(QStringLiteral("intervals/exportScope"),
                             QStringLiteral("manual")).toString();
}

void ActivityService::setIntervalsExportScope(const QString &scope)
{
    QSettings().setValue(QStringLiteral("intervals/exportScope"), scope);
    // For a scope that includes watch moves, push what's outstanding right away (bulk export
    // is a no-op when there's nothing new). eTrex is driven from GarminService on its own sync.
    if (scope == QStringLiteral("suunto") || scope == QStringLiteral("all"))
        exportToIntervals();
}

void ActivityService::exportActivityToIntervals(const QString &name, const QString &fitBase64,
                                                const QString &gpxText)
{
    const QSettings settings;
    const QString athlete =
        settings.value(QStringLiteral("connections/intervals_icu/athleteId")).toString();
    const QString key =
        settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    if (athlete.isEmpty() || key.isEmpty()) {
        emit exportError(tr("Connect Intervals.icu in Settings first."));
        return;
    }
    // Prefer the FIT (carries the logged-app streams); fall back to GPX for eTrex moves, which
    // have no FIT. The activity name (if any) becomes the upload's filename hint.
    const QByteArray fit = QByteArray::fromBase64(fitBase64.toLatin1());
    const QString base = name.isEmpty() ? QStringLiteral("activity")
                                        : QString(name).replace(QLatin1Char('"'), QString());
    setLoading(true);
    m_exportPending = 1;
    m_exportUploaded = 0;
    m_exportFailed = 0;
    if (!fit.isEmpty()) {
        uploadFileToIntervals(-1, QString(), fit, QStringLiteral("application/fit"),
                              base + QStringLiteral(".fit"), athlete, key);
    } else if (!gpxText.isEmpty()) {
        uploadFileToIntervals(-1, QString(), gpxText.toUtf8(), QStringLiteral("application/gpx+xml"),
                              base + QStringLiteral(".gpx"), athlete, key);
    } else {
        setLoading(false);
        m_exportPending = 0;
        emit exportError(tr("This activity has no FIT or GPX data to upload."));
    }
}

// First and last <time> of a GPX, as UTC. A handheld's track log can span weeks in one file.
static bool gpxTimeSpan(const QString &gpx, QDateTime *first, QDateTime *last)
{
    static const QRegularExpression re(QStringLiteral("<time>\\s*([^<]+?)\\s*</time>"));
    const QRegularExpressionMatch a = re.match(gpx);
    const int lastAt = gpx.lastIndexOf(QStringLiteral("<time>"));
    if (!a.hasMatch() || lastAt < 0)
        return false;
    const QRegularExpressionMatch b = re.match(gpx, lastAt);
    *first = QDateTime::fromString(a.captured(1), Qt::ISODate);
    *last = b.hasMatch() ? QDateTime::fromString(b.captured(1), Qt::ISODate) : QDateTime();
    return first->isValid() && last->isValid();
}

void ActivityService::exportActivitiesToIntervals(const QVariantList &activities)
{
    QSettings settings;
    const QString athlete =
        settings.value(QStringLiteral("connections/intervals_icu/athleteId")).toString();
    const QString key =
        settings.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
    if (athlete.isEmpty() || key.isEmpty()) {
        emit exportError(tr("Connect Intervals.icu in Settings first."));
        return;
    }
    // Per-activity dedup key (eTrex moves have no DB idx). Kept in QSettings; marked optimistically
    // when we start the upload so a repeated sync doesn't re-push the same file.
    QStringList done = settings.value(QStringLiteral("intervals/exportedKeys")).toStringList();
    struct Item { QByteArray data; QString contentType, filename; };
    QList<Item> items;
    bool skipped = false;
    for (const QVariant &v : activities) {
        const QVariantMap a = v.toMap();
        const QString akey = a.value(QStringLiteral("startTime")).toString()
                             + QLatin1Char('|') + a.value(QStringLiteral("name")).toString();
        if (done.contains(akey))
            continue;
        // What must never be uploaded (André, 2026-10-04, after 14 "runs" of up to 39,310 h had
        // to be deleted from intervals.icu - they were eTrex/Dakota/Colorado track logs sent by
        // this export):
        //   * a track log, not an outing: more than 24 h between its first and last point;
        //   * a junk/test entry (the rule every import uses);
        //   * something intervals.icu already has - an activity of ours from there that starts
        //     within three minutes. The exportedKeys list alone was not enough: it lives in one
        //     config file, so another install (or a copy of the config) sent the file again, and
        //     25/09/2026 is on intervals.icu twice.
        // All three are remembered in exportedKeys so they are not looked at again.
        {
            const QString gpxText = a.value(QStringLiteral("gpxText")).toString();
            QDateTime first, last;
            const bool haveSpan = gpxTimeSpan(gpxText, &first, &last);
            bool skip = haveSpan && first.secsTo(last) > 24 * 3600;
            if (!skip)
                skip = isJunkActivity(a.value(QStringLiteral("durationSeconds")).toInt(),
                                      a.value(QStringLiteral("distanceMeters")).toDouble());
            if (!skip && haveSpan && m_db.isOpen()) {
                // intervals.icu rows are stored in local time; the GPX is UTC.
                const QDateTime local = first.toLocalTime();
                QSqlQuery q(m_db);
                q.prepare(QStringLiteral("SELECT 1 FROM activities WHERE source = 'intervals' "
                                         "AND start_time BETWEEN ? AND ? LIMIT 1"));
                q.addBindValue(local.addSecs(-180).toString(QStringLiteral("yyyy-MM-ddTHH:mm:ss")));
                q.addBindValue(local.addSecs(180).toString(QStringLiteral("yyyy-MM-ddTHH:mm:ss")));
                skip = q.exec() && q.next();
            }
            if (skip) {
                done << akey;
                skipped = true;
                continue;
            }
        }
        const QByteArray fit =
            QByteArray::fromBase64(a.value(QStringLiteral("fitBase64")).toString().toLatin1());
        const QString gpx = a.value(QStringLiteral("gpxText")).toString();
        const QString base = a.value(QStringLiteral("name")).toString().isEmpty()
            ? QStringLiteral("activity")
            : QString(a.value(QStringLiteral("name")).toString()).replace(QLatin1Char('"'), QString());
        if (!fit.isEmpty())
            items.append({fit, QStringLiteral("application/fit"), base + QStringLiteral(".fit")});
        else if (!gpx.isEmpty())
            items.append({gpx.toUtf8(), QStringLiteral("application/gpx+xml"),
                          base + QStringLiteral(".gpx")});
        else
            continue;
        done << akey;
    }
    if (items.isEmpty()) {
        if (skipped)
            settings.setValue(QStringLiteral("intervals/exportedKeys"), done);
        emit exportFinished(0, 0);
        return;
    }
    settings.setValue(QStringLiteral("intervals/exportedKeys"), done);
    setLoading(true);
    m_exportPending = items.size();
    m_exportUploaded = 0;
    m_exportFailed = 0;
    // These are handheld (eTrex) tracks: filed as hikes, not as the "Run" intervals.icu gives a
    // sport-less GPX (André, 2026-10-04).
    for (const Item &it : items)
        uploadFileToIntervals(-1, QString(), it.data, it.contentType, it.filename, athlete, key,
                              QStringLiteral("Hike"));
}

void ActivityService::exportActivityToGarmin(const QString &name, const QString &fitBase64,
                                             const QString &gpxText)
{
    Q_UNUSED(name)
    if (fitBase64.isEmpty() && gpxText.isEmpty()) {
        emit exportError(tr("This activity has no FIT or GPX data to upload."));
        return;
    }
    QJsonObject payload;
    if (!fitBase64.isEmpty())
        payload.insert(QStringLiteral("fit_base64"), fitBase64);
    else
        payload.insert(QStringLiteral("gpx"), gpxText);
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/garmin/upload")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    setLoading(true);
    QNetworkReply *reply = m_network.post(req, QJsonDocument(payload).toJson());
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        reply->deleteLater();
        setLoading(false);
        const auto o = QJsonDocument::fromJson(reply->readAll()).object();
        if (o.value(QStringLiteral("ok")).toBool(false))
            emit exportFinished(1, 0);
        else
            emit exportError(o.value(QStringLiteral("needLogin")).toBool(false)
                ? tr("Sign in to Garmin on the Weight page first.")
                : o.value(QStringLiteral("error")).toString(tr("Garmin upload failed.")));
    });
}

void ActivityService::uploadToGarmin(const QByteArray &data, bool isFit)
{
    QJsonObject payload;
    if (isFit)
        payload.insert(QStringLiteral("fit_base64"), QString::fromLatin1(data.toBase64()));
    else
        payload.insert(QStringLiteral("gpx"), QString::fromUtf8(data));
    QNetworkRequest req(QUrl(kBackendBase + QStringLiteral("/api/garmin/upload")));
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    QNetworkReply *reply = m_network.post(req, QJsonDocument(payload).toJson());
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        reply->deleteLater();
        const auto o = QJsonDocument::fromJson(reply->readAll()).object();
        if (o.value(QStringLiteral("ok")).toBool(false))
            ++m_exportUploaded;
        else
            ++m_exportFailed;
        if (--m_exportPending <= 0) {
            setLoading(false);
            emit exportFinished(m_exportUploaded, m_exportFailed);
        }
    });
}

void ActivityService::exportToGarmin()
{
    if (!m_db.isOpen()) {
        emit exportError(tr("Local activity store isn't open."));
        return;
    }
    QSettings settings;
    QStringList done = settings.value(QStringLiteral("garmin/exportedKeys")).toStringList();
    QList<QByteArray> fits;
    QSqlQuery q(QStringLiteral(
        "SELECT fit_base64, start_time, name FROM activities "
        "WHERE (source IS NULL OR source = 'watch') AND fit_base64 IS NOT NULL "
        "AND fit_base64 <> ''"), m_db);
    while (q.next()) {
        const QString key = q.value(1).toString() + QLatin1Char('|') + q.value(2).toString();
        if (done.contains(key))
            continue;
        const QByteArray fit = QByteArray::fromBase64(q.value(0).toString().toLatin1());
        if (fit.isEmpty())
            continue;
        fits.append(fit);
        done << key;
    }
    if (fits.isEmpty()) {
        emit exportFinished(0, 0);
        return;
    }
    settings.setValue(QStringLiteral("garmin/exportedKeys"), done);
    setLoading(true);
    m_exportPending = fits.size();
    m_exportUploaded = 0;
    m_exportFailed = 0;
    for (const QByteArray &fit : fits)
        uploadToGarmin(fit, /*isFit=*/true);
}

void ActivityService::exportActivitiesToGarmin(const QVariantList &activities)
{
    QSettings settings;
    QStringList done = settings.value(QStringLiteral("garmin/exportedKeys")).toStringList();
    struct Item { QByteArray data; bool isFit; };
    QList<Item> items;
    for (const QVariant &v : activities) {
        const QVariantMap a = v.toMap();
        const QString key = a.value(QStringLiteral("startTime")).toString()
                            + QLatin1Char('|') + a.value(QStringLiteral("name")).toString();
        if (done.contains(key))
            continue;
        const QByteArray fit =
            QByteArray::fromBase64(a.value(QStringLiteral("fitBase64")).toString().toLatin1());
        const QString gpx = a.value(QStringLiteral("gpxText")).toString();
        if (!fit.isEmpty())
            items.append({fit, true});
        else if (!gpx.isEmpty())
            items.append({gpx.toUtf8(), false});
        else
            continue;
        done << key;
    }
    if (items.isEmpty()) {
        emit exportFinished(0, 0);
        return;
    }
    settings.setValue(QStringLiteral("garmin/exportedKeys"), done);
    setLoading(true);
    m_exportPending = items.size();
    m_exportUploaded = 0;
    m_exportFailed = 0;
    for (const Item &it : items)
        uploadToGarmin(it.data, it.isFit);
}

void ActivityService::uploadFileToIntervals(int idx, const QString &device, const QByteArray &data,
                                            const QString &contentType, const QString &filename,
                                            const QString &athlete, const QString &key,
                                            const QString &setType)
{
    QHttpMultiPart *multiPart = new QHttpMultiPart(QHttpMultiPart::FormDataType);
    QHttpPart filePart;
    filePart.setHeader(QNetworkRequest::ContentTypeHeader, contentType);
    filePart.setHeader(QNetworkRequest::ContentDispositionHeader,
                       QStringLiteral("form-data; name=\"file\"; filename=\"%1\"").arg(filename));
    filePart.setBody(data);
    multiPart->append(filePart);

    QNetworkRequest req(QUrl(
        QStringLiteral("https://intervals.icu/api/v1/athlete/%1/activities").arg(athlete)));
    const QByteArray basic = QByteArrayLiteral("API_KEY:") + key.toUtf8();
    req.setRawHeader("Authorization", "Basic " + basic.toBase64());
    req.setRawHeader("User-Agent",
                     "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Sommet/1.0");

    QNetworkReply *reply = m_network.post(req, multiPart);
    multiPart->setParent(reply);
    connect(reply, &QNetworkReply::finished, this, [this, reply, idx, device, setType, basic]() {
        reply->deleteLater();
        const int status =
            reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const bool ok = reply->error() == QNetworkReply::NoError
                        && (status == 200 || status == 201);
        if (ok && !setType.isEmpty()) {
            // Give the new activity its sport. The reply names it either at the top level or in
            // an "activities" list (one file can hold several); best effort - a failure here
            // leaves the upload as intervals.icu typed it.
            const QJsonObject o = QJsonDocument::fromJson(reply->readAll()).object();
            QStringList ids;
            if (o.value(QStringLiteral("id")).isString())
                ids << o.value(QStringLiteral("id")).toString();
            for (const QJsonValue &v : o.value(QStringLiteral("activities")).toArray())
                if (v.toObject().value(QStringLiteral("id")).isString())
                    ids << v.toObject().value(QStringLiteral("id")).toString();
            ids.removeDuplicates();
            for (const QString &id : std::as_const(ids)) {
                QNetworkRequest put(QUrl(QStringLiteral("https://intervals.icu/api/v1/activity/%1").arg(id)));
                put.setRawHeader("Authorization", "Basic " + basic.toBase64());
                put.setRawHeader("User-Agent", "Mozilla/5.0 (X11; Linux x86_64) Sommet/1.0");
                put.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
                QNetworkReply *r = m_network.put(
                    put, QJsonDocument(QJsonObject{{QStringLiteral("type"), setType}}).toJson());
                connect(r, &QNetworkReply::finished, r, &QNetworkReply::deleteLater);
            }
        }
        if (ok) {
            ++m_exportUploaded;
            if (idx >= 0 && m_db.isOpen()) {
                QSqlQuery up(m_db);
                up.prepare(QStringLiteral(
                    "UPDATE activities SET exported = 1 WHERE idx = ? AND COALESCE(device, '') = ?"));
                up.addBindValue(idx);
                up.addBindValue(device);
                up.exec();
            }
        } else {
            ++m_exportFailed;
            // A per-file upload (idx<0) surfaces the reason; the bulk path already aggregates.
            if (idx < 0)
                emit exportError(status == 409
                    ? tr("intervals.icu already has this activity (duplicate).")
                    : backendErrorText(reply));
        }
        if (--m_exportPending <= 0) {
            setLoading(false);
            emit exportFinished(m_exportUploaded, m_exportFailed);
        }
    });
}

// ============================================================================================
// Sommet Sync (#SYNC-2): two-way sync of the local activities against the user's own self-hosted
// endpoint (sync-server/sync.php), so the same history appears on every device they point at it.
// Pull-then-push, last-writer-wins by updated_at, tombstones carried by uid. Metadata rides in the
// JSON records; each GPS track rides as a per-uid GPX blob (fetched/pushed one at a time). Mirrors
// the intervals.icu path (direct QNetworkAccessManager HTTP), but the store is the user's own.
// ============================================================================================

QString ActivityService::sommetUid(const QString &device, const QString &startTime)
{
    // device | start-time truncated to the minute ("YYYY-MM-DDTHH:MM"): stable for the same move
    // on any device (same watch => same device+start; same import => same connector+start).
    QString minute = startTime;
    if (minute.size() > 16)
        minute = minute.left(16);
    return device + QLatin1Char('|') + minute;
}

bool ActivityService::sommetSyncConfigured() const
{
    const QSettings s;
    return !s.value(QStringLiteral("connections/sommet_sync/url")).toString().isEmpty()
        && !s.value(QStringLiteral("connections/sommet_sync/token")).toString().isEmpty();
}

QString ActivityService::sommetSyncUrl() const
{
    return QSettings().value(QStringLiteral("connections/sommet_sync/url")).toString();
}

void ActivityService::setSommetSync(const QString &url, const QString &token)
{
    if (m_sommetBusy) {
        m_syncCfgPending = true;
        m_pendingSyncUrl = url;
        m_pendingSyncToken = token;
        return;                                    // applied by sommetSyncEnded()
    }
    QSettings s;
    const QString oldUrl = s.value(QStringLiteral("connections/sommet_sync/url")).toString();
    const QString oldToken = s.value(QStringLiteral("connections/sommet_sync/token")).toString();
    if (serverKey(oldUrl) != serverKey(url)) {   // another server, not a new token for this one
        if (!m_db.isOpen())
            openDatabase();
        prepareServerMove(oldUrl, oldToken, url);
    }
    s.setValue(QStringLiteral("connections/sommet_sync/url"), url.trimmed());
    s.setValue(QStringLiteral("connections/sommet_sync/token"), token.trimmed());
    emit sommetSyncConfiguredChanged();
}

QString ActivityService::serverKey(const QString &url)
{
    QString k = url.trimmed();
    while (k.endsWith(QLatin1Char('/')))
        k.chop(1);
    return k;
}

void ActivityService::prepareServerMove(const QString &oldUrl, const QString &oldToken,
                                        const QString &newUrl)
{
    QSettings s;
    if (rescuePending()) {
        // A copy from a first server is still going on: it stays as it is (the light library
        // trims nothing meanwhile, so nothing is left only on the server in between), unless
        // this goes back to that first server, which still holds everything.
        if (serverKey(s.value(QStringLiteral("connections/sommet_sync/previous/url")).toString())
                == serverKey(newUrl)) {
            QSqlQuery(QStringLiteral("DELETE FROM sommet_rescue"), m_db);
            s.remove(QStringLiteral("connections/sommet_sync/previous"));
        }
    } else if (!serverKey(oldUrl).isEmpty() && m_db.isOpen()) {
        // What the light library left only on the old server: Tracks (intervals.icu imports only
        // while intervals.icu is connected, which then still has them; as on Android) and the
        // original FITs dropped here once the NAS had them.
        const bool intervals =
            !s.value(QStringLiteral("connections/intervals_icu/athleteId")).toString().isEmpty()
            && !s.value(QStringLiteral("connections/intervals_icu/apiKey")).toString().isEmpty();
        QSqlQuery q(m_db);
        q.exec(QStringLiteral(
            "INSERT OR IGNORE INTO sommet_rescue (uid, fmt) "
            "SELECT COALESCE(device,'') || '|' || substr(start_time,1,16), 'gpx' FROM activities "
            "WHERE track_remote = 1 AND COALESCE(gpx_text,'') = '' "
            "  AND NOT (%1 AND COALESCE(source,'') = 'intervals' AND COALESCE(external_id,'') <> '')")
            .arg(intervals ? QStringLiteral("1") : QStringLiteral("0")));
        q.exec(QStringLiteral(
            "INSERT OR IGNORE INTO sommet_rescue (uid, fmt) "
            "SELECT COALESCE(a.device,'') || '|' || substr(a.start_time,1,16), 'fit' FROM activities a "
            "WHERE COALESCE(a.fit_base64,'') = '' "
            "  AND (COALESCE(a.device,'') || '|' || substr(a.start_time,1,16)) IN (SELECT uid FROM sommet_fit_pushed)"));
        if (rescuePending()) {
            s.setValue(QStringLiteral("connections/sommet_sync/previous/url"), oldUrl.trimmed());
            s.setValue(QStringLiteral("connections/sommet_sync/previous/token"), oldToken.trimmed());
        }
    }
    // Everything this install remembers about what the server holds was about the old one.
    s.remove(QStringLiteral("connections/sommet_sync/lastPull"));
    s.remove(QStringLiteral("connections/sommet_sync/blobsPushed"));
    s.remove(QStringLiteral("connections/sommet_sync/gearLastPull"));
    s.remove(QStringLiteral("connections/sommet_sync/reminderLastPull"));
    if (m_db.isOpen()) {
        QSqlQuery(QStringLiteral("DELETE FROM sommet_ledger"), m_db);
        QSqlQuery(QStringLiteral("DELETE FROM sommet_fit_pushed"), m_db);
        QSqlQuery(QStringLiteral("DELETE FROM sommet_deleted_sent"), m_db);
    }
    qInfo().noquote() << "[sync] another Sommet Sync server: everything is sent to it again;"
                      << sommetRescueLeft() << "older activities to copy from the previous one";
    emit sommetRescueChanged();
}

bool ActivityService::rescuePending() const
{
    if (!m_db.isOpen())
        return false;
    QSqlQuery q(QStringLiteral("SELECT 1 FROM sommet_rescue LIMIT 1"), m_db);
    return q.next();
}

int ActivityService::sommetRescueLeft() const
{
    if (!m_db.isOpen())
        return 0;
    QSqlQuery q(QStringLiteral("SELECT COUNT(DISTINCT uid) FROM sommet_rescue"), m_db);
    return q.next() ? q.value(0).toInt() : 0;
}

QString ActivityService::sommetRescueServer() const
{
    return rescuePending()
        ? QSettings().value(QStringLiteral("connections/sommet_sync/previous/url")).toString()
        : QString();
}

void ActivityService::forgetPreviousServer()
{
    if (!m_db.isOpen())
        return;
    m_rescueQueue.clear();
    QSqlQuery(QStringLiteral(
        "UPDATE activities SET track_remote = NULL "
        "WHERE COALESCE(gpx_text,'') = '' AND (COALESCE(device,'') || '|' || substr(start_time,1,16)) "
        "  IN (SELECT uid FROM sommet_rescue WHERE fmt = 'gpx')"), m_db);
    QSqlQuery(QStringLiteral("DELETE FROM sommet_rescue"), m_db);
    QSettings().remove(QStringLiteral("connections/sommet_sync/previous"));
    qInfo().noquote() << "[sync] the previous server is forgotten; what was only there stays there";
    dbLoadAll();
    emit activitiesChanged();
    emit sommetRescueChanged();
}

void ActivityService::finishRescueIfDone()
{
    if (rescuePending())
        return;
    QSettings s;
    if (s.contains(QStringLiteral("connections/sommet_sync/previous/url"))) {
        s.remove(QStringLiteral("connections/sommet_sync/previous"));   // its token goes too
        qInfo().noquote() << "[sync] every older activity is copied from the previous server";
    }
    emit sommetRescueChanged();
}

// One item at a time from the previous server: a Track or a FIT that is good is kept here as an
// ordinary one (no longer "on the server only"), so the push that follows sends it to the new
// server; a 404 means that server has none; anything else stops the copy until the next sync.
void ActivityService::sommetRescueNext()
{
    if (m_rescueQueue.isEmpty()) {
        finishRescueIfDone();
        setSommetProgress(QStringLiteral("moves"), 0, 0);
        sommetPull();
        return;
    }
    const auto item = m_rescueQueue.takeFirst();
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/previous/url")).toString());
    QUrlQuery qq;
    qq.addQueryItem(QStringLiteral("blob"), QStringLiteral("1"));
    qq.addQueryItem(QStringLiteral("uid"), item.first);
    qq.addQueryItem(QStringLiteral("fmt"), item.second);
    u.setQuery(qq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token",
                     s.value(QStringLiteral("connections/sommet_sync/previous/token")).toString().toUtf8());
    req.setTransferTimeout(60000);
    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, item]() {
        reply->deleteLater();
        const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const QByteArray raw = reply->error() == QNetworkReply::NoError ? reply->readAll() : QByteArray();
        bool done = status == 404;                         // that server has none
        if (status == 200 && item.second == QLatin1String("gpx") && raw.contains("<trkpt")) {
            const QString gpx = QString::fromUtf8(raw);
            const QJsonArray track =
                QJsonArray::fromVariantList(parseGpx(gpx).value(QStringLiteral("track")).toList());
            QSqlQuery up(m_db);
            up.prepare(QStringLiteral(
                "UPDATE activities SET gpx_text = ?, track_json = ?, track_remote = NULL, "
                "track_cached_at = NULL "
                "WHERE COALESCE(device,'') || '|' || substr(start_time,1,16) = ?"));
            up.addBindValue(gpx);
            up.addBindValue(QString::fromUtf8(QJsonDocument(track).toJson(QJsonDocument::Compact)));
            up.addBindValue(item.first);
            done = up.exec();
        } else if (status == 200 && item.second == QLatin1String("fit") && raw.size() > 12
                   && raw.mid(8, 4) == QByteArrayLiteral(".FIT")) {
            QSqlQuery up(m_db);
            up.prepare(QStringLiteral(
                "UPDATE activities SET fit_base64 = ? "
                "WHERE COALESCE(device,'') || '|' || substr(start_time,1,16) = ?"));
            up.addBindValue(QString::fromLatin1(raw.toBase64()));
            up.addBindValue(item.first);
            done = up.exec();
        } else if (status == 200) {
            done = true;                                   // nothing usable there either
        }
        if (done && item.second == QLatin1String("gpx") && !(status == 200 && raw.contains("<trkpt"))) {
            // No server has this Track: stop showing it as one kept on a server.
            QSqlQuery none(m_db);
            none.prepare(QStringLiteral(
                "UPDATE activities SET track_remote = NULL WHERE COALESCE(gpx_text,'') = '' "
                "AND COALESCE(device,'') || '|' || substr(start_time,1,16) = ?"));
            none.addBindValue(item.first);
            none.exec();
        }
        if (!done) {
            // The previous server is down or refused: the rest waits for the next sync.
            qInfo().noquote() << "[sync] previous server didn't answer (HTTP" << status
                              << "): the copy goes on at the next sync";
            m_rescueQueue.clear();
            emit sommetRescueChanged();
            setSommetProgress(QStringLiteral("moves"), 0, 0);
            sommetPull();
            return;
        }
        QSqlQuery del(m_db);
        del.prepare(QStringLiteral("DELETE FROM sommet_rescue WHERE uid = ? AND fmt = ?"));
        del.addBindValue(item.first);
        del.addBindValue(item.second);
        del.exec();
        setSommetProgress(QStringLiteral("rescue"), m_syncDone + 1, m_syncTotal);
        emit sommetRescueChanged();
        sommetRescueNext();
    });
}

// sync/11: the server rotated its token and still took the old one; save the new one it sent,
// so a rotation reaches this install without pasting. Only when the request used the saved token.
void ActivityService::adoptSommetToken(QNetworkReply *reply, const QString &usedToken)
{
    const QString next = QString::fromUtf8(reply->rawHeader("X-Sommet-Token-New")).trimmed();
    if (next.isEmpty() || next == usedToken)
        return;
    QSettings s;
    if (s.value(QStringLiteral("connections/sommet_sync/token")).toString() != usedToken)
        return;
    s.setValue(QStringLiteral("connections/sommet_sync/token"), next);
    emit sommetSyncConfiguredChanged();
}

void ActivityService::sommetSyncTest(const QString &url, const QString &token)
{
    if (url.trimmed().isEmpty() || token.trimmed().isEmpty()) {
        emit sommetSyncTestResult(false, tr("Enter both the server address and the token."));
        return;
    }
    QUrl u(url.trimmed());
    QUrlQuery q;
    q.addQueryItem(QStringLiteral("c"), QStringLiteral("activities"));
    q.addQueryItem(QStringLiteral("since"), QStringLiteral("0"));
    u.setQuery(q);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token", token.trimmed().toUtf8());
    QNetworkReply *reply = m_network.get(req);
    const QString used = token.trimmed();
    connect(reply, &QNetworkReply::finished, this, [this, reply, used]() {
        reply->deleteLater();
        const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        if (reply->error() == QNetworkReply::NoError && status == 200) {
            adoptSommetToken(reply, used);
            emit sommetSyncTestResult(true, tr("Connected."));
        }
        else if (status == 401)
            emit sommetSyncTestResult(false, tr("The token was rejected."));
        else
            emit sommetSyncTestResult(false, backendErrorText(reply).isEmpty()
                ? tr("Couldn't reach the server (HTTP %1).").arg(status)
                : backendErrorText(reply));
    });
}

void ActivityService::sommetSyncNow()
{
    if (!sommetSyncConfigured() || m_sommetBusy)
        return;
    if (!m_db.isOpen())
        openDatabase();
    m_sommetBusy = true;
    m_sommetPulled = 0;
    m_sommetPushed = 0;
    m_syncFirst = QSettings().value(QStringLiteral("connections/sommet_sync/lastPull")).toLongLong() == 0;
    // sync/14: first copy back from the previous server what is still only there.
    m_rescueQueue.clear();
    if (rescuePending()) {
        QSqlQuery rq(QStringLiteral("SELECT uid, fmt FROM sommet_rescue ORDER BY uid, fmt"), m_db);
        while (rq.next())
            m_rescueQueue.append({rq.value(0).toString(), rq.value(1).toString()});
    }
    if (!m_rescueQueue.isEmpty()) {
        setSommetProgress(QStringLiteral("rescue"), 0, int(m_rescueQueue.size()));
        sommetRescueNext();
        return;
    }
    setSommetProgress(QStringLiteral("moves"), 0, 0);
    sommetPull();
}

void ActivityService::sommetPull()
{
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
    const QString token = s.value(QStringLiteral("connections/sommet_sync/token")).toString();
    const qint64 since = s.value(QStringLiteral("connections/sommet_sync/lastPull")).toLongLong();
    QUrlQuery q;
    q.addQueryItem(QStringLiteral("c"), QStringLiteral("activities"));
    q.addQueryItem(QStringLiteral("since"), QString::number(since));
    u.setQuery(q);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token", token.toUtf8());
    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, token]() {
        reply->deleteLater();
        if (reply->error() != QNetworkReply::NoError) {
            sommetSyncEnded();
            emit sommetSyncError(backendErrorText(reply));
            return;
        }
        adoptSommetToken(reply, token);
        const QJsonObject root = QJsonDocument::fromJson(reply->readAll()).object();

        // 1) apply remote tombstones first, so an upsert can't resurrect a just-deleted move.
        const QJsonArray deleted = root.value(QStringLiteral("deleted")).toArray();
        for (const auto &d : deleted) {
            const QString uid = d.toString();
            if (uid.isEmpty() || m_sommetTombstones.contains(uid))
                continue;
            m_sommetTombstones.insert(uid);
            QSqlQuery su(m_db);
            su.prepare(QStringLiteral("INSERT OR IGNORE INTO sommet_deleted (uid) VALUES (?)"));
            su.addBindValue(uid);
            su.exec();
            QSqlQuery ss(m_db);   // came from the NAS: nothing to send back
            ss.prepare(QStringLiteral("INSERT OR IGNORE INTO sommet_deleted_sent (uid) VALUES (?)"));
            ss.addBindValue(uid);
            ss.exec();
            const int bar = uid.indexOf(QLatin1Char('|'));
            if (bar > 0) {
                QSqlQuery del(m_db);
                del.prepare(QStringLiteral(
                    "DELETE FROM activities WHERE device = ? AND substr(start_time,1,16) = ?"));
                del.addBindValue(uid.left(bar));
                del.addBindValue(uid.mid(bar + 1));
                del.exec();
            }
        }

        // 2) upsert remote records (LWW), queueing GPX blob fetches for tracks we don't have,
        // 200 at a time (sommetApplyNextChunk). 3) and 4) follow there.
        m_sommetPending = root.value(QStringLiteral("records")).toArray();
        m_sommetPendingIdx = 0;
        m_sommetPendingNow = root.value(QStringLiteral("now")).toInteger();
        setSommetProgress(QStringLiteral("moves"), 0, int(m_sommetPending.size()));
        sommetApplyNextChunk();
    });
}

// sync/12: one transaction per 200 records, then back to the event loop, so the window keeps
// drawing during a first sync. One commit per record froze a new Windows install for minutes.
void ActivityService::sommetApplyNextChunk()
{
    const int n = int(m_sommetPending.size());
    const int end = qMin(n, m_sommetPendingIdx + 200);
    const bool batched = m_db.transaction();
    for (; m_sommetPendingIdx < end; ++m_sommetPendingIdx) {
        if (sommetUpsertRecord(m_sommetPending.at(m_sommetPendingIdx).toObject()))
            m_sommetPulled++;
    }
    if (batched)
        m_db.commit();
    setSommetProgress(QStringLiteral("moves"), m_sommetPendingIdx, n);
    if (m_sommetPendingIdx < n) {
        QTimer::singleShot(0, this, &ActivityService::sommetApplyNextChunk);
        return;
    }
    m_sommetPending = QJsonArray();

    // 3) advance the incremental cursor to the server's clock.
    if (m_sommetPendingNow > 0)
        QSettings().setValue(QStringLiteral("connections/sommet_sync/lastPull"), m_sommetPendingNow);

    // 4) drain blob fetches, then push.
    m_syncBlobTotal = int(m_sommetBlobQueue.size());
    if (m_syncBlobTotal > 0)
        setSommetProgress(QStringLiteral("tracks"), 0, m_syncBlobTotal);
    sommetFetchNextBlob();
}

void ActivityService::setSommetProgress(const QString &stage, int done, int total)
{
    if (stage == m_syncStage && done == m_syncDone && total == m_syncTotal)
        return;
    m_syncStage = stage;
    m_syncDone = done;
    m_syncTotal = total;
    emit sommetSyncProgressChanged();
}

void ActivityService::sommetSyncEnded()
{
    m_sommetBusy = false;
    m_syncFirst = false;
    setSommetProgress(QString(), 0, 0);
    if (m_syncCfgPending) {                        // a server change saved during this sync
        m_syncCfgPending = false;
        setSommetSync(m_pendingSyncUrl, m_pendingSyncToken);
        m_pendingSyncUrl.clear();
        m_pendingSyncToken.clear();
    }
}

bool ActivityService::sommetUpsertRecord(const QJsonObject &rec)
{
    const QString device = rec.value(QStringLiteral("device")).toString();
    const QString start = rec.value(QStringLiteral("start_time")).toString();
    if (start.isEmpty())
        return false;
    const QString wireUid = rec.value(QStringLiteral("uid")).toString();
    const QString uid = wireUid.isEmpty() ? sommetUid(device, start) : wireUid;
    if (m_sommetTombstones.contains(uid))
        return false;
    const qint64 remoteUpdated = rec.value(QStringLiteral("updated_at")).toInteger();
    const QString minute = (start.size() > 16) ? start.left(16) : start;
    const bool hasTrack = rec.value(QStringLiteral("has_track")).toBool();

    bool have = false;
    int existingIdx = 0;
    qint64 localUpdated = 0;
    QString localGpx;
    bool localPoints = false;   // holds its track as points (an intervals.icu import, sync/10)
    {
        QSqlQuery sel(m_db);
        sel.prepare(QStringLiteral(
            "SELECT idx, updated_at, gpx_text, (length(COALESCE(track_json,'')) > 20) FROM activities "
            "WHERE device = ? AND substr(start_time,1,16) = ?"));
        sel.addBindValue(device);
        sel.addBindValue(minute);
        if (sel.exec() && sel.next()) {
            have = true;
            existingIdx = sel.value(0).toInt();
            localUpdated = sel.value(1).toLongLong();
            localGpx = sel.value(2).toString();
            localPoints = sel.value(3).toBool();
        }
    }

    const QString src = rec.value(QStringLiteral("source")).toString();
    const QVariant extId = rec.value(QStringLiteral("external_id")).toString().isEmpty()
        ? QVariant() : rec.value(QStringLiteral("external_id")).toString();
    const QVariant ruleJson = rec.value(QStringLiteral("rule_outputs_json")).toString().isEmpty()
        ? QVariant() : rec.value(QStringLiteral("rule_outputs_json")).toString();
    // UTC start for rows whose start_time has no zone (see samemove.h); absent = unknown.
    const qint64 utcIn = rec.value(QStringLiteral("start_utc")).toInteger();
    const QVariant remoteUtc = utcIn > 0 ? QVariant(utcIn) : QVariant();
    // Moving time (sync/06); absent = unknown, and a known local value is never cleared.
    const qint64 movingIn = rec.value(QStringLiteral("moving_s")).toInteger();
    const QVariant remoteMoving = movingIn > 0 ? QVariant(movingIn) : QVariant();

    // sync/08: a newer track version (a "Split here" on another device) replaces the track and the
    // FIT we hold: fetch the GPX again, and drop our FIT so the Charts read the NAS's new one.
    const qint64 remoteRev = rec.value(QStringLiteral("track_rev")).toInteger();
    if (have && hasTrack && remoteRev > 0) {
        qint64 localRev = 0;
        QSqlQuery rv(m_db);
        rv.prepare(QStringLiteral("SELECT rev FROM sommet_track_rev WHERE uid = ?"));
        rv.addBindValue(uid);
        if (rv.exec() && rv.next())
            localRev = rv.value(0).toLongLong();
        if (remoteRev > localRev) {
            if (!m_sommetBlobQueue.contains(uid))
                m_sommetBlobQueue.append(uid);
            m_sommetPendingRev.insert(uid, remoteRev);
            QSqlQuery dropFit(m_db);
            dropFit.prepare(QStringLiteral(
                "UPDATE activities SET fit_base64 = NULL WHERE idx = ? AND COALESCE(device, '') = ?"));
            dropFit.addBindValue(existingIdx);
            dropFit.addBindValue(device);
            dropFit.exec();
            QSqlQuery fp(m_db);
            fp.prepare(QStringLiteral("DELETE FROM sommet_fit_pushed WHERE uid = ?"));
            fp.addBindValue(uid);
            fp.exec();
            const QString key = QString::number(existingIdx) + QLatin1Char('|') + device;
            m_streamsCache.remove(key);
            m_streamsOrder.removeAll(key);
        }
    }

    if (have && localUpdated == remoteUpdated)
        sommetMarkSent(uid, remoteUpdated);   // same version on both sides: nothing to push
    if (have && localUpdated >= remoteUpdated) {
        // Nothing newer to write, but we might still be missing this move's track.
        if (hasTrack && localGpx.isEmpty() && !localPoints)
            queueOrDeferBlob(uid);
        return false;
    }

    if (have) {
        // Update metadata only - never clobber a track we already hold (activities are immutable;
        // a newer track, if any, arrives via the blob fetch below).
        QSqlQuery up(m_db);
        up.prepare(QStringLiteral(
            "UPDATE activities SET name=?, duration_s=?, distance_m=?, ascent_m=?, energy_kcal=?, "
            "sport_type_raw=?, source=?, external_id=?, rule_outputs_json=?, updated_at=?, "
            "start_utc=COALESCE(?, start_utc), moving_s=COALESCE(?, moving_s) "
            "WHERE idx=? AND COALESCE(device, '')=?"));
        up.addBindValue(rec.value(QStringLiteral("name")).toString());
        up.addBindValue(rec.value(QStringLiteral("duration_s")).toInteger());
        up.addBindValue(rec.value(QStringLiteral("distance_m")).toDouble());
        up.addBindValue(rec.value(QStringLiteral("ascent_m")).toDouble());
        up.addBindValue(rec.value(QStringLiteral("energy_kcal")).toInteger());
        up.addBindValue(rec.value(QStringLiteral("sport_type_raw")).toInteger());
        up.addBindValue(src.isEmpty() ? QVariant() : src);
        up.addBindValue(extId);
        up.addBindValue(ruleJson);
        up.addBindValue(remoteUpdated);
        up.addBindValue(remoteUtc);
        up.addBindValue(remoteMoving);
        up.addBindValue(existingIdx);
        up.addBindValue(device);   // a move is (idx, device): idx alone hit other moves (sync/07)
        up.exec();
    } else {
        // New row. Preserve a watch move's real (idx, device) so a later local read of the same
        // watch merges onto it; give a foreign move a fresh negative idx.
        int useIdx;
        if ((src.isEmpty() || src == QStringLiteral("watch"))
                && rec.value(QStringLiteral("idx")).toInt() > 0) {
            useIdx = rec.value(QStringLiteral("idx")).toInt();
        } else {
            QSqlQuery mn(QStringLiteral("SELECT MIN(idx) FROM activities"), m_db);
            int mi = 0;
            if (mn.next())
                mi = mn.value(0).toInt();
            useIdx = (mi < 0 ? mi : 0) - 1;
        }
        QSqlQuery up(m_db);
        up.prepare(QStringLiteral(
            "INSERT OR REPLACE INTO activities "
            "(idx, device, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
            " start_time, track_json, gpx_text, fit_base64, rule_outputs_json, source, external_id, "
            " updated_at, start_utc, moving_s) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"));
        up.addBindValue(useIdx);
        up.addBindValue(device);
        up.addBindValue(rec.value(QStringLiteral("name")).toString());
        up.addBindValue(rec.value(QStringLiteral("duration_s")).toInteger());
        up.addBindValue(rec.value(QStringLiteral("distance_m")).toDouble());
        up.addBindValue(rec.value(QStringLiteral("ascent_m")).toDouble());
        up.addBindValue(rec.value(QStringLiteral("energy_kcal")).toInteger());
        up.addBindValue(rec.value(QStringLiteral("sport_type_raw")).toInteger());
        up.addBindValue(start);
        up.addBindValue(QString());   // track_json - filled by the blob fetch
        up.addBindValue(QString());   // gpx_text
        up.addBindValue(QString());   // fit_base64
        up.addBindValue(ruleJson);
        up.addBindValue(src.isEmpty() ? QVariant() : src);
        up.addBindValue(extId);
        up.addBindValue(remoteUpdated);
        up.addBindValue(remoteUtc);
        up.addBindValue(remoteMoving);
        up.exec();
    }

    sommetMarkSent(uid, remoteUpdated);       // written from the NAS: it already has this version
    if (hasTrack && localGpx.isEmpty() && !localPoints)
        queueOrDeferBlob(uid);
    return true;
}

// A pulled move's Track: fetched now, or - light library, older than 90 days - left on the NAS
// and marked so the list still shows a map and fetches it when the move is opened (sync/13).
void ActivityService::queueOrDeferBlob(const QString &uid)
{
    const int bar = uid.indexOf(QLatin1Char('|'));
    if (keepRecentOnly() && bar > 0 && uid.mid(bar + 1) < lightCutoffMinute()) {
        QSqlQuery m(m_db);
        m.prepare(QStringLiteral("UPDATE activities SET track_remote = 1 "
                                 "WHERE COALESCE(device,'') = ? AND substr(start_time,1,16) = ?"));
        m.addBindValue(uid.left(bar));
        m.addBindValue(uid.mid(bar + 1));
        m.exec();
        if (!m_sommetFetchedNow.contains(uid))
            m_sommetFetchedNow.append(uid);       // the NAS holds it: recorded like a fetched one
        return;
    }
    if (!m_sommetBlobQueue.contains(uid))
        m_sommetBlobQueue.append(uid);
}

void ActivityService::sommetMarkSent(const QString &uid, qint64 updatedAt)
{
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral("INSERT OR REPLACE INTO sommet_ledger (uid, sent_updated_at) VALUES (?, ?)"));
    q.addBindValue(uid);
    q.addBindValue(updatedAt);
    q.exec();
}

void ActivityService::sommetFetchNextBlob()
{
    if (m_sommetBlobQueue.isEmpty()) {
        if (!m_sommetFetchedNow.isEmpty()) {   // one settings write for the whole run
            QSettings st;
            QStringList pushed = st.value(QStringLiteral("connections/sommet_sync/blobsPushed")).toStringList();
            pushed += m_sommetFetchedNow;
            pushed.removeDuplicates();
            st.setValue(QStringLiteral("connections/sommet_sync/blobsPushed"), pushed);
            m_sommetFetchedNow.clear();
        }
        if (m_sommetPulled > 0) {
            dropIndoorImportTracks(m_db);   // a pulled Zwift track stays off this one too
            dbLoadAll();
            emit activitiesChanged();
        }
        sommetPushAll();
        return;
    }
    const QString uid = m_sommetBlobQueue.takeFirst();
    if (m_syncBlobTotal > 0)
        setSommetProgress(QStringLiteral("tracks"),
                          m_syncBlobTotal - int(m_sommetBlobQueue.size()) - 1, m_syncBlobTotal);
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
    QUrlQuery qq;
    qq.addQueryItem(QStringLiteral("blob"), QStringLiteral("1"));
    qq.addQueryItem(QStringLiteral("uid"), uid);
    qq.addQueryItem(QStringLiteral("fmt"), QStringLiteral("gpx"));
    u.setQuery(qq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token",
                     s.value(QStringLiteral("connections/sommet_sync/token")).toString().toUtf8());
    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, uid]() {
        reply->deleteLater();
        if (reply->error() == QNetworkReply::NoError) {
            const QString gpx = QString::fromUtf8(reply->readAll());
            const int bar = uid.indexOf(QLatin1Char('|'));
            if (!gpx.isEmpty() && bar > 0) {
                const QVariantMap parsed = parseGpx(gpx);
                const QJsonDocument trackDoc(QJsonArray::fromVariantList(
                    parsed.value(QStringLiteral("track")).toList()));
                QSqlQuery up(m_db);
                up.prepare(QStringLiteral(
                    "UPDATE activities SET gpx_text=?, track_json=? "
                    "WHERE device=? AND substr(start_time,1,16)=?"));
                up.addBindValue(gpx);
                up.addBindValue(QString::fromUtf8(trackDoc.toJson(QJsonDocument::Compact)));
                up.addBindValue(uid.left(bar));
                up.addBindValue(uid.mid(bar + 1));
                const bool stored = up.exec();
                // sync/12: it came from the server, so it is already there - don't send it back.
                if (stored)
                    m_sommetFetchedNow.append(uid);
                if (stored && m_sommetPendingRev.contains(uid)) {
                    QSqlQuery tr(m_db);
                    tr.prepare(QStringLiteral(
                        "INSERT OR REPLACE INTO sommet_track_rev (uid, rev) VALUES (?, ?)"));
                    tr.addBindValue(uid);
                    tr.addBindValue(m_sommetPendingRev.value(uid));
                    tr.exec();
                }
            }
        }
        m_sommetPendingRev.remove(uid);
        sommetFetchNextBlob();
    });
}

void ActivityService::sommetPushAll()
{
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
    QUrlQuery cq;
    cq.addQueryItem(QStringLiteral("c"), QStringLiteral("activities"));
    u.setQuery(cq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token",
                     s.value(QStringLiteral("connections/sommet_sync/token")).toString().toUtf8());
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));

    const QStringList pushedList = s.value(QStringLiteral("connections/sommet_sync/blobsPushed"))
                                      .toStringList();
    const QSet<QString> pushedSet(pushedList.begin(), pushedList.end());

    QHash<QString, qint64> ledger;      // #SYNC-8: the version the NAS already holds
    {
        QSqlQuery lq(QStringLiteral("SELECT uid, sent_updated_at FROM sommet_ledger"), m_db);
        while (lq.next())
            ledger.insert(lq.value(0).toString(), lq.value(1).toLongLong());
    }
    QJsonArray records;
    m_sommetPushQueue.clear();
    m_sommetFitPushQueue.clear();
    QSet<QString> fitPushed;
    {
        QSqlQuery fp(QStringLiteral("SELECT uid FROM sommet_fit_pushed"), m_db);
        while (fp.next())
            fitPushed.insert(fp.value(0).toString());
    }
    QHash<QString, qint64> trackRevs;   // sync/08
    {
        QSqlQuery tr(QStringLiteral("SELECT uid, rev FROM sommet_track_rev"), m_db);
        while (tr.next())
            trackRevs.insert(tr.value(0).toString(), tr.value(1).toLongLong());
    }
    QSqlQuery q(QStringLiteral(
        "SELECT idx, device, name, duration_s, distance_m, ascent_m, energy_kcal, sport_type_raw, "
        "start_time, source, external_id, rule_outputs_json, updated_at, "
        "(gpx_text IS NOT NULL AND gpx_text <> ''), "
        "COALESCE(start_utc, 0), (fit_base64 IS NOT NULL AND fit_base64 <> ''), "
        "COALESCE(moving_s, 0), (length(track_json) > 20) FROM activities"),
        m_db);
    while (q.next()) {
        const QString device = q.value(1).toString();
        const QString start = q.value(8).toString();
        if (start.isEmpty())
            continue;
        const QString uid = sommetUid(device, start);
        if (m_sommetTombstones.contains(uid))
            continue;
        const qint64 updated = q.value(12).toLongLong();
        const bool hasGpx = q.value(13).toBool();
        const bool trackOnly = !hasGpx && q.value(17).toBool();   // sync/10: points only, sent as GPX
        if ((hasGpx || trackOnly) && !pushedSet.contains(uid))
            m_sommetPushQueue.append(uid);
        if (q.value(15).toBool() && !fitPushed.contains(uid))
            m_sommetFitPushQueue.append(uid);
        if (ledger.value(uid, -1) >= updated)
            continue;                                          // the NAS has this version
        QJsonObject rec;
        rec.insert(QStringLiteral("uid"), uid);
        rec.insert(QStringLiteral("idx"), q.value(0).toInt());
        rec.insert(QStringLiteral("device"), device);
        rec.insert(QStringLiteral("name"), q.value(2).toString());
        rec.insert(QStringLiteral("duration_s"), q.value(3).toInt());
        rec.insert(QStringLiteral("distance_m"), q.value(4).toDouble());
        rec.insert(QStringLiteral("ascent_m"), q.value(5).toDouble());
        rec.insert(QStringLiteral("energy_kcal"), q.value(6).toInt());
        rec.insert(QStringLiteral("sport_type_raw"), q.value(7).toInt());
        rec.insert(QStringLiteral("start_time"), start);
        const QString src = q.value(9).toString();
        rec.insert(QStringLiteral("source"), src.isEmpty() ? QStringLiteral("watch") : src);
        if (!q.value(10).toString().isEmpty())
            rec.insert(QStringLiteral("external_id"), q.value(10).toString());
        if (!q.value(11).toString().isEmpty())
            rec.insert(QStringLiteral("rule_outputs_json"), q.value(11).toString());
        rec.insert(QStringLiteral("updated_at"), QJsonValue(updated));
        if (q.value(14).toLongLong() > 0)
            rec.insert(QStringLiteral("start_utc"), QJsonValue(q.value(14).toLongLong()));
        if (q.value(16).toInt() > 0)
            rec.insert(QStringLiteral("moving_s"), q.value(16).toInt());
        rec.insert(QStringLiteral("has_track"), hasGpx || trackOnly);
        rec.insert(QStringLiteral("track_fmt"), QStringLiteral("gpx"));
        if (trackRevs.value(uid) > 0)
            rec.insert(QStringLiteral("track_rev"), QJsonValue(trackRevs.value(uid)));
        records.append(rec);
    }
    m_sommetPushed = records.size();

    QSet<QString> delSent;
    {
        QSqlQuery dq(QStringLiteral("SELECT uid FROM sommet_deleted_sent"), m_db);
        while (dq.next())
            delSent.insert(dq.value(0).toString());
    }
    QJsonArray dels;
    for (const QString &t : m_sommetTombstones)
        if (!delSent.contains(t))
            dels.append(t);                                    // #SYNC-11: each deletion once

    m_sommetPushRecords = records;
    m_sommetPushDels = dels;
    m_sommetPushRequest = req;
    sommetPushNextBatch();
}

// #SYNC-9: 200 records per request; each batch the server accepts goes into the ledger, so a sync
// cut short (sleep, Wi-Fi) carries on with what is left next time.
void ActivityService::sommetPushNextBatch()
{
    if (m_sommetPushRecords.isEmpty() && m_sommetPushDels.isEmpty()) {
        m_syncPushTotal = int(m_sommetPushQueue.size() + m_sommetFitPushQueue.size());
        setSommetProgress(m_syncPushTotal > 0 ? QStringLiteral("sending") : QString(), 0, m_syncPushTotal);
        sommetPushNextBlob();
        return;
    }
    QJsonArray batch;
    const int n = int(qMin<qsizetype>(200, m_sommetPushRecords.size()));
    for (int i = 0; i < n; ++i)
        batch.append(m_sommetPushRecords.at(i));
    const QJsonArray dels = m_sommetPushDels;   // all with the first batch (uids only, small)
    QJsonObject body;
    body.insert(QStringLiteral("records"), batch);
    body.insert(QStringLiteral("deleted"), dels);

    QNetworkReply *reply = m_network.post(m_sommetPushRequest,
                                          QJsonDocument(body).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, batch, dels, n]() {
        reply->deleteLater();
        if (reply->error() != QNetworkReply::NoError) {
            m_sommetPushRecords = QJsonArray();
            m_sommetPushDels = QJsonArray();
            sommetSyncEnded();
            emit sommetSyncError(backendErrorText(reply));
            return;
        }
        m_db.transaction();
        for (const auto &v : batch) {
            const QJsonObject r = v.toObject();
            sommetMarkSent(r.value(QStringLiteral("uid")).toString(),
                           r.value(QStringLiteral("updated_at")).toInteger());
        }
        for (const auto &d : dels) {
            QSqlQuery ss(m_db);
            ss.prepare(QStringLiteral("INSERT OR IGNORE INTO sommet_deleted_sent (uid) VALUES (?)"));
            ss.addBindValue(d.toString());
            ss.exec();
        }
        m_db.commit();
        for (int i = 0; i < n; ++i)
            m_sommetPushRecords.removeFirst();
        m_sommetPushDels = QJsonArray();
        sommetPushNextBatch();
    });
}

// sync/10 (2026-11-19): an intervals.icu import keeps its trace as track_json points only (the
// list endpoint has no file), so it was never sent to the NAS and the tablet showed no map for any
// of them. Positions (and altitude) as a GPX track, no times: enough for the map; the Charts come
// from the move's FIT.
static QString gpxFromTrackJson(const QString &trackJson)
{
    const QJsonArray pts = QJsonDocument::fromJson(trackJson.toUtf8()).array();
    if (pts.size() < 2)
        return QString();
    QString out;
    out.reserve(pts.size() * 64 + 300);
    out += QStringLiteral("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                          "<gpx version=\"1.1\" creator=\"Sommet\" xmlns=\"http://www.topografix.com/GPX/1/1\">\n"
                          "  <trk><trkseg>\n");
    for (const QJsonValue &v : pts) {
        const QJsonObject o = v.toObject();
        if (!o.contains(QStringLiteral("lat")) || !o.contains(QStringLiteral("lon")))
            continue;
        out += QStringLiteral("    <trkpt lat=\"%1\" lon=\"%2\">")
                   .arg(o.value(QStringLiteral("lat")).toDouble(), 0, 'f', 7)
                   .arg(o.value(QStringLiteral("lon")).toDouble(), 0, 'f', 7);
        if (o.contains(QStringLiteral("ele")))
            out += QStringLiteral("<ele>%1</ele>").arg(o.value(QStringLiteral("ele")).toDouble(), 0, 'f', 1);
        out += QStringLiteral("</trkpt>\n");
    }
    out += QStringLiteral("  </trkseg></trk>\n</gpx>\n");
    return out;
}

void ActivityService::sommetPushNextBlob()
{
    if (m_syncPushTotal > 0)
        setSommetProgress(QStringLiteral("sending"), m_syncPushTotal
            - int(m_sommetPushQueue.size() + m_sommetFitPushQueue.size()), m_syncPushTotal);
    if (m_sommetPushQueue.isEmpty()) {
        sommetPushNextFit();
        return;
    }
    const QString uid = m_sommetPushQueue.takeFirst();
    const int bar = uid.indexOf(QLatin1Char('|'));
    if (bar <= 0) {
        sommetPushNextBlob();
        return;
    }
    QString gpx;
    {
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral(
            "SELECT gpx_text, track_json FROM activities WHERE device=? AND substr(start_time,1,16)=?"));
        q.addBindValue(uid.left(bar));
        q.addBindValue(uid.mid(bar + 1));
        if (q.exec() && q.next()) {
            gpx = q.value(0).toString();
            if (gpx.isEmpty())
                gpx = gpxFromTrackJson(q.value(1).toString());   // sync/10
        }
    }
    if (gpx.isEmpty()) {
        sommetPushNextBlob();
        return;
    }
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
    QUrlQuery qq;
    qq.addQueryItem(QStringLiteral("blob"), QStringLiteral("1"));
    qq.addQueryItem(QStringLiteral("uid"), uid);
    qq.addQueryItem(QStringLiteral("fmt"), QStringLiteral("gpx"));
    u.setQuery(qq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token",
                     s.value(QStringLiteral("connections/sommet_sync/token")).toString().toUtf8());
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/octet-stream"));
    QNetworkReply *reply = m_network.post(req, gpx.toUtf8());
    connect(reply, &QNetworkReply::finished, this, [this, reply, uid]() {
        reply->deleteLater();
        if (reply->error() == QNetworkReply::NoError) {
            QSettings s;
            QStringList pushed =
                s.value(QStringLiteral("connections/sommet_sync/blobsPushed")).toStringList();
            if (!pushed.contains(uid)) {
                pushed.append(uid);
                s.setValue(QStringLiteral("connections/sommet_sync/blobsPushed"), pushed);
            }
        }
        sommetPushNextBlob();
    });
}

// Original FITs to the NAS, one per request (raw bytes, fmt=fit). A uid is recorded in
// sommet_fit_pushed only when the server answered {ok:true}, i.e. after it renamed the file in.
void ActivityService::sommetPushNextFit()
{
    if (m_syncPushTotal > 0)
        setSommetProgress(QStringLiteral("sending"),
                          m_syncPushTotal - int(m_sommetFitPushQueue.size()), m_syncPushTotal);
    if (m_sommetFitPushQueue.isEmpty()) {
        trimLocalOriginals();
        trimOldTracks();
        sommetSyncEnded();
        emit sommetSyncFinished(m_sommetPulled, m_sommetPushed);
        return;
    }
    const QString uid = m_sommetFitPushQueue.takeFirst();
    const int bar = uid.indexOf(QLatin1Char('|'));
    QByteArray fit;
    if (bar > 0) {
        QSqlQuery q(m_db);
        q.prepare(QStringLiteral(
            "SELECT fit_base64 FROM activities WHERE device=? AND substr(start_time,1,16)=?"));
        q.addBindValue(uid.left(bar));
        q.addBindValue(uid.mid(bar + 1));
        if (q.exec() && q.next())
            fit = QByteArray::fromBase64(q.value(0).toString().toLatin1());
    }
    if (fit.isEmpty()) {
        sommetPushNextFit();
        return;
    }
    const QSettings s;
    QUrl u(s.value(QStringLiteral("connections/sommet_sync/url")).toString());
    QUrlQuery qq;
    qq.addQueryItem(QStringLiteral("blob"), QStringLiteral("1"));
    qq.addQueryItem(QStringLiteral("uid"), uid);
    qq.addQueryItem(QStringLiteral("fmt"), QStringLiteral("fit"));
    u.setQuery(qq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token",
                     s.value(QStringLiteral("connections/sommet_sync/token")).toString().toUtf8());
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/octet-stream"));
    QNetworkReply *reply = m_network.post(req, fit);
    connect(reply, &QNetworkReply::finished, this, [this, reply, uid]() {
        reply->deleteLater();
        const bool ok = reply->error() == QNetworkReply::NoError
            && QJsonDocument::fromJson(reply->readAll()).object().value(QStringLiteral("ok")).toBool();
        if (ok) {
            QSqlQuery ins(m_db);
            ins.prepare(QStringLiteral("INSERT OR IGNORE INTO sommet_fit_pushed (uid) VALUES (?)"));
            ins.addBindValue(uid);
            ins.exec();
        } else {
            qWarning().noquote() << "[sommet] FIT push failed for one activity:" << reply->errorString();
        }
        sommetPushNextFit();
    });
}

void ActivityService::trimLocalOriginals()
{
    if (originalsLocation() != QStringLiteral("nas") || !m_db.isOpen() || rescuePending())
        return;
    // Recent moves keep their FIT here: the exports to intervals.icu / Garmin read it locally.
    const QString cutoff = lightCutoffMinute();   // 90 days (sync/13; was 30 for FITs alone)
    // Only rows whose sync uid (device|start minute) is theirs alone: two moves started in the
    // same minute share a uid, the NAS holds just one of their FITs, and trimming both would lose
    // the other for good. Picked first, then cleared row by row (by idx + device).
    QSqlQuery pick(m_db);
    pick.prepare(QStringLiteral(
        "SELECT a.idx, COALESCE(a.device,'') FROM activities a "
        "WHERE a.fit_base64 IS NOT NULL AND a.fit_base64 <> '' AND substr(a.start_time,1,16) < ? "
        "AND (COALESCE(a.device,'') || '|' || substr(a.start_time,1,16)) IN (SELECT uid FROM sommet_fit_pushed) "
        "AND (SELECT COUNT(*) FROM activities b WHERE COALESCE(b.device,'') = COALESCE(a.device,'') "
        "     AND substr(b.start_time,1,16) = substr(a.start_time,1,16)) = 1"));
    pick.addBindValue(cutoff);
    if (!pick.exec())
        return;
    QSet<QString> trimmed;   // "idx|device"
    QSqlQuery clear(m_db);
    clear.prepare(QStringLiteral(
        "UPDATE activities SET fit_base64 = NULL WHERE idx = ? AND COALESCE(device,'') = ?"));
    while (pick.next()) {
        clear.addBindValue(pick.value(0).toInt());
        clear.addBindValue(pick.value(1).toString());
        if (clear.exec())
            trimmed.insert(pick.value(0).toString() + QLatin1Char('|') + pick.value(1).toString());
    }
    if (trimmed.isEmpty())
        return;
    qInfo().noquote() << "[sommet] originals: dropped" << trimmed.size() << "local FITs the NAS holds";
    for (int i = 0; i < m_activities.size(); ++i) {
        QVariantMap a = m_activities.at(i).toMap();
        const QString key = a.value(QStringLiteral("index")).toString() + QLatin1Char('|')
                            + a.value(QStringLiteral("device")).toString();
        if (!trimmed.contains(key))
            continue;
        a.remove(QStringLiteral("fitBase64"));
        m_activities[i] = a;
    }
}

// ── Light library (sync/13, André 2026-11-20) ──────────────────────────────────────────────
// "The average joe don't want 4000 activities on his pc or tablet.. he wants to consult it and
// be safe.. either intervals.. or nas". Every move stays in the list; a Track older than 90 days
// is kept here only while it is NOT confirmed elsewhere. Confirmed = the NAS holds its GPX
// (blobsPushed: sent from here or fetched from there), or it is an intervals.icu import (its
// streams can be asked again). A watch-only setup has neither, so nothing is dropped.

void ActivityService::trimOldTracks()
{
    // sync/14: nothing leaves this computer while older ones are still being copied from a
    // previous server, so a second move can't strand anything on the server in between.
    if (!keepRecentOnly() || !m_db.isOpen() || rescuePending())
        return;
    const QString cutoff = lightCutoffMinute();
    const QSettings s;
    const bool intervals =
        !s.value(QStringLiteral("connections/intervals_icu/athleteId")).toString().isEmpty()
        && !s.value(QStringLiteral("connections/intervals_icu/apiKey")).toString().isEmpty();
    const QSet<QString> onNas = [&s] {
        const QStringList l = s.value(QStringLiteral("connections/sommet_sync/blobsPushed")).toStringList();
        return QSet<QString>(l.cbegin(), l.cend());
    }();

    QSqlQuery pick(m_db);
    pick.prepare(QStringLiteral(
        "SELECT a.idx, COALESCE(a.device,''), substr(a.start_time,1,16), COALESCE(a.source,''), "
        "       COALESCE(a.external_id,''), m.n "
        "FROM activities a "
        // Same-minute twins counted once per minute, not once per row (that was n^2 on the P5Q).
        "JOIN (SELECT COALESCE(device,'') AS d, substr(start_time,1,16) AS mn, COUNT(*) AS n "
        "      FROM activities GROUP BY 1, 2) m "
        "  ON m.d = COALESCE(a.device,'') AND m.mn = substr(a.start_time,1,16) "
        "WHERE substr(a.start_time,1,16) < ? AND a.track_cached_at IS NULL "
        "  AND (COALESCE(a.track_json,'') NOT IN ('', '[]') OR COALESCE(a.gpx_text,'') <> '')"));
    pick.addBindValue(cutoff);
    if (!pick.exec())
        return;
    struct Row { int idx; QString device; };
    QList<Row> drop;
    while (pick.next()) {
        const QString uid = pick.value(1).toString() + QLatin1Char('|') + pick.value(2).toString();
        const bool fromIntervals = pick.value(3).toString() == QStringLiteral("intervals")
                                   && !pick.value(4).toString().isEmpty() && intervals;
        // Same-minute twins share one uid and the NAS holds one GPX for both: keep them here.
        const bool nasHasIt = onNas.contains(uid) && pick.value(5).toInt() == 1;
        if (fromIntervals || nasHasIt)
            drop.append({pick.value(0).toInt(), pick.value(1).toString()});
    }
    // intervals.icu imports older than 90 days that never got their Track: fetched when opened.
    if (intervals) {
        QSqlQuery mark(m_db);
        mark.prepare(QStringLiteral(
            "UPDATE activities SET track_remote = 1 "
            "WHERE source = 'intervals' AND COALESCE(external_id,'') <> '' AND COALESCE(distance_m,0) > 0 "
            "  AND COALESCE(track_json,'') IN ('', '[]') AND %1 "
            "  AND external_id NOT IN (SELECT external_id FROM intervals_no_track) "
            "  AND substr(start_time,1,16) < ? AND track_remote IS NULL").arg(kNotIndoorName));
        mark.addBindValue(cutoff);
        mark.exec();
    }
    if (drop.isEmpty() || !m_trimPending.isEmpty())
        return;
    for (const Row &r : std::as_const(drop))
        m_trimPending.append({r.idx, r.device});
    m_trimTotal = m_trimPending.size();
    trimStep();
}

void ActivityService::trimStep()
{
    if (m_trimPending.isEmpty() || !m_db.isOpen())
        return;
    const bool tx = m_db.transaction();
    QSqlQuery clear(m_db);
    // gpx_extras_json stays: the list's HR/cadence/pace figures still show (see dbLoadAll).
    clear.prepare(QStringLiteral(
        "UPDATE activities SET track_json = NULL, gpx_text = NULL, track_remote = 1 "
        "WHERE idx = ? AND COALESCE(device,'') = ?"));
    for (int n = 0; n < 100 && !m_trimPending.isEmpty(); ++n) {
        const auto r = m_trimPending.takeFirst();
        clear.bindValue(0, r.first);
        clear.bindValue(1, r.second);
        clear.exec();
    }
    if (tx) m_db.commit();
    if (!m_trimPending.isEmpty()) {
        QTimer::singleShot(0, this, &ActivityService::trimStep);
        return;
    }
    qInfo().noquote() << "[library] kept on the server only:" << m_trimTotal << "older Tracks";
    dbLoadAll();
    emit activitiesChanged();
}

// Opened older moves' Tracks (track_cached_at set) beyond the size limit: oldest fetch dropped.
void ActivityService::evictTrackCache()
{
    if (!m_db.isOpen())
        return;
    const qint64 limit = qint64(libraryCacheMb()) * 1024 * 1024;
    QSqlQuery sum(m_db);
    if (!sum.exec(QStringLiteral("SELECT COALESCE(SUM(LENGTH(track_json)),0) FROM activities "
                                 "WHERE track_cached_at IS NOT NULL")) || !sum.next())
        return;
    qint64 total = sum.value(0).toLongLong();
    if (total <= limit)
        return;
    QSqlQuery oldest(m_db);
    if (!oldest.exec(QStringLiteral("SELECT idx, COALESCE(device,''), LENGTH(track_json) FROM activities "
                                    "WHERE track_cached_at IS NOT NULL ORDER BY track_cached_at ASC")))
        return;
    QSqlQuery clear(m_db);
    clear.prepare(QStringLiteral("UPDATE activities SET track_json = NULL, track_cached_at = NULL "
                                 "WHERE idx = ? AND COALESCE(device,'') = ?"));
    while (total > limit && oldest.next()) {
        clear.bindValue(0, oldest.value(0).toInt());
        clear.bindValue(1, oldest.value(1).toString());
        if (clear.exec())
            total -= oldest.value(2).toLongLong();
    }
}

// An older move's Track, asked for by its card or detail view: from the NAS (its GPX), else from
// intervals.icu (its streams). Stored with track_cached_at, then trackFetched() lets QML redraw.
void ActivityService::fetchRemoteTrack(int idx, const QString &device)
{
    const QString key = QString::number(idx) + QLatin1Char('|') + device;
    if (m_remoteTrackPending.contains(key) || !m_db.isOpen())
        return;
    QSqlQuery q(m_db);
    q.prepare(QStringLiteral("SELECT substr(start_time,1,16), COALESCE(source,''), COALESCE(external_id,'') "
                             "FROM activities WHERE idx = ? AND COALESCE(device,'') = ?"));
    q.addBindValue(idx);
    q.addBindValue(device);
    if (!q.exec() || !q.next())
        return;
    const QString uid = device + QLatin1Char('|') + q.value(0).toString();
    const QString source = q.value(1).toString();
    const QString extId = q.value(2).toString();
    m_remoteTrackPending.insert(key);

    auto store = [this, idx, device, key](const QJsonArray &track) {
        m_remoteTrackPending.remove(key);
        QSqlQuery up(m_db);
        if (track.isEmpty()) {
            // Nowhere has it after all: stop showing a map placeholder for it.
            up.prepare(QStringLiteral("UPDATE activities SET track_remote = NULL "
                                      "WHERE idx = ? AND COALESCE(device,'') = ?"));
            up.addBindValue(idx);
            up.addBindValue(device);
            up.exec();
            emit trackFetched(idx, device, false);
            return;
        }
        up.prepare(QStringLiteral("UPDATE activities SET track_json = ?, track_cached_at = ? "
                                  "WHERE idx = ? AND COALESCE(device,'') = ?"));
        up.addBindValue(QString::fromUtf8(QJsonDocument(track).toJson(QJsonDocument::Compact)));
        up.addBindValue(QDateTime::currentMSecsSinceEpoch());
        up.addBindValue(idx);
        up.addBindValue(device);
        up.exec();
        evictTrackCache();
        emit trackFetched(idx, device, true);
    };
    auto fromIntervals = [this, extId, source, store, key]() {
        const QSettings s;
        const QString key2 = s.value(QStringLiteral("connections/intervals_icu/apiKey")).toString();
        if (source != QStringLiteral("intervals") || extId.isEmpty() || key2.isEmpty()) {
            store(QJsonArray());
            return;
        }
        QNetworkRequest req(QUrl(QStringLiteral(
            "https://intervals.icu/api/v1/activity/%1/streams?types=latlng,altitude").arg(extId)));
        req.setRawHeader("Authorization", "Basic " + (QByteArrayLiteral("API_KEY:") + key2.toUtf8()).toBase64());
        req.setRawHeader("User-Agent",
                         "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Sommet/1.0");
        QNetworkReply *reply = m_network.get(req);
        connect(reply, &QNetworkReply::finished, this, [reply, store, this, key]() {
            reply->deleteLater();
            if (reply->error() != QNetworkReply::NoError) {
                m_remoteTrackPending.remove(key);   // asked again next time it is opened
                return;
            }
            QJsonArray lat, lon, alt, track;
            for (const QJsonValue &v : QJsonDocument::fromJson(reply->readAll()).array()) {
                const QJsonObject o = v.toObject();
                const QString type = o.value(QStringLiteral("type")).toString();
                if (type == QLatin1String("latlng")) {
                    lat = o.value(QStringLiteral("data")).toArray();
                    lon = o.value(QStringLiteral("data2")).toArray();
                } else if (type == QLatin1String("altitude")) {
                    alt = o.value(QStringLiteral("data")).toArray();
                }
            }
            const int n = qMin(lat.size(), lon.size());
            for (int i = 0; i < n; ++i) {
                if (lat.at(i).isNull() || lon.at(i).isNull()) continue;
                QJsonObject p{{QStringLiteral("lat"), lat.at(i).toDouble()},
                              {QStringLiteral("lon"), lon.at(i).toDouble()}};
                if (i < alt.size() && !alt.at(i).isNull())
                    p.insert(QStringLiteral("ele"), alt.at(i).toDouble());
                track.append(p);
            }
            store(track);
        });
    };

    const QSettings s;
    const QString url = s.value(QStringLiteral("connections/sommet_sync/url")).toString();
    const QString token = s.value(QStringLiteral("connections/sommet_sync/token")).toString();
    if (url.isEmpty() || token.isEmpty()) {
        fromIntervals();
        return;
    }
    QUrl u(url);
    QUrlQuery qq;
    qq.addQueryItem(QStringLiteral("blob"), QStringLiteral("1"));
    qq.addQueryItem(QStringLiteral("uid"), uid);
    qq.addQueryItem(QStringLiteral("fmt"), QStringLiteral("gpx"));
    u.setQuery(qq);
    QNetworkRequest req(u);
    req.setRawHeader("X-Sommet-Token", token.toUtf8());
    QNetworkReply *reply = m_network.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, store, fromIntervals]() {
        reply->deleteLater();
        const QString gpx = reply->error() == QNetworkReply::NoError
                            ? QString::fromUtf8(reply->readAll()) : QString();
        const QJsonArray track = gpx.isEmpty() ? QJsonArray()
            : QJsonArray::fromVariantList(parseGpx(gpx).value(QStringLiteral("track")).toList());
        if (!track.isEmpty())
            store(track);
        else
            fromIntervals();                         // not on the NAS: intervals.icu, if it is one
    });
}

void ActivityService::collectRecentTracks(int days)
{
    if (!m_db.isOpen())
        return;
    const QString path = m_db.databaseName();
    const QString cut = QDateTime::currentDateTimeUtc().addDays(-days).toString(Qt::ISODate).left(16);
    QPointer<ActivityService> self(this);
    // Its own read-only connection on a pool thread: parsing ~100 tracks took over a second on
    // the P5Q, too long for the window's thread.
    QThreadPool::globalInstance()->start([self, path, cut]() {
        QVariantList tracks;
        const QString conn = QStringLiteral("recentTracks-%1").arg(quintptr(QThread::currentThreadId()));
        {
            QSqlDatabase db = QSqlDatabase::addDatabase(QStringLiteral("QSQLITE"), conn);
            db.setDatabaseName(path);
            db.setConnectOptions(QStringLiteral("QSQLITE_OPEN_READONLY;QSQLITE_BUSY_TIMEOUT=5000"));
            if (db.open()) {
                QSqlQuery q(db);
                q.prepare(QStringLiteral(
                    "SELECT track_json FROM activities WHERE start_time >= ? "
                    "AND track_json LIKE '[%' AND %1").arg(kNotIndoorName));
                q.addBindValue(cut);
                if (q.exec()) {
                    while (q.next()) {
                        const QJsonArray arr = QJsonDocument::fromJson(q.value(0).toByteArray()).array();
                        QVariantList pts;
                        double lastLat = 1000, lastLon = 1000;
                        for (const QJsonValue &v : arr) {
                            const QJsonObject o = v.toObject();
                            const double lat = o.value(QStringLiteral("lat")).toDouble();
                            const double lon = o.value(QStringLiteral("lon")).toDouble();
                            if (lat == 0 && lon == 0)
                                continue;
                            const double dy = (lat - lastLat) * 111000.0;
                            const double dx = (lon - lastLon) * 111000.0 * std::cos(qDegreesToRadians(lat));
                            if (dx * dx + dy * dy < 150.0 * 150.0)
                                continue;
                            lastLat = lat; lastLon = lon;
                            pts.append(QVariantMap{{QStringLiteral("lat"), lat}, {QStringLiteral("lon"), lon}});
                        }
                        if (!pts.isEmpty())
                            tracks.append(QVariant(pts));
                    }
                }
                db.close();
            }
        }
        QSqlDatabase::removeDatabase(conn);
        QMetaObject::invokeMethod(qApp, [self, tracks]() {
            if (self) emit self->recentTracksReady(tracks);
        }, Qt::QueuedConnection);
    });
}
