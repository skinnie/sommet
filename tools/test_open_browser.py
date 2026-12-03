"""The browser tools (App Builder, Workout Builder, Training Calendar) open the browser with the
system's own environment, not the packaged helper's.

GitHub #27 (2026-11-26, Debian forky/sid, Chromium and Firefox): "Open App Builder" said
"check your browser" and no browser opened. The packaged helper puts its own libraries first
(LD_LIBRARY_PATH -> _MEI*, with a libstdc++ of GLIBCXX_3.4.30), and webbrowser.open() handed
that to xdg-open and the browser. A browser built against a newer libstdc++ cannot start with
it, and webbrowser.open() still returns True, so nothing said why. Seen on this computer with
the 0.2.68 helper and a stand-in "browser" that needs GLIBCXX_3.4.32 (upx): it failed with the
helper's environment and started with the system's.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

import system_env  # noqa: E402


def test_browser_gets_the_system_environment():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "env.json"
        browser = Path(d) / "browser.py"
        browser.write_text("import json, os, sys\n"
                           f"json.dump({{'url': sys.argv[1], 'env': dict(os.environ)}}, open({str(out)!r}, 'w'))\n")
        leaked = {"LD_LIBRARY_PATH": "/tmp/_MEI123", "LD_LIBRARY_PATH_ORIG": "/opt/mine/lib",
                  "PYTHONHOME": "/tmp/_MEI123", "BROWSER": f"{sys.executable} {browser} %s"}
        saved = dict(os.environ)
        os.environ.update(leaked)
        try:
            assert system_env.open_browser("http://127.0.0.1:8767/")
        finally:
            os.environ.clear()
            os.environ.update(saved)
        for _ in range(100):
            if out.exists() and out.stat().st_size:
                break
            subprocess.run([sys.executable, "-c", "import time; time.sleep(0.05)"])
        got = json.loads(out.read_text())
        assert got["url"] == "http://127.0.0.1:8767/"
        assert got["env"].get("LD_LIBRARY_PATH") == "/opt/mine/lib", got["env"].get("LD_LIBRARY_PATH")
        assert "PYTHONHOME" not in got["env"]
        # The tool's own environment is left as it was.
        assert os.environ.get("LD_LIBRARY_PATH") == saved.get("LD_LIBRARY_PATH")


def test_xdg_open_gets_the_system_environment_and_os_environ_is_untouched():
    # Review before 0.2.69: on Linux xdg-open is started with its own env, so the tool's
    # os.environ (read by its server threads) is never swapped.
    calls = []

    class Popen:
        def __init__(self, argv, env=None, **_kw):
            calls.append((argv, env))
    import shutil
    saved_env, saved_popen = dict(os.environ), subprocess.Popen
    real_which = shutil.which
    os.environ.pop("BROWSER", None)
    os.environ.update({"LD_LIBRARY_PATH": "/tmp/_MEI9", "PYTHONHOME": "/tmp/_MEI9"})
    subprocess.Popen = Popen
    shutil.which = lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else real_which(name)
    try:
        assert system_env.open_browser("http://127.0.0.1:8765/")
        assert os.environ["LD_LIBRARY_PATH"] == "/tmp/_MEI9"
    finally:
        subprocess.Popen, shutil.which = saved_popen, real_which
        os.environ.clear()
        os.environ.update(saved_env)
    if sys.platform.startswith("linux"):
        assert calls and calls[0][0] == ["/usr/bin/xdg-open", "http://127.0.0.1:8765/"]
        assert "LD_LIBRARY_PATH" not in calls[0][1] and "PYTHONHOME" not in calls[0][1]


def test_no_tool_calls_webbrowser_directly():
    direct = []
    for f in TOOLS.glob("*.py"):
        if f.name in ("system_env.py", Path(__file__).name):
            continue
        if re.search(r"\bwebbrowser\.open", f.read_text(encoding="utf-8", errors="replace")):
            direct.append(f.name)
    assert not direct, f"use system_env.open_browser instead of webbrowser.open in {direct}"


if __name__ == "__main__":
    test_browser_gets_the_system_environment()
    test_no_tool_calls_webbrowser_directly()
    print("ok")
