#include "backendprocess.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDebug>
#include <QFile>
#include <QStandardPaths>
#include <QTextStream>
#include <QDir>
#include <QFileInfo>
#include <QHostAddress>
#include <QProcess>
#include <QProcessEnvironment>
#include <QStringList>
#include <QTcpSocket>
#include <QElapsedTimer>
#include <QTimer>

namespace {

// The helper's story ("[backend] ..."), in the console and in Sommet's own log (sommet.log, the
// file Settings opens), so a user can send it: a Mac app started from Finder has no console
// (GitHub #28).
void note(const QString &line, bool warning = false)
{
    if (warning)
        qWarning().noquote() << line;
    else
        qInfo().noquote() << line;
    const QString dir = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation);
    QDir().mkpath(dir);
    QFile file(dir + QStringLiteral("/sommet.log"));
    if (!file.open(QIODevice::Append | QIODevice::Text))
        return;
    QTextStream(&file) << QDateTime::currentDateTime().toString(Qt::ISODate) << ' ' << line << '\n';
}

// The port the helper serves on - must match server.py and the QML front-end (127.0.0.1:8766).
constexpr quint16 kBackendPort = 8766;
// Cap on automatic restarts, so a helper that crashes on every launch can't spin forever.
constexpr int kMaxRestarts = 5;
// A helper that ran at least this long before it stopped was working: its stop doesn't count
// toward the cap above.
constexpr qint64 kHealthyRunMs = 60 * 1000;

// Set true once the app is genuinely shutting down, so the supervisor below tells our own
// deliberate terminate() apart from a real crash and doesn't respawn a helper into a dying app.
bool g_appQuitting = false;

// Where the cloud release build drops the frozen helper, relative to the app executable.
// Each platform's packaging step (see .github/workflows/desktop-release.yml) puts it here:
//   Windows:  <appdir>\backend\sommet-backend.exe
//   Linux:    <appdir>/backend/sommet-backend
//   macOS:    Sommet.app/Contents/Resources/backend/sommet-backend
//             (applicationDirPath() is Contents/MacOS, so the helper is one dir up in Resources)
QString bundledBackendPath()
{
    const QDir appDir(QCoreApplication::applicationDirPath());
#if defined(Q_OS_MACOS)
    return appDir.absoluteFilePath(QStringLiteral("../Resources/backend/sommet-backend"));
#elif defined(Q_OS_WIN)
    return appDir.absoluteFilePath(QStringLiteral("backend/sommet-backend.exe"));
#else
    return appDir.absoluteFilePath(QStringLiteral("backend/sommet-backend"));
#endif
}

// Is something already listening on the backend port? Used twice: to reuse an existing backend
// (an orphan left by a previous run, or a second app instance) instead of spawning a duplicate
// that would just fail to bind; and, after our helper exits, to tell "it died and nothing is
// there" (respawn) from "a sibling is still serving" (leave it). A refused connection to
// localhost returns immediately, so this does not stall startup in the common (free) case.
bool backendPortInUse()
{
    // A bare TCP connect is not proof: on macOS (GitHub #28, reproduced on a clean macOS 15
    // runner 2026-12-15) waitForConnected() reported success with nothing listening, so the app
    // "reused" a helper that did not exist and never started its own - "Backend not running"
    // forever. Count it as in use only when something answers an HTTP request on the port.
    QTcpSocket probe;
    probe.connectToHost(QHostAddress(QHostAddress::LocalHost), kBackendPort);
    if (!probe.waitForConnected(300) || probe.state() != QAbstractSocket::ConnectedState)
        return false;
    probe.write("GET /api/health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n");
    if (!probe.waitForBytesWritten(500))
        return false;
    QByteArray reply;
    while (reply.size() < 12 && probe.waitForReadyRead(1500))
        reply += probe.readAll();
    return reply.startsWith("HTTP/");
}

