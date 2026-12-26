#!/usr/bin/env python3
"""Where `adb` is, and why the Wahoo's cable does not work when it does not. The Wahoo ELEMNT
family runs Android and takes routes, pages and settings over adb. The Linux AppImage carries its
own copy (usr/bin/adb); it used to need one on PATH, and without it Sommet only hid the cable."""
import os
import shutil
import sys

NO_ADB = ("Sommet could not find adb, the program that talks to the Wahoo over the cable. "
          "Install it (on Ubuntu and Mint: the package named adb).")
REFUSED = ("The Wahoo is plugged in but does not accept this computer. Leave it on, unplug the "
           "cable, press its power button twice and plug the cable back in. If it asks, accept.")
NO_RIGHTS = ("This computer does not let programs talk to the Wahoo over USB. On Ubuntu and Mint, "
             "install the package named android-sdk-platform-tools-common, then plug the cable in "
             "again.")
NOT_THERE = ("The Wahoo does not answer on the cable. Press its power button twice and plug the "
             "cable in again.")


def find_adb():
    """Path of adb, or None: PATH first (one adb server runs per computer, and a second version
    restarts it), then the Android SDK, then the copy inside the AppImage."""
    found = shutil.which("adb")
    if found:
        return found
    name = "adb.exe" if os.name == "nt" else "adb"
    places = [os.path.join(os.environ[v], "platform-tools") for v in ("ANDROID_HOME", "ANDROID_SDK_ROOT")
              if os.environ.get(v)]
    places.append(os.path.join(os.path.expanduser("~"), "Android", "Sdk", "platform-tools"))
    if os.environ.get("APPDIR"):
        places.append(os.path.join(os.environ["APPDIR"], "usr", "bin"))
    # The frozen backend is usr/bin/backend/sommet-backend, adb is one folder up.
    places.append(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))))
    for place in places:
        path = os.path.join(place, name)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def cable_problem(adb, states, wahoo_here=True):
    """The sentence for a Wahoo that can't be used over the cable: `states` are the second
    column of `adb devices` ("no" is "no permissions"). `wahoo_here`: False when the USB bus
    shows no Wahoo, so a refusing phone is not blamed on it."""
    if not adb:
        return NO_ADB
    if not wahoo_here:
        return NOT_THERE
    if "no" in states:
        return NO_RIGHTS
    return REFUSED if "unauthorized" in states else NOT_THERE
