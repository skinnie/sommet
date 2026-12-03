"""The environment for starting the system's own programs (bluetoothctl, btmgmt, busctl,
notify-send) from inside the packaged app.

The frozen backend sets LD_LIBRARY_PATH to its own bundled libraries, and a system program
started with it loads the bundle's older GLib: on the P5Q (Linux Mint 22.1, 2026-11-24)
bluetoothctl stopped with "undefined symbol: g_string_free_and_steal". Sommet then saw no
paired watch at all: Forget had nothing to remove, and a start with a watch already paired was
taken for a fresh pairing and asked for the password. notify-send failed the same way.
"""

import os
import threading

# Paths that point into the package: the AppImage's mount (/tmp/.mount_*) or PyInstaller's
# folder (_MEI*). PyInstaller keeps what was there before it in <NAME>_ORIG.
LEAKS = ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH", "GI_TYPELIB_PATH",
         "GDK_PIXBUF_MODULE_FILE", "GTK_PATH", "QT_PLUGIN_PATH", "GIO_MODULE_DIR")


def _ours(value):
    return "/.mount_" in value or "/_MEI" in value


def system_env(environ=None):
    """A copy of the environment without the package's own library and Python paths."""
    env = dict(os.environ if environ is None else environ)
    for name in LEAKS:
        before = env.pop(name + "_ORIG", None)
        env.pop(name, None)
        if before and not _ours(before):
            env[name] = before
    if "XDG_DATA_DIRS" in env:
        kept = [p for p in env["XDG_DATA_DIRS"].split(":") if p and not _ours(p)]
        if kept:
            env["XDG_DATA_DIRS"] = ":".join(kept)
        else:
            env.pop("XDG_DATA_DIRS")
    return env


_browser_lock = threading.Lock()


def open_browser(url):
    """webbrowser.open(url), with the browser started in the system's environment.

    webbrowser starts xdg-open (or the browser) with os.environ, so from the packaged helper the
    browser got the helper's own libstdc++ (GLIBCXX_3.4.30) first. A browser built against a
    newer one cannot start, and webbrowser still says it opened (GitHub #27, Debian sid). The
    environment is swapped only for the call: the tool itself keeps its own, and its loader has
    already read LD_LIBRARY_PATH anyway.
    """
    import shutil                                             # noqa: PLC0415
    import subprocess                                         # noqa: PLC0415
    import sys                                                # noqa: PLC0415
    import webbrowser                                         # noqa: PLC0415
    # Linux: xdg-open started with its own environment, so os.environ is never touched while
    # the tool's server threads may be starting watch tools (review before 0.2.69).
    # A $BROWSER the user (or a test) set is honoured by webbrowser, below.
    opener = (shutil.which("xdg-open")
              if sys.platform.startswith("linux") and not os.environ.get("BROWSER") else None)
    if opener:
        try:
            subprocess.Popen([opener, url], env=system_env(), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return True
        except OSError:
            pass
    # Elsewhere, or no xdg-open: webbrowser with the environment swapped for the call.
    with _browser_lock:
        saved = dict(os.environ)
        try:
            os.environ.clear()
            os.environ.update(system_env(saved))
            return webbrowser.open(url)
        finally:
            os.environ.clear()
            os.environ.update(saved)


def selftest():
    env = system_env({
        "HOME": "/home/a", "PATH": "/usr/bin",
        "LD_LIBRARY_PATH": "/tmp/.mount_SommetX/usr/bin/backend:/tmp/_MEI1",
        "LD_LIBRARY_PATH_ORIG": "/opt/mine/lib",
        "PYTHONHOME": "/tmp/_MEI1", "GI_TYPELIB_PATH": "/tmp/.mount_SommetX/usr/lib/girepository",
        "XDG_DATA_DIRS": "/tmp/.mount_SommetX/usr/share:/usr/share",
        "XDG_RUNTIME_DIR": "/run/user/1000", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"})
    assert env == {"HOME": "/home/a", "PATH": "/usr/bin", "LD_LIBRARY_PATH": "/opt/mine/lib",
                   "XDG_DATA_DIRS": "/usr/share", "XDG_RUNTIME_DIR": "/run/user/1000",
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}, env
    # A value saved by PyInstaller that itself points into a package is dropped too.
    assert "LD_LIBRARY_PATH" not in system_env({"LD_LIBRARY_PATH": "/tmp/_MEI2",
                                                "LD_LIBRARY_PATH_ORIG": "/tmp/.mount_S/usr/lib"})
    assert system_env({"A": "b"}) == {"A": "b"}


if __name__ == "__main__":
    selftest()
    print("selftest ok")