void launchHelper(QObject *parent, const QString &path, int attempt)
{
    auto *proc = new QProcess(parent);
    proc->setProgram(path);
    // Let the helper's own stdout/stderr show up in the app's console/log, same as running
    // server.py by hand - useful when a user reports "it won't talk to the watch".
    proc->setProcessChannelMode(QProcess::ForwardedChannels);

#if defined(Q_OS_MACOS)
    // The frozen helper's `hid` binding dlopen()s libhidapi.dylib by bare name. A .app launched
    // from Finder/LaunchServices inherits no shell environment, and Homebrew's /opt/homebrew/lib
    // is not a default dyld search path, so the watch is invisible unless we point dyld at the
    // copy we ship next to the helper (Contents/Resources/backend/libhidapi.dylib - see
    // desktop-release.yml). Setting DYLD_LIBRARY_PATH on the child is the exact mechanism a live
    // Apple-Silicon test confirmed (2026-08-27): with it, /api/devices enumerates the Ambit.
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    const QString helperDir = QFileInfo(path).absolutePath();
    const QString existing = env.value(QStringLiteral("DYLD_LIBRARY_PATH"));
    env.insert(QStringLiteral("DYLD_LIBRARY_PATH"),
               existing.isEmpty() ? helperDir : helperDir + QLatin1Char(':') + existing);
    proc->setProcessEnvironment(env);
#elif defined(Q_OS_LINUX)
    // The same problem as macOS, different variable and path. The frozen helper's `hid` binding
    // loads libhidapi by bare name (ctypes). Inside the AppImage the Qt app finds its own
    // libraries through the rpath baked into the Sommet binary, but a *child* process inherits no
    // rpath, and the AppImage's AppRun is a bare symlink to Sommet (no wrapper exporting
    // LD_LIBRARY_PATH). linuxdeploy drops libhidapi in the AppDir's usr/lib - i.e. ../lib from the
    // Sommet executable (applicationDirPath() is usr/bin) - so without help the helper aborts its
    // import with "Unable to load ... libhidapi-hidraw.so" and no watch is ever enumerated.
    // Point the child at the bundled usr/lib (and the helper's own dir, belt and braces).
    // Confirmed on the P5Q (no-AVX Core 2 Quad Q9550, Mint 22) over Tailscale 2026-11-07: with
    // usr/lib on LD_LIBRARY_PATH, /api/devices returns {"ok": true}; without it, the ImportError.
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    const QString helperDir = QFileInfo(path).absolutePath();
    const QString bundleLib =
        QDir::cleanPath(QCoreApplication::applicationDirPath() + QStringLiteral("/../lib"));
    const QString existing = env.value(QStringLiteral("LD_LIBRARY_PATH"));
    QStringList parts{helperDir, bundleLib};
    if (!existing.isEmpty()) {
        parts << existing;
    }
    env.insert(QStringLiteral("LD_LIBRARY_PATH"), parts.join(QLatin1Char(':')));
    proc->setProcessEnvironment(env);
#endif

    // Tie the helper to the app: when the app quits, stop the helper so it never keeps the
    // :8766 port (or a USB handle) after the window is gone.
    QObject::connect(qApp, &QCoreApplication::aboutToQuit, proc, [proc]() {
        proc->terminate();
        if (!proc->waitForFinished(3000)) {
            proc->kill();
            proc->waitForFinished(1000);
        }
    });

    // Supervise it: if the helper dies while the app is still running, bring it back. This is
    // what stops a one-off crash from leaving the app permanently showing "backend not running"
    // (the original symptom reported 2026-08-27). If, when it exits, something else is already
    // serving the port, a sibling backend is up - reuse that rather than fight over :8766.
    // Say in the app's log what happened to the helper. Without these lines a Mac user's
    // "Backend not running" (GitHub #28) left no trace of whether it started, failed to start
    // or kept crashing.
    // How long this helper ran. A helper that worked for a while before it stopped is not the
    // "crashes on every launch" case the cap is for: its restart counts as a fresh first
    // attempt. Without this, five stops spread over a long session (a Mac user's big download,
    // GitHub #28, 2026-12-15) used up the cap and the app stayed on "Backend not running".
    auto *ranFor = new QElapsedTimer;
    QObject::connect(proc, &QObject::destroyed, proc, [ranFor]() { delete ranFor; });
    QObject::connect(proc, &QProcess::started, proc, [proc, attempt, ranFor]() {
        ranFor->start();
        note(QStringLiteral("[backend] helper started, pid %1 attempt %2")
                 .arg(proc->processId()).arg(attempt + 1));
    });
    QObject::connect(proc, &QProcess::errorOccurred, proc, [proc](QProcess::ProcessError err) {
        note(QStringLiteral("[backend] helper error %1 %2").arg(int(err)).arg(proc->errorString()),
             true);
    });
    QObject::connect(proc, &QProcess::finished, proc,
                     [parent, path, attempt, ranFor](int code, QProcess::ExitStatus status) {
        const qint64 ranMs = ranFor->isValid() ? ranFor->elapsed() : 0;
        if (!g_appQuitting)
            note(QStringLiteral("[backend] helper exited, code %1%2 after %3 s")
                     .arg(code)
                     .arg(status == QProcess::CrashExit ? QStringLiteral(" (crashed)") : QString())
                     .arg(ranMs / 1000), true);
        if (g_appQuitting) {
            return;  // deliberate shutdown, not a crash
        }
        if (backendPortInUse()) {
            return;  // a sibling/orphan backend is serving; use it instead of respawning
        }
        const int used = ranMs >= kHealthyRunMs ? 0 : attempt;
        if (used + 1 >= kMaxRestarts) {
            note(QStringLiteral("[backend] helper failed %1 times; giving up").arg(kMaxRestarts),
                 true);
            return;  // repeated crashes - stop trying rather than loop forever
        }
        // Small linear backoff so a crash-loop can't hammer the CPU.
        QTimer::singleShot(1000 * (used + 1), parent, [parent, path, used]() {
            launchHelper(parent, path, used + 1);
        });
    });

    proc->start();
}

}  // namespace

void BackendProcess::startIfBundled(QObject *parent)
{
    const QString path = QFileInfo(bundledBackendPath()).absoluteFilePath();
    note(QStringLiteral("[backend] helper path %1 exists %2")
             .arg(path, QFileInfo::exists(path) ? QStringLiteral("yes") : QStringLiteral("no")));
    if (!QFileInfo::exists(path)) {
        // Dev build (plain `cmake --build`): no helper was bundled. run-desktop.sh starts the
        // Python backend instead, so there is nothing to do here. This is the normal path when
        // building from source and must stay a no-op.
        return;
    }

    // Install the shutdown flag once, so the supervisor can tell a real crash from the deliberate
    // terminate() we issue on quit. Connected before any helper's terminate() slot, so it always
    // runs first on aboutToQuit.
    static bool quitHookInstalled = false;
    if (!quitHookInstalled) {
        QObject::connect(qApp, &QCoreApplication::aboutToQuit, qApp, []() { g_appQuitting = true; });
        quitHookInstalled = true;
    }

    // If a backend is already serving :8766 - an orphan left by a previous run, or a second app
    // instance - reuse it instead of spawning a duplicate that would just fail to bind (Errno 48)
    // and leave the app looking backend-less. This is the exact wedge behind the original
    // "backend not running" report: a stale helper held the port and every relaunch died on it.
    if (backendPortInUse()) {
        note(QStringLiteral("[backend] port 8766 already answers; using that helper"));
        return;
    }

    launchHelper(parent, path, 0);
}
