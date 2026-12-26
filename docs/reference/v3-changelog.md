# Sommet V3 changelog

Tracks work that goes beyond Sommet (desktop)'s initial scope (see `docs/reference/sommet-spec.md` and
`desktop/README.md` for what V2 itself is) - the real capabilities layered on top as
they land, on the way to what André/Vincent have been calling "V3": wireless sync
(Milestone 7/BLE) and anything else V2 deliberately deferred. Newest entries first.

---

## 2026-12-26: 0.2.75 in short: what to know before you update

1. **Wahoo ELEMNT: send a GPX from the first Routes screen**, over the cable or Bluetooth. It was
   only in the planner's "Send to…" menu, and the cable entry could be missing there. When the
   ELEMNT refuses the computer, or `adb` is missing, Sommet copies the route over the cable as to
   a plain drive (Linux) and you press SYNC on the ELEMNT's Routes screen. When the cable can't be
   used it says why. The Linux app now carries `adb` itself.
2. **Safer writes to the watch.** A calendar sync, a workout removal or a sport-mode copy that
   stops part-way is undone, workouts and sport modes together. A sport-mode write is refused
   when it doesn't fit the watch. A Today card waiting for its sport no longer clears the others.
3. **POIs.** A POI is no longer stored twice when the watch doesn't say how many it holds: nothing
   is sent and Sommet says so. Over Bluetooth, a watch that is busy now gets a plain message. An
   unknown count never empties the list on the watch.
4. **Pairing on Linux.** While another watch is on the cable, the pairing of a new one can't be
   finished; Home now says to unplug it.
5. **Firmware updates.** The file must be whole and made for that watch before anything is sent.
   On Windows an update no longer stops right after entering the update mode.
6. **Libraries.** A damaged route or POI list is kept aside as a copy instead of being replaced by
   an empty one, on the desktop and on Android.
7. **Workouts without a sport** use the workout's own sport first, so a ride no longer goes to
   Running when the watch has a cycling mode.

---

## 2026-12-17: 0.2.74 in short: what to know before you update

1. **Sync to watch no longer fails on a workout without a sport.** A planned workout with no
   sport of its own goes to the watch's Running mode. When Sommet hadn't read the watch's sport
   modes yet, it sent the workout with no mode at all and the sync failed ("Bad Request"), so
   nothing reached the watch. The watch helper now reads the Running mode from the watch itself.
2. **Copying sport modes to a Traverse or Traverse Alpha** (command-line tool): a row the
   watch doesn't have gets the closest one it has (Peak training effect becomes average heart
   rate, lap and current-activity rows become stopwatch, distance or average pace, cadence and
   power become speed), instead of an empty spot. No row is shown twice on one screen, and a
   screen with nothing left on it is dropped.

---

## 2026-12-17: 0.2.73 in short: what to know before you update

1. **The watch card stays on "Connected"** (GitHub #28). Sommet re-checks a connected watch every
   10 seconds, and during each check the status showed "Checking...". On a Mac each check takes
   long enough to see it flicker. It now shows "Checking..." only while no watch is connected.
2. **Watch info shows our firmware patch** when the watch runs one: "2.4.17 (patch v7)" on an
   Ambit3 Peak or Sport, and on a Vertical with its own v7. A watch on Suunto's own firmware
   shows only the version, as before. Desktop and Android, over the cable.
3. **Sport modes:** a watch's saved sport modes can be copied onto another watch with the
   command-line tool (no screen yet). Suunto Link's "Empty" rows no longer stop a write.

---

## 2026-12-16: 0.2.72 in short: what to know before you update

1. **Mac: the watch helper should stop crashing** (GitHub #28). A Mac user's logs showed it
   crashing a few seconds after the watch was picked, again and again, until the app gave up
   with "Backend not running". On a Mac the helper no longer holds its own connection to the
   watch between tasks; that connection exists only to stop Windows' plug-in sound. Likely cause,
   not yet confirmed on a real Mac.
2. **Sport modes:** the groundwork for copying sport modes from one watch to another (no screen
   yet).

---

## 2026-12-15: 0.2.71 in short: what to know before you update

1. **Mac: the watch helper keeps coming back** (GitHub #28). The app restarted its helper only 5
   times per session, so a long download could use them up and leave "Backend not running" until
   the app was reopened. A helper that worked for a minute or more no longer counts toward that
   limit. The helper's starts and stops now go into Sommet's own log file.
2. **The Suunto Link warning shows only while Suunto Link is open** (Mac and Windows), not just
   because it is installed. The note before a firmware update is unchanged.
3. **Kailash: today's steps are read on every sync,** desktop and Android, and added to the day's
   total. Seen on a real Kailash. Its older days are not used: the watch dates them wrongly.
4. **Today cards show on the watch:** sending cards now turns on the watch's "use training
   program" setting when it is off (the Vertical had it off, so its card never showed). Seen on
   a real Vertical.
5. **Workouts with steps start only from the Today card** on watches with the card-only
   firmware; a normal start of the sport stays a free run. Original firmware treats it as
   before. Android no longer loses this when it saves sport modes again.
6. **New sport modes** get a number Suunto Link never gives a factory mode, so Edit in Suunto
   Link opens the right mode (seen on a real Vertical). Android no longer writes a number into
   factory modes that had none.
7. **Android: Forget is always next to Pair,** as on the desktop, and forgets only the watch you
   pick.
8. **Not yet seen on a real device:** the Mac helper change with a watch plugged in; the Suunto
   Link warning on a Mac or Windows PC; Forget on the tablet.

---

## 2026-12-15: 0.2.70 in short: what to know before you update

1. **Mac: the watch helper starts again** (GitHub #28). The Mac app wrongly believed its watch
   helper was already running, so it never started it and showed "Backend not running". It now
   checks that the helper really answers. Checked on clean macOS 15 and 26 machines; not yet
   seen with a watch on a real Mac. The app's log now says whether the helper started, failed
   or crashed.
2. **Desktop: no false "Backend not running" in the first seconds** while the helper starts.
3. **Bluetooth moves:** a lost reply no longer ends the whole download (GitHub #27); moves read
   over Bluetooth get app names and app-output charts, as cable moves do.
4. **Forgetting one watch no longer unpairs the others,** and the Windows hint no longer says to
   turn Bluetooth off and on.
5. **Traverse Alpha** has its own entry everywhere it used to be grouped with the Traverse:
   16-letter sport mode names (seen in SuuntoLink on the real Alpha), its own displays and HR
   limits for a new sport mode. **Vertical:** a new sport mode gets the right settings.
6. **Sport modes** are listed by name, as SuuntoLink does; the screen-limit notice names the
   watch's own limit.
7. **Steps:** a day is the sum of every watch worn that day.
8. **Weight:** the whole history can come in from a Garmin data export.
9. **Home:** manual links for the Bryton Aero 60 and Magene C406.
10. **Charts:** Suunto App outputs logged by the watch show as charts, named after their apps.
11. **Not yet seen on a real watch:** the Mac fix with a watch plugged in; the Alpha and Vertical
    new-sport-mode settings.

---

## 2026-12-03: 0.2.69 in short: what to know before you update

Every change since 0.2.68 is listed in the sections below. Before you update:

1. **Desktop: moves download again on a watch with many moves** (GitHub #27). The first
   download by cable reads the whole move log at about 34 KB/s, so a full log takes nearly 3
   minutes. Sommet gave up at 3 minutes, then wrongly said its helper had stopped. It now
   allows 15 minutes and says plainly if the watch ever runs out of time.
2. **Desktop: Open App Builder opens the browser again on newer Linux** (GitHub #27), and the
   page shows the address to click.
3. **Traverse Alpha and Ambit3 Vertical settings can be changed,** on the desktop and Android.
   Each watch now has its own settings list, read from its own files. Seen working from the
   desktop on a real Alpha (dark display, light colour) and a real Vertical (dark display).
4. **Kailash:** its settings are again exactly the 7R app's (the 20 added in 0.2.68 are
   gone), its first Bluetooth link to a computer works, it gets no training plans, and the
   pairing hint names its own menu.
5. **Bluetooth:** a link BlueZ leaves behind no longer stops a pairing with "turn Bluetooth off
   and on".
6. **Not yet seen on a real watch:**
   - switching units on the Traverse Alpha and the Vertical;
   - any Traverse Alpha or Vertical settings write from Android (checked with tests only);
   - the Windows Bluetooth opener for a paired Kailash that links again (below).

---

## 2026-12-03: Found in the review before 0.2.69

- Plan sync: a watch plugged in while the app still had the previous watch's model (a Peak after
  a Kailash) got no plan for that connection. It is tried again once the watch's own model is
  read.
- Desktop Bluetooth: when BlueZ still holds the last watch's link, the pair search ends with a
  sentence saying so, instead of asking to choose "Pair with app" again.
- Windows Bluetooth: a paired Kailash that links again without a new subscription gets the
  opener too, from the link's own clock, as on Linux. Not yet seen on a real watch.
- Timeouts: the sentence gives the real limit (seconds under 90 s) and no longer says "watch"
  for a bike computer; the moves read keeps its own.
- Open App Builder: on Linux the browser is started with its own environment; the tool's own
  is no longer swapped while its server runs.
- Android: an Alpha whose model reads empty is still recognised by its name (it fell to the
  Ambit3 table); the Kailash's "no training plans" message is translated.
- Fixed from 0.2.68's own changes: Testing mode with an Ambit1/2 reads the demo sport modes;
  an Ambit2 sport mode can't take a multisport's name; a sport-mode rename over 16 characters is
  refused, not cut; the Total ascent tile hides without a total; Android reads an Ambit1/2
  region with no root record as no modes; the home position is gone from a code sample.

## 2026-12-03: Moves by cable: 15 minutes for a first download (GitHub #27)

- A user's Ambit 3 Sport (Debian sid, AppImage) found the watch, read its information, updated
  the clock and GPS data, but no move came: loading, then none, then "Sommet's watch helper
  isn't running - close Sommet and open it again".
- Measured on a real Ambit 3 Sport: the cable reads the move log at about 34 KB/s. A full log is
  5,526,464 bytes, about 163 s of reading before a move is decoded, and the helper allowed 180 s.
  When it ran out, the request was dropped without a reply, which the app reads as a stopped
  helper.
- Now: 15 minutes for the move download, and any watch tool that runs out of time answers with
  "The watch took more than N minutes to answer. Keep it plugged in on its time screen and try
  again." Checked with tests and the timing on the real Sport; a full log has not been
  downloaded here.

## 2026-12-02: Traverse Alpha and Ambit3 Vertical: their own settings, writable

- Each model now has its own settings table and write templates, built from its own settings
  layout, not a sibling's. The Alpha has the light colour (Red / White) the Traverse menu lacks;
  the Vertical has its own entry numbers.
- Seen on real watches, written from the desktop: Alpha dark display and light colour (only
  that entry changed), Vertical dark display. Android uses the same templates; its writes are
  checked with tests only, not yet on a watch.

## 2026-11-27: Kailash fixes

- Pairing hint: a Kailash has no "Sync now"; it pairs from Options > CONNECTIVITY and syncs by
  itself when the link is up. The desktop and Android hints say so.
- A Bluetooth link BlueZ still lists after it was dropped is logged, not reported as a pairing
  problem, so pairing no longer stops with "turn Bluetooth off and on".
- The POI reader is removed: the Kailash has no POIs (its home location is a setting).
- Daily steps: a reply can hold fewer than 31 days (seen on a real Kailash).
- The plan sync checks the model again when it runs, so a Kailash plugged in after another
  watch gets no training plan.

## 2026-11-29: Open App Builder on newer Linux (GitHub #27)

- On Debian sid the browser did not start: the packaged helper passed its own libraries to it.
  The browser now starts with the system's environment, and the App Zone page shows the
  address (127.0.0.1) to open by hand.

## 2026-11-26: Kailash settings: the 7R app's, nothing more

- The Kailash's settings in Sommet are again exactly what the 7R app offers, on the desktop
  and Android: backlight mode and brightness, display contrast, language, storm alarm, tones,
  vibration, unit system, time and date format, home location, notifications, plus dark display
  (seen switching on the watch).
- Removed: the 19 fields added the night before from the watch's settings layout (compass
  declination, eight views, six shortcuts, position format, button lock, GPS time keeping,
  vertical speed unit). That layout is shared with the Ambit3; the 7R app never shows or writes
  them (its screens and all four captures), and the watch has no menu for the declination
  (André). The read-only navigation-systems row went too: the watch doesn't keep its GPS/GLONASS
  choice there, and a setting the app can't change isn't shown.

## 2026-11-26: The Kailash's first Bluetooth link to a computer

- After pairing, the Kailash waits for the phone to speak first. The 7R app sends it a device
  information request (0x0000, payload 82 06 08 00) as soon as the watch subscribes. The Peak
  speaks first on Linux and Android, so the computer only waited, and the Kailash paired, sat
  silent and was dropped after 8 s, link after link (André's Kailash on the X230).
- The computer (Linux and Windows) now sends the same request, byte for byte as in the 7R
  capture, when a watch has said nothing for 2 s after subscribing. A watch that speaks first
  gets nothing new. Seen working on André's Kailash on the X230 (2026-11-26, the helper run from
  the source tree): linked, the request went out 3 s after subscribing, and the watch answered
  with its hello.
- The automatic plan sync no longer runs on a Kailash. On that first link it had sent the
  Kailash an App Zone read and a "Today" card write, both refused by the watch, so nothing
  changed on it. The Kailash has no training plans (its memory map declares no TrainingProgram
  region). The desktop's Sync to watch is greyed out for it, the backend refuses both plan
  requests, and Android's Sync to watch says so and sends nothing.

## 2026-11-26: 0.2.68 in short: what to know before you update

Every change since 0.2.67 is listed in the sections below. Before you update:

1. **Android and iOS: a watch with many moves syncs again** (GitHub #26). Every move was
   downloaded again at every sync, and one damaged page of the move list crashed the app. Both
   are fixed. The desktop was not affected.
2. **Desktop sport modes on the Ambit3, Vertical and Traverse:** creating or deleting one no
   longer reports "not confirmed" when the watch was written, the Multisport button offers the
   watch's sport modes as legs, and sport modes and multisports can be deleted, as on Android.
3. **Ambit1 and Ambit2: much more can be changed from Sommet,** on the desktop and Android:
   a sport mode's settings and displays, creating and deleting sport modes, creating a
   multisport (Ambit2 and 2S), removing a route (the last one too), and on the desktop Copy to
   watch and a Suunto App on an Ambit1 sport mode. These are built from SuuntoLink's own
   recorded changes and come out byte for byte the same; none of them has been seen on a real
   Ambit1 or Ambit2.
4. **Steps and ascent:** daily steps from the Ambit3 Vertical, the Traverse and the Traverse
   Alpha, and the Vertical's ascent history (week, year, total) on the Health page.
5. **Kailash: 20 more settings,** desktop and Android, and Android writes a Kailash setting
   as that one entry. Android now shows the compass declination in degrees, as the desktop.
6. **Not yet seen on a real watch.** These are checked with tests, not on the watch itself yet:
   - everything under 3 above;
   - steps and ascent on the Vertical, Traverse and Traverse Alpha;
   - the 20 new Kailash settings;
   - Apps on Android for the Traverse and Traverse Alpha.

---

## 2026-11-26: Found in the review before 0.2.68

- **Android, Kailash: the compass declination is shown and typed in degrees,** as on the
  desktop. The watch keeps it in radians; Android showed that number as degrees and wrote a
  typed 12 as 12 radians.
- **Ambit1/2: removing a route whose name has 16 characters takes its waypoints with it.** A
  waypoint holds 15 characters of its route's name, so such a route (SuuntoLink can make one)
  left its waypoints behind, shown as a route again.
- **Desktop Testing mode: a display edit no longer reaches a real Ambit1/2** that is plugged in
  or pinned. It changes the practice copy, as every other edit there.
- **Ambit1/2: a sport mode can't be renamed to a name another mode or multisport has,** desktop
  and Android, as when creating one. Every later change finds a mode by its name.
- **Ambit1: turning HR limits on with both limits at 0 is refused** with the reason, desktop and
  Android. The Ambit1 has no on/off for them, so it said done and nothing changed.
- **Ambit1/2: when the watch doesn't keep a sport-mode write, the sport modes as they were are
  written back,** desktop and Android, as route removal and app install already did.

---

## 2026-11-26: Ambit2 multisports, Adventure Racing, Ambit3 delete on desktop and Ambit1 Suunto Apps (watch-protocol/10)

Nothing here was seen on a real watch: it is checked against SuuntoLink's own captures, its
own code and by tests only.

- **Create a multisport on an Ambit2 or 2S, desktop and Android.** A name, Multisport,
  Triathlon or Adventure racing, and 2 to 6 of the watch's sport modes in the order you pick
  (the factory Transition among them). Two multisports at most, inside the 10 sport modes, as
  SuuntoLink. The Triathlon SuuntoLink made in its Ambit2 capture comes out byte for byte. A
  multisport is still not changed after it is made: no capture shows that. The Ambit1 and the
  Ambit2 R have no multisport.
- **Adventure Racing, Triathlon and Multisport in the Ambit1/2 create list, desktop and
  Android.** SuuntoLink offers them as ordinary sport modes on these watches, and both of its
  captures make an Adventure Racing mode that way. The desktop list on this family is now
  SuuntoLink's own list, so sports it does not offer there are gone from it.
- **Desktop: Delete for sport modes and multisports on the Ambit3, Vertical and Traverse,** as
  on Android, with the same question first and a copy of the watch's sport modes saved before
  the write. The Delete link shows only where SuuntoLink allows one. The desktop's create and
  delete on these watches always reported "not confirmed", even when the watch was written:
  fixed. The Multisport button now offers the watch's sport modes as legs (it offered none).
- **Ambit1/2 sensors: the "any sensor" flag follows SuuntoLink's rule, desktop and Android.**
  When the HR belt or a pod is switched on a sport mode, the flag SuuntoLink sets whenever a
  sensor is used is now set or cleared to match (André's choice). Before, it followed the belt
  only, so turning the belt off with a pod still on cleared it on the Ambit2. Every recorded
  SuuntoLink change still comes out byte for byte.
- **Ambit1: put a Suunto App on a sport mode (desktop).** From the Suunto Apps part of a row's
  picker, on the bottom row of a 3-field display, one app per mode, as SuuntoLink's two
  captured installs do; both come out byte for byte. A second app is written only in the case
  SuuntoLink's capture shows; otherwise Sommet says why. Removing an app is not offered: no
  capture shows it. Apps on the Ambit2, 2S and 2R are refused: no capture writes them.

---

## 2026-11-26: Create and delete Ambit1/2 sport modes, and Copy to watch for this family (watch-protocol/10)

Nothing here was seen on a real Ambit1 or Ambit2: it is checked against SuuntoLink's own
captures and by tests only.

- **Create a sport mode on an Ambit1, Ambit2, 2S or 2R, desktop and Android.** It gets what
  SuuntoLink gives a new mode of that sport on that model: its pods, GPS and recording rate and
  alti-baro from SuuntoLink's own table, SuuntoLink's starting displays and, on the Ambit2
  family, a menu entry. The four creates in SuuntoLink's captures (three on the Ambit1, one on
  the Ambit2) come out byte for byte. Ten modes at most, counted the way SuuntoLink counts them.
- **Delete a sport mode, or an Ambit2 multisport, desktop and Android.** As SuuntoLink: not the
  last one, not a mode a multisport uses, not a mode with no menu entry of its own (the factory
  Transition). Deleting a multisport also removes the modes only it used, as the capture shows
  for the Triathlon. A copy of the watch's sport modes is saved first. The desktop gets a Delete
  link on those modes, and the refusal the watch gives is shown under the list.
- **Copy to watch between two Ambit1/2 watches (desktop).** POIs and routes use this family's
  own readers and writers, also between different models; settings and sport modes only
  between two watches of the same model. Sport modes are not copied when their displays show a
  Suunto App, because apps are not copied on this family yet. Swim styles are not read on these
  watches. Android has no Copy page.

---

## 2026-11-26: Ambit1/2 displays on both apps, and the Ambit2's multisports (watch-protocol/10)

Nothing here was seen on a real Ambit1 or Ambit2: it is checked against SuuntoLink's own
captures and by tests only.

- **Desktop: Ambit1 display edits now use the same writer as the other sport-mode edits.** They
  used to write 8192 bytes and no commit tail, which the watch drops after a reconnect. A new
  display was also copied from another display on the watch, not built the way SuuntoLink
  builds one. They now write the region's first 10240 bytes and the commit tail, as SuuntoLink
  does.
- **Desktop: display edits on the Ambit2, Ambit2 S and Ambit2 R.** Add a display, remove one,
  change its layout, and change what a row shows, as on the Ambit1. Each change was replayed
  against SuuntoLink's own writes. The Ambit2 capture has four adds, one removal and three row
  changes. The Ambit1 capture has five adds, two layout changes and three row changes. The
  display records are the same on both watches: a removal is seen only on the Ambit2 and a
  layout change only on the Ambit1.
- **Android: an Ambit1/2 mode's displays are shown**, as on the Ambit3 (before, none were
  shown), and a row can be changed. The bytes are the same as the desktop's.
- **The Ambit2 and Ambit2 S show their multisports** (the Triathlon in the capture), on both
  apps, because SuuntoLink's own record says these two watches have multisport. The Ambit1
  and Ambit2 R do not. The list is read only: no capture shows how SuuntoLink creates or
  edits a multisport, so the Multisport button stays hidden on this family.
- The desktop now finds an Ambit1's own screens the way it does on the other watches: by the
  display's type. The old rule gives the same answer on every captured Ambit1 region.

---

## 2026-11-26: Ambit1/2 sport-mode edits on desktop, and removing an Ambit1/2 route (watch-protocol/10)

Nothing here was seen on a real Ambit1 or Ambit2: it is checked against SuuntoLink's own
captures and by tests only.

- **Desktop: Rename, Autolap, HR limits and pods now work on an Ambit1/2.** They went to the
  Ambit3 tools, which cannot reach this family. They now write the same bytes as the Android
  app: the sport-mode region as read, with that mode's fields changed. Both apps write
  the first 10240 bytes of the region, which is what SuuntoLink writes on both watches.
  Each field change was replayed against SuuntoLink's own writes (Ambit2: 16 changes and a
  rename; Ambit1: 14 changes and a rename). The one difference is a time stamp SuuntoLink also updates; Sommet
  keeps it as read.
- **Ambit1 sport modes on Android were read and written at the Ambit2's places.** The Ambit1's
  settings record is shorter, so the pods came from the GPS interval and an Autolap edit
  changed the low HR limit. Both apps now read and write each watch at its own places.
- Matching SuuntoLink: turning HR limits off sets them to 0 (on the Ambit1, 0/0 is the only
  way to say "off"). The Ambit2's HR belt is two bits, and both are now switched together.
  Renaming an Ambit2 mode also renames its entry in the watch's mode list. The desktop shows an
  Ambit2's stored HR limits (they read 0) and keeps pod bits that have no checkbox.
- The interval timer on an Ambit1/2 is refused with a message on the desktop, as on Android.
- **Removing a route from an Ambit1/2**, desktop and Android (the desktop hid the button;
  Android showed it and then failed). The route region is written again without that route,
  with the other routes kept byte for byte. Then the waypoint list is written again without
  that route's waypoints. Copies of both are saved first. No capture shows SuuntoLink removing
  a route: the bytes follow the captured region layout and the route-send and POI-remove
  writers. A watch's last route can be removed too (André's choice): the route list is then empty, the same bytes Sommet builds for an empty list; no capture shows an empty route list.

---

## 2026-11-26: The Ambit3 Vertical's ascent history on the Health page (watch-protocol/10)

- **Health shows a Vertical's own ascent views**, desktop and Android, read with its daily steps
  (the same read-only DeviceHistory read): Week ascent (today and the 6 days before), This year,
  Total ascent with its hours of climbing, and the ascent since the user's last reset on the
  watch. From the Vertical 1.1.22 program (read and run on the PC's MSP430X core,
  sommet-builds/vertical-ascent-re/FINDINGS.md): metres and seconds, every record oldest first;
  a move's ascent counts once its log is saved, or at midnight. Not yet seen on a real Vertical.
- The same research found the Vertical's step days in the right order (unlike the Kailash), and
  that a day without steps reads 0 on a Vertical, not "no count".

---

## 2026-11-26: More Kailash settings, and Android writes one Kailash setting at a time (watch-protocol/10)

- **Kailash: 20 more settings**, desktop and Android: notifications off, GPS position format,
  compass declination, button lock, GPS time keeping, the vertical speed unit (per minute or
  per hour), which views show (exercise compass, ABC compass, stopwatch, swimming drill,
  countdown timer, activity tracking, alti-baro, step counter) and the six shortcuts. All are in
  the Kailash's own settings list and in the settings it sends; "notifications off" is what
  Suunto's 7R app itself sets. Not yet seen written on the watch. Left out: the daily alarm,
  dual time and daylight saving (set on the watch), and GPS background mode (not in the
  settings the watch sends).
- **Android writes a Kailash setting as that one entry**, as the desktop has since 2026-08-10
  (André's Kailash merged such a write and kept every other setting). Before, Android wrote the
  whole settings list back, which also re-sent the paired phone's pairing record and its keys.
- A comment in the Android settings code no longer gives the home location decoded from a
  Kailash capture.

---

## 2026-11-26: Android and iOS: many moves on the watch (GitHub #26)

A user with an Ambit3 Peak: reading the watch took very long on Android, which then could not
reach the watch, while the desktop could. Three causes, found in the app's own move download
(libambit, shared by Android and iOS) and fixed:

- **Every move was downloaded again at every sync.** openambit reads a move again whenever the
  watch calls it "not synced", even when the phone already has it. Suunto's apps mark moves
  synced (SuuntoLink captures: 71 of 71, 147 of 150); Sommet does not unless asked, so on a
  watch only Sommet syncs every move stayed "not synced". With 30 moves that is about 3 MB,
  15 to 20 minutes over Bluetooth, at every sync. A move the phone has is now skipped, as on
  the desktop.
- **One damaged page of the move list crashed the app.** The list comes in pages of six moves
  (twelve pages for 71 moves in a SuuntoLink capture). A page that failed freed memory twice,
  and the read reported success with no moves. A page is now asked again up to four times, as
  the desktop does; if it never comes, the read ends with an error.
- A damaged flash piece of a move was already asked again since 0.2.67 (four tries).

New test `tools/test_android_move_read.py` builds the app's own Ambit3 driver with gcc and runs
it against a fake watch. It uses made-up pages with lost replies, the saved logs of a Traverse
(37 moves, one past the end of its region) and a Peak (5 moves), and the twelve real pages of
SuuntoLink's capture of a Peak with 71 moves. The moves match the desktop's reader, and the
unfixed code fails it (the crash, and the moves read again). Not yet seen on a real watch with
many moves.

---

## 2026-11-26: Daily steps from the Ambit3 Vertical, the Traverse and the Traverse Alpha (watch-protocol/10)

André: "go but i think ambit 1 and 2 series don't have steps, check first on spec sheet and if
needed on firmware".

- **Vertical, Traverse and Traverse Alpha now give their daily steps**, desktop and Android.
  They keep the same 30 daily counts as the Peak in their DeviceHistory, under their own entry
  numbers (Vertical: query 0x96, steps 0x13a, time 0x13c; Traverse and Alpha: 0x8b, 0x105,
  0x108). The desktop finds every number by name in the watch's own settings list, now over
  Bluetooth too (a Vertical read by Bluetooth used to be asked with the Peak's numbers). Android
  has a table per model made from the same lists, which a desktop test checks against them;
  before, Android read a Vertical with the Peak's numbers and showed nothing. The Traverse has
  no Activity display, so it gives steps only. Not yet seen on a real Vertical, Traverse or
  Alpha; no capture holds their reply. If their record isn't 30 days long, the read refuses
  rather than show wrong dates.
- **Ambit1 and Ambit2: no step counter, confirmed.** The 2013 Suunto catalogue's Ambit spec
  sheet has none, nor do the Ambit and Ambit2 user guides, and the watch programs have no step
  counter (the Ambit2's only "Step" strings are its first-use wizard's; the Ambit3 Peak's
  program has appStepCounter and "k steps").
- The Kailash keeps its steps as timeline samples (sml.TimelinePart), which Suunto's own 7R app
  never reads in our captures. Not read yet.

---

## 2026-11-25: Per-model limits checked against the evidence, first fixes (watch-protocol/10)

André: "why don't you check and do it all for all devices?". Every place Sommet refuses or
hides something per watch model was checked against the captures, the watches' settings
lists, SuuntoLink's own code and the firmware. First fixes:

- **Apps on Android for the Traverse and Traverse Alpha**, as on the desktop. They have the
  Apps engine and region, and the app install takes the region's place from the watch's own
  memory map. Not yet seen on a real Traverse. Planned moves still can't go to a Traverse: it
  has no TrainingProgram region, and the builder says so.
- **No alti-baro profile on the Ambit2 S and Ambit2 R**, desktop and Android. They have no
  barometer, and SuuntoLink's capability record says false for both. The row is left out and a
  write is refused.
- **A Kailash no longer gets an "On the watch" source in Routes** on the desktop, and no
  failing settings read behind it. It has no routes. The old Ambit1/2 branch it fell into
  had been unused since the Ambit1/2 got real routes. Android already did this.

---

## 2026-11-25: 0.2.67 in short: what to know before you update

Every change since 0.2.66 is listed in the sections below. Before you update:

1. **Linux: pairing a watch by Bluetooth no longer asks for your password or switches
   Bluetooth off**, so a Bluetooth mouse or keyboard stays connected. Sommet finishes the
   pairing on the watch by itself in its first session, on every model with Bluetooth (seen on
   an Ambit3 Peak).
2. **The light library comes on by itself.** If you use Sommet Sync or intervals.icu, the first
   time 0.2.67 opens it clears from this computer or phone the tracks and original files (FIT)
   of activities older than 90 days that your server already holds. Every activity stays in
   your list, and an older one loads its map and file from the server when you open it. To keep
   everything on the device from then on, set **Keep on this computer** in Settings → Database
   (Android: **Keep on this device** in Settings) to **Everything**.
3. **Moving Sommet Sync to another server works.** Point Sommet at the new address (Settings →
   Database) on each device and it sends everything to the new server. Older tracks and FIT
   files that were kept only on the old server are copied from it first, at each sync, so keep
   the old server running until Settings no longer lists any still on it.
4. **Not yet seen on a real watch.** These are checked with tests (and the emulated watch where
   there is one), not on the watch itself yet:
   - removing a POI on an Ambit1 or Ambit2, and their POI and GPS data writes without the
     "mark as synced" step;
   - the new POI types on the Traverse and Traverse Alpha;
   - Android keeping the watch's POIs when it sends or removes a route;
   - setting a Kailash's clock from Android;
   - finishing a Linux Bluetooth pairing over the cable (over Bluetooth it is seen on the Peak),
     and finishing one on a Kailash, Traverse, Traverse Alpha, Vertical, Sport or Run.

---

## 2026-11-25: Moving Sommet Sync to another server (sync/14)

André: "still fix" (before 0.2.67). Each install remembered what it had sent per install, not
per server: pointed at a new server, it sent nothing it had sent before, and the light library
(sync/13) had already left older tracks and FITs only on the old server.

- **Another server address starts again.** Desktop (`ActivityService::setSommetSync`) and
  Android (`setSommetSyncCfg`): when the address changes (a trailing slash or a new token alone
  is not a change), the pull cursor, the sync ledger, the pushed tracks and FITs, the sent
  deletions and the gear cursors are cleared, so the next sync pulls everything from the new
  server and sends everything this device holds. The route and POI libraries keep their state
  per server (`tools/library_sync.py`, Android `LibrarySync`). A new address for the same
  server costs one full send and loses nothing.
- **Older tracks left on the old server are copied back first.** At the move, the tracks the
  light library kept only on the server, and the FITs dropped here once the server had them,
  are listed (not intervals.icu imports, which come back from there). Each sync first fetches
  them from the previous server with its saved address and token, keeps them as ordinary local
  ones, and the push sends them to the new server. A 404 drops the item; a server that doesn't
  answer leaves the rest for the next sync. Settings says how many are still only on the
  previous server (desktop and Android); the desktop's sync banner says "Copying older
  activities from your previous server". Android keeps the activity's id with each item
  (`sommet.sync.rescue`) and lists a track only if the old server had confirmed holding it; an
  opened older move's cached track becomes a kept one at the move. The light library trims
  nothing while a copy is going on. Going back to the first server ends
  the copy. When the list is empty the previous server's address and token are forgotten.
- Pre-release review fixes: a server change saved while a sync runs waits for it to end (that
  sync would write the old server's cursor and sent lists back). Settings has **Forget the
  previous server**, with a confirm step, for an old server that is gone: those activities keep
  their details but no longer show a map or file kept on a server. An item the old server
  doesn't have (404, or no points) stops showing as kept on a server. Turning sync off keeps
  the list too, and Settings then says to set up a server again. intervals.icu imports are left
  out of the copy only while intervals.icu is connected, on both apps. Android sends a copied
  FIT that has no Track, and an error while listing what to copy no longer stops a new address
  from being saved. The desktop note reads "1 older activity" for one, in the warning style.
- Not covered: a route or POI deleted before the move was already forgotten once the old
  server had the deletion, so it is not sent to the new one; a device that still holds it can
  bring it back there.
- Desktop, tried with the built app against two test servers (tools/sommet_sync_devserver.py) in
  a sandbox, with 88 made-up activities: on server A, 41 older tracks and 10 FITs were left only
  there; moved to B, Settings said "41 older activities are still only on your previous
  server", one sync copied them, and B held the same 89 files as A, byte for byte, plus all 88
  activities; the notice and the old address and token were then gone. Moved again to an empty
  server with the previous one down: everything on the computer was sent, the 41 waited, and
  once the old server was back one sync finished it, byte for byte again. After the review
  fixes, the same test again on the new build, plus Forget: with the old server down, **Keep**
  changed nothing and **Forget** cleared the list, the old address and token and the 41 "kept on
  a server" marks, all 88 activities still there (this run also found the Settings page failing
  to load over a QML property named `left`, fixed before the release). Android: 15 tests (move
  detection, a move during a sync, copy outcomes, Forget, the notice texts, a whole sync after
  a move with the old and new tokens). Not yet tried with a real second NAS or on the tablet.

---

## 2026-11-25: Linux: pairing a watch by Bluetooth no longer touches the computer (watch-protocol/09)

André: "linking a watch should never affect the system", then "b".

- **No password, no adapter switched off.** Until now a first pairing on Linux asked for the
  password and turned Bluetooth privacy on for it, which switched Bluetooth off and on and dropped
  a Bluetooth mouse (X230, 2026-11-25). That step is gone.
- **Why it was there, read properly.** With privacy off the Linux kernel gives the watch no
  identity while pairing (net/bluetooth/smp.c). The watch stores the pairing with address
  00:00:00:00:00:00 and an empty identity key; at the next link drop its Bluetooth chip (nRF51,
  app 2.1.9) reads that as "no pairing" and drops the key, and the watch refuses the computer.
- **What Sommet does instead.** After a pairing made with Sommet's code box, the watch's first
  session gets this computer's adapter address and a new identity key written into its pairing
  record (`tools/ble_bond_fix.py`, settings write 0x1101; the watch's own key is kept). Over
  Bluetooth, two tries per link; else over the cable once that watch is plugged in. Until it
  has worked Home says "The watch may not reconnect to this computer by itself. Plug it in by
  cable and Sommet will finish setting it up." Forget ends it.
- **The Settings switch stays, as a fallback**, renamed "Keep Bluetooth privacy on", off by
  default, for a watch that still forgets the computer. Its password window now describes only
  that; the next use removes 0.2.66's pairing script from `/usr/local/libexec/sommet/`.
- **The Kailash is covered too.** Its settings (firmware 2.0.5) have the pairing list but no
  Pods list, which the fix used to find the phone's record, and it stopped on the Kailash with
  an error (found in the review before 0.2.67). Now the phone's record is found by its own id.
  Suunto's 7R app captures of a Kailash (`kailash7rpair`, `kailash7rsettingschange`) show one
  record, in the Peak's layout, with an id ending in the phone service 0xF000. The write carries
  that one entry with the read's own header, the shape a Kailash was seen to merge on
  2026-08-10. The Kailash's Bluetooth chip program is byte-identical to the Peak's, as on the
  Vertical, Traverse and Traverse Alpha, so the chip behaves the same. Not yet seen on a real
  Kailash. A watch whose settings had no pairing list at all, or a Kailash holding more than one
  pairing record (never seen), is left alone, and Home points to the Settings switch. The fix
  only uses the watch's own settings layout, never a stored one of another model. A pairing record without a key is never taken for a good one:
  Home says to Forget and pair again. With the system's privacy kept on there is nothing to
  complete.
- Seen on André's Ambit3 Peak (firmware 2.4.17) on 2026-11-25, by hand first: the record read
  back as the zero record, the write was answered over Bluetooth, and after a real link drop the
  watch came back within a second with no code, the mouse connected throughout. Then the
  automatic path (18:16-18:18): André pressed Forget and paired again; Sommet wrote the record
  by itself 12 s after the code, with no password window; after a real link drop the watch came
  back within a second with no code. The fix's cable route, the Kailash, the Traverse and the
  Traverse Alpha are not seen yet.

---

## 2026-11-24: Position by Wi-Fi, place fields only with Manual, Forget on Linux

- **Wi-Fi** (André: "can't we also know aprox location by wifi?", then "1 a"): a switch in
  Settings > Weather, off until turned on. The strongest Wi-Fi networks around (at most 20, not
  those ending in `_nomap`, no made-up addresses) go to BeaconDB, an open database. The GPS wins
  when it is finer. The internet-address lookup now asks BeaconDB first, with no Wi-Fi data:
  about 10 km from home for the owner's line, where the previous service named a city at the
  other end of the country.
- **Manual only when chosen** ("on the tablet when I click apply it switches to manual"): the place
  search, latitude, longitude and Apply show only with Manual, on both apps.
- **Linux password window** ("it just says some code"): the first password also installs a polkit
  description of Sommet's two Bluetooth scripts, so the window then says why it asks. Sommet's own
  step text is shorter too. *Replaced on 2026-11-25: pairing asks for no password any more (see
  above); only the Settings switch "Keep Bluetooth privacy on" still asks for one.*
- Only checked without a watch and in a test window; the polkit window is not seen yet.
- **Forget on Linux removed nothing** (André: "forgetting on app doesn't delete from system").
  Inside the Linux download, bluetoothctl did not start at all (the package's own GLib: "undefined
  symbol: g_string_free_and_steal", P5Q). Sommet listed no paired watch, so Forget had nothing to
  remove, and a start with a watch already paired was taken for a new pairing and asked for the
  password. System programs (bluetoothctl, notify-send, busctl) now start without the package's
  library paths (`tools/system_env.py`). Seen on the P5Q with the package's libraries: the old way
  fails, the new list finds the watch.

---

## 2026-11-23: The weather's place: the device's position, and a place set by hand is kept

André: the forecast was for the wrong city. The place came from the IP address, and the lookup
placed his home line at the other end of the country, so Home's forecast was for there too.

- **Android:** the weather uses the device's position (the live one, else the last it had), and
  the IP address only without either. It never asks for the permission from Home; the POIs
  page does. The position is **rounded to 0.01 degree (about 1 km)** before it goes to Open-Meteo
  and OpenStreetMap's place names.
- **Both apps:** a place set by hand in Settings → Weather is saved and wins after a restart (it
  was lost at every start). Choosing "This device" / "This computer" forgets it.
- **Desktop:** Settings → Weather gets the place search, so a town can be picked by name.
- Seen in the desktop test window (scratch settings): a saved place loads after a restart, Apply
  saves it, "This computer" removes it. Android type-checks and runs; a saved place and a live GPS
  fix were not seen there yet.

## 2026-11-23: The menu button on Activities no longer rebuilds every card's map

André's speed test on the P5Q: no stall on Home, and on Activities about 0.7 s per click (29
stalls of 256 to 543 ms in 10 clicks).

- `MapView`: the tile list is built from which tiles are on screen, not from the map's position. It
  was destroying and recreating every tile each time the map moved or changed width by one
  pixel, on every map of the app.
- `Main.qml`: the page follows the menu's width once the menu has finished sliding (220 ms),
  so a page is laid out once per click and not on every step.
- `SOMMET_STALL_LOG=<ms>`: a value of 20 or more is the limit (a faster PC needs a finer one).
- Measured on the X230 with 88 made-up activities, no map tiles, 12 clicks, stalls over 30 ms:
  240 ms per click before, 114 ms after. Not yet measured on the P5Q.

## 2026-11-23: POIs: one map to look at them and to add one

André: "integrate the idea of the map + list but we take the map where we already have to add
poi...also make it dragable and zoomable like all others". He chose it from a working mock.

- **One card, one map, one list**, on desktop (`PoisPage.qml`) and Android (`PoiScreen.tsx`). The
  separate Add POI and Import cards, their second map and the Map/List switch are gone.
- **Adding:** a double-click or double-tap, right-click > Point here (desktop), or + Add POI (the
  middle of the map) puts an orange pin, and the form opens beside the map. The pin can be
  dragged. Save and Send close the form, and a saved POI is shown marked in the library.
- **Moving the map:** as the other maps (drag, wheel after a click, pinch, hold then drag on
  touch, + and −), plus **All**. `TrackPreview` gets `draft`, `onDraftMove`, `controls`,
  `centreRef` and `onlyPointZoom`; one POI alone now opens at street level instead of a country.
- **The list:** a line shows icon, name, type and position. Its actions open when it is clicked.
  **Find in this list** narrows the list and the pins. The list scrolls in its own pane.
- Desktop notes appear over the bottom of the map: in the page's flow, a note hiding by itself
  moved every line under the pointer.
- **Where it opens** (André: "can we make the map appear on the tablet location?"). Android: the
  device's position (`DeviceLocationModule`, `services/DeviceLocation.ts`), asked once, with a
  blue dot; it stays on the device. `ACCESS_FINE_LOCATION` is no longer limited to Android 11
  and below, and `ACCESS_COARSE_LOCATION` is new. Until there is a fix, or without permission,
  and on the desktop (no GPS): the weather place. A target button comes back there; **All** fits
  every POI. On the desktop the view now stays put when the list changes.
  Android remembers the last real position and listens up to 60 s: the weather place comes from
  the IP address, which can name the wrong city.
- Seen in the desktop test window (made-up POIs, scratch home, no map tiles): pick, double-click,
  pin drag, map drag, name and save, Find, narrow window. Seen on the tablet with André's own
  library (nothing saved): + Add POI, pin drag, hold and drag, zoom, line tap, double-tap, Cancel.
  NOT seen: a Send to watch from the new form on a real watch (it calls the same send as before).

## 2026-11-23: Android: "Forget Bluetooth device"

The desktop has had it since 2026-09-26; on Android a paired watch could only be removed in
Android's own settings (André: "q2 yes").

- Home: a **Forget Bluetooth device** button next to Pair while no watch is linked, a **Forget**
  chip next to Pair while one is. One paired watch goes straight to the question, several show
  a list first. The activities stay.
- `AmbitBleModule.forgetBondedWatch(address)`: only a paired watch by `listBondedWatches`' name
  rule, so a headset or mouse is never touched. It ends the link or standing reconnect to that
  watch first, then calls `removeBond` (not public API, through reflection) and waits for
  Android to confirm. If Android refuses, Home says so and offers its Bluetooth settings.
- Type-checked, and the package builds. NOT tried on the tablet: removing a pairing is what
  the button does, so the first real press is André's.

## 2026-11-23: Windows: pairing is left to Windows' pop-up; Forget reaches Windows

André, P5Q Windows: "it stops after putting the pin", and "there is a button to remove paired
devices but afaik it doesn't remove them from windows".

- **Pairing.** Typing the code in Sommet has never worked on Windows: every time Sommet started
  the pairing itself (custom pairing), Windows answered FAILED (19) as it got the code
  (2026-11-21 15:17, 15:29, 15:39; 2026-11-23 18:40, 18:42). The one pairing that worked
  (2026-11-21 15:45) is the one where Windows' own pop-up started first and Sommet's attempt got
  OPERATION_ALREADY_IN_PROGRESS. Which came first was a race. `ble_server_win.py` no longer
  starts a pairing: with the link up it waits up to 90 s for Windows' pop-up to finish
  (`wait_for_windows_pairing`), and says what to do if it does not. Why Windows refuses the
  custom pairing is not known.
- **Forget.** `bt_bonds.py` knows Windows now (WinRT): it lists the Suunto watches Windows is
  paired with and removes the one chosen, from Windows itself. Before, the list held no
  watch on Windows and nothing was removed. Anything that is not a Suunto watch is neither
  listed nor removable. A Magene Sommet remembers is still offered, as before.
- `tools/test_bt_bonds_windows.py` (WinRT faked). Seen on the P5Q: the real list answers (empty,
  as Windows holds no watch now). NOT seen: a pairing through the pop-up with this code, and a
  real removal.

## 2026-11-23: Ambit1 and Ambit2: no "mark as synced" before POI and GPS data writes (watch-protocol/01)

André: "q3 yes", after the firmware said what the captures and Suunto's own code already
did (the per-model table is in watch-protocol/05).

- What it was: openambit sent 0x0b1b before a waypoint write and before a GPS orbit write and
  called it "write_start" ("Really!? Just a guess..."). It is Suunto's MarkLogsSynced. On an
  Ambit2 it sets byte 7 of every logbook record, so every move reads as already downloaded,
  at each POI write and each GPS data update (Duck 2.0.16: handler 0x19946, branch 0x19F06,
  routine 0x43002). An Ambit1 has no such command (Bluebird 2.5.7: handler 0x1547C has no
  branch for it) and answers with an error libambit ignores.
- Removed in seven places. Desktop: `ambit_legacy_cli.c` (waypoints-restore),
  `openambit_libambit/device_driver_ambit_navigation.c`, `device_driver_ambit.c` (Ambit1/2
  orbit write), `device_driver_ambit3.c` (orbit write, not reached by the app). Android:
  `jni_bridge.cpp` (legacy waypoints), `libambit/device_driver_ambit.c` (orbit write),
  `device_driver_ambit_navigation.c` (no caller). A waypoint write is now 0x0b04, then one
  0x0b05 per point; an orbit write starts at its header read.
- Evidence it is not needed: SuuntoLink writes waypoints and orbit data to an Ambit1 with no
  0x0b1b in the whole capture (`zzambit1full.pcap`: 0x0b04 at frame 3899, 140 x 0x0b16 from
  frame 155). On the Ambit2 SuuntoLink sends it once, right after downloading a move (frame
  113021 of `ambit2_suuntolink_settings_sportmodes.pcap`), not per waypoint write.
- The desktop helper and the Android package build; `test_legacy_poi_remove.py` and
  `test_legacy_route_send.py` pass. **NOT seen on a real watch.** There is no capture of an
  Ambit2 taking a waypoint or orbit write in a session without 0x0b1b, so this one needs
  André's Ambit2: write a POI, update the GPS data, see both arrive; the Ambit1 the same if
  at hand. Ambit2 S and Ambit2 R: no firmware here, same code path, not looked at.

## 2026-11-23: Pairing: no list when there is only one kind of device to pair

André: "aren't we overcomplicating? tell me why we need ... a menu to select device". The
list is needed when more than one kind is switched on (a watch pairs the other way round
from a bike computer). With one kind there is nothing to choose.

- Desktop (`HomePage.qml`): the Pair button calls `pairDialog.startOrChoose()`: one entry
  that can start now starts directly; more than one, or one that cannot start (a watch
  already connected), opens the list as before. The entries moved from the Repeater's model
  to `pairDialog.choices`. Home's own step-by-step lines guide the watch pairing either way.
- Android (`HomeScreen.tsx`): `openPairing()`: the watch pairing starts directly unless the
  Magene is switched on, then the menu shows as before.
- Checked: the staged QML has no syntax error, the Android screen type-checks. NOT seen in
  a running app yet.

## 2026-11-23: POIs and the Kailash clock: desktop and Android send the same (watch-protocol/05)

The last differences between what the two apps send, each checked first against Suunto's own
traffic and the watch programs (evidence in the ticket; scripts in
`sommet-builds/re-small-ones/`). André: "go for all".

- **POI add, desktop over Bluetooth: no device-info question per add.** `write_nav._pid()`
  takes the model from the hello the link already holds; it asked 0x0000 twice for one add.
  Suunto asks it once per connection. An Ambit3 add is now count, write, count. (A Traverse
  is still asked for its firmware by the field-list reader: its entry number changed with it.)
- **POI limit: 250, on both.** SuuntoLink's number, the watch programs' (a write only fills
  the first of two lists of 250) and the emulated Peak's (adds 251 to 254 answered, not
  kept). Desktop: `ambit_format.POI_MAX`; `ble_pois.add_poi()` and `write_nav.run_addpoi()`
  refuse before a byte with "The watch already holds N POIs and keeps at most 250". Android:
  the add check compares with 250 (`AMBIT3_POI_MAX_ADD`), it was 500 and could never stop an
  add. Until now the 251st add ended as "the watch did not keep the POI".
- **Unknown POI type number, desktop: the watch's plain type** (17 "Waypoint", 26 on a
  Traverse), as Android always did and as SuuntoLink's own table does for the types an Ambit3
  lacks. It was an error. An unknown type NAME is still an error.
- **POI remove, desktop: the list is read a second time** right before it is emptied and must
  be byte for byte the first read, else nothing is written ("The POIs on the watch changed
  while removing"). Android's remove always did this. Suunto reads once; the second read
  guards a POI saved on the watch itself in between, and costs one list read.
- **Kailash clock, Android: one message.** The second push (entry 0x48) is gone. 0x48 is
  `sml.DeviceLog.NextTime`, the travel log's "samples taken" mark; the 7R app sends it after
  each travel-log read, not with the clock. Sent with the clock it may have made the watch
  stop offering a track the app holds only in memory (inferred, not proven).
- A wrong comment corrected: SuuntoLink does write the long `55 ff` POI entry.
- Tests: `test_traverse_poi_link.py` (the hello, the limit, the plain type),
  `test_poi_store.py` (two reads, the refusal). NOT seen on a real watch yet. To see: on a
  Peak over Bluetooth from the desktop, one POI add (count +1, its icon), one with type 40
  (shows as Waypoint), one remove (the others unchanged); on a Kailash from the tablet, Sync
  time sets the clock, and a recorded track is still offered on the next connection.

## 2026-11-23: The scale is listened for while the Weight page is open (watch-protocol/08, D)

André's choice of three ("1 a"): not for as long as Sommet is open, but when a weigh-in is
likely. Desktop, every system.

- `ScaleListener.want(seconds)` / `wanted()`: the listener scans only until the time last
  asked for (10 s to 15 min a request). `start()` asks for 5 minutes, so a scale set up
  earlier is heard for 5 minutes after Sommet starts. Outside that it makes no scan and
  holds no connection to BlueZ; its thread waits. `status()` has `scanning` next to
  `listening`.
- `POST /api/scale/want {seconds}`; it starts nothing, so a listener the user stopped stays
  stopped. `WeightService.scaleWant()`; the Weight page sends it every minute while it is
  shown (150 s each time).
- Words: Settings → Connections and the scale dialog say "On: listens while the Weight page is
  open" when it is on and not scanning, "Listening" while it scans.
- A weigh-in with Sommet open on another page, more than 5 minutes after start, is no longer
  recorded. That is the price of the choice, and is in the how-to.
- Android is unchanged: it hears the scale while the app is open, and has no BlueZ.
- Tests in `scale_service.selftest()` (nothing before `want`, bursts during, connection closed
  after; the limits).
- Seen in the test window (the built app, scratch home, a made-up scale, state read every
  10 s): scanning from start to 293 s, off at 303 s; Weight page opened at about 320 s,
  scanning again from 324 s and its chip reads "Listening"; back to Home at about 385 s,
  scanning until 526 s, off from 536 s (the page's last request plus 150 s)
  (`sommet-builds/layout-test/run/sw-status.log`, `shots/sw-02-weight.png`). BlueZ itself was
  not reachable from that test's own network space, so no scan ran there; the real scans
  were seen separately (the entry below).
- NOT seen yet: a real weigh-in.

## 2026-11-23: Linux: the scale listener asks BlueZ for the scale only (watch-protocol/08, B)

Measured on the X230 once its Bluetooth answered again (the other session ended the Wine
processes; the same bluetoothd came back in 13 s, no restart), counting BlueZ's signals on the
system bus with `gdbus monitor`:

| | signals |
|---|---|
| Sommet closed, 30 s | 0 |
| scale listener, no filter, 4 bursts (38 s) | 140 |
| scale listener, filter on one address, 3 bursts (30 s) | 6 |

At about 35 signals a burst, six bursts a minute, the unfiltered listener alone sends some
13,000 signals an hour: the 610,000 that filled the bus are about two days of it.

- `ScaleListener.scan_filter()`: on Linux, `{"Pattern": <the scale's address>}` in BlueZ's
  discovery filter (through bleak's `bluez={"filters": ...}`), DuplicateData left on. Used
  only when a real packet has come from the very address the scale names in its payload:
  `_on_adv` stores that as `bleAddress` in the scale's config, and the filter needs
  `bleAddress == address`. A scale that advertises from another address is never filtered.
  The scanner is rebuilt, on the same connection, when the filter changes.
- Seen for real: the listener with the kept connection on a working BlueZ (one scanner, four
  answered bursts, one close at the end), the filter accepted by BlueZ, the signal counts
  above, and `bluetooth_silent()` answering False in 8 ms on a working BlueZ (the case I
  could not see before).
- NOT seen: a real weigh-in through the filter. The address in that run was made up. To see:
  André steps on the scale twice with this build (the first is heard unfiltered and teaches
  the address, the second comes through the filter).
- The "not answering" message now says closing Wine alone can bring Bluetooth back.
- Still open in the ticket: the watch scan's filter (C, needs the captures), and when the
  listener scans at all (D, André's choice).

## 2026-11-23: The X230's silent Bluetooth: the cause, and the message names Wine

Correction to the two entries below, which called Sommet's connection churn the likely cause.
It was not. The other session's root capture (bluetoothd's stack, the bus daemon's own
statistics) shows:

- A Wine service process, `winedevice.exe` with Wine's Bluetooth driver, left running since
  2026-11-20 16:31 by another project's Windows program, subscribed to BlueZ's signals on the
  system bus and never read them.
- The bus daemon queued them for it: 610,802 messages, 133,169,187 bytes, the daemon's limit
  for one sender (`max_incoming_bytes`) to the byte. At the limit, between 00:00 and 00:02 on
  11-23, it stopped reading from bluetoothd.
- bluetoothd then blocked for good inside one libdbus call (a send whose flush has no
  timeout), main loop stopped: no D-Bus, no mouse relay.
- Sommet's part: its scans made BlueZ emit most of those signals (a signal per advertisement
  it surfaces). The connection churn fixed below is a separate matter (new bus names do not
  count against bluetoothd); it stays fixed as hygiene. The privacy step triggered nothing.

Changed now:

- `ble_bridge.silent_hint()`: when BlueZ is silent and `busctl --system list` shows a
  `winedevice.exe`, the message adds "A Windows program under Wine is running in the
  background... close it first (wineserver -k)". Seen for real on the X230 in exactly that
  state. Three more tests in `test_bluetooth_silent.py` (14).
- How-to: the Wine cause, in the "not answering" section.

Open, ticket watch-protocol/08: make Sommet's scans produce fewer BlueZ signals (a filter on
what BlueZ reports; the scale listener not scanning for as long as Sommet is open).

## 2026-11-23: Linux: the scale listener keeps one connection to the Bluetooth service

Found by another session on the X230, from the system bus's own log: while Sommet ran with
the scale listener on, the bus got a new connection every 8 to 10 s (382 and 462 an hour,
against 4 to 15 with Sommet closed); about 19,500 of that boot's 20,260 connections fall in
three such stretches; the bus's memory grew about 25 MB an hour meanwhile, to 482 MB; and the
Bluetooth service ended up answering nothing. The churn did not cause the silence (see the
entry above); it was still Sommet's own wasteful design since
0.2.54: every scale burst had its own event loop and connection, closed after the burst.

- `scale_service.ScaleListener`: one event loop and one connection for as long as it listens;
  each burst is a start and a stop on it. The connection is closed and replaced only after a
  burst whose start or stop BlueZ did not answer (the case the old design was for), and then
  the wait before the next burst doubles each time, 7 s up to 5 min. Burst timing unchanged.
- `ble_server.ScanSession` (the watch scan): the first unanswered call reconnects at once, as
  before; further ones in a row wait 20 s, 40 s ... up to 5 min before a new connection. A
  connection that failed to open is now closed (it used to be left open, one more per try).
- Tests: `scale_service.selftest()` (one connection across four bursts; two failed bursts then
  recovery) and three in `test_ble_server_link.py`, all with BlueZ faked.
- Seen for real on the X230 while its BlueZ was stuck, with the real bleak, 25 s: first burst
  timed out at 5 s, its connection was closed, the next came 14 s later (the old design: every
  12 s for ever), the listener stopped cleanly and the bus had as many connections after as
  before. The listener's status then reads "Bluetooth on this computer is not answering".
- Not yet seen: the working case on a real BlueZ (the X230's was stuck, the P5Q on Windows).
  To see: the scale still weighs in, the watch still pairs, and the bus gets no new
  connection per burst (`busctl --system list` twice, a minute apart).

## 2026-11-23: Linux: Sommet asks whether Bluetooth answers before it uses it

André, on the X230's built-in Bluetooth: "says can't find". The watch was never the problem:
the system's Bluetooth service had been up and answering nothing for about an hour (found by
another session: the system message bus had stopped reading from it; the cause is in the
entry above). Against that service
Sommet asked for the password twice, switched the adapter off and on four times, started a
daemon that died with a traceback in `find_adapter`, ran a 90 s Magene read every 90 s for an
hour, and said the watch could not be found.

- `ble_bridge.bluetooth_silent()`: one `org.freedesktop.DBus.Peer.Ping` to `org.bluez`, 3 s,
  through `busctl` (or `dbus-send`), without starting a stopped service. True only when the
  request is taken and no reply comes. The answer is reused for 15 s.
- **Pairing** (`/api/ble/connect`): asked fresh, before the privacy step. Silent: the reply is
  an error with plain words ("Bluetooth on this computer is not answering..."), no password
  prompt, no adapter switch. `BleBridge.start()` refuses too, so no path starts a daemon on it.
- **Bluetooth tools** (`run_tool`: every `magene_*.py`, `bryton_ble.py`, `hrv_strap.py`,
  `smart_sensor.py`, the four Wahoo Bluetooth tools): not started while it is silent; the
  caller gets the same words at once instead of the tool's own timeout.
- `ble_server.py listen`: a D-Bus error in `find_adapter` is one log line and exit 3.
- How-to: `docs/how-to/bluetooth-on-linux.md`, new last section.
- `tools/test_bluetooth_silent.py` (11 tests, the asking faked). Seen for real on the X230
  while its Bluetooth was stuck: the check said silent in 3.0 s and `start()` refused. The
  answering case was seen only against another system service (UPower), not against a
  working BlueZ: this laptop's was stuck and the P5Q was on Windows.

## 2026-11-22: Routes as square cards, POIs on one map

André: "for POIs and Routes, if too many, we could go for more square maps, and do like the
activities do...little squares". From eight sketches he chose a switch between list and
squares for routes, and one map with every POI next to the list.

- **Routes, Map view:** square cards side by side (as many as fit at 180 px, then widened to
  fill the row), each with the route on a map, its name, distance, climb, Export and ⋯. It
  was one full-width map strip per route. Only the squares on screen, and a screen around it,
  hold a live map, so a long library no longer builds a map per route
  (`RouteLibraryView.qml`). List view and the Map/List switch are as before.
- **POIs, Map view:** one map with every POI of the shown list as a pin carrying its type's
  icon, beside the list (above it under 720 px). It was a 120 px map strip above every line. A
  click on a pin marks its line and scrolls to it; a click on a line centres the map on its
  pin, a second click shows all pins again. In Map view the list card grows past the page's
  480 px column, as far as 980 px (`PoisPage.qml`).
- `MapView.qml`: `selectedMarker` (that pin is drawn filled, on top) and the signal
  `markerTapped(index)`. Nothing changes for the pages that do not set them.
- Seen in the test window with nine made-up routes and nine made-up POIs
  (`sommet-builds/layout-test/shots/`), without map tiles: that test has no network.
- **Android, the same two layouts** (2026-11-23). Routes, Map view: square cards (as many as
  fit at 140 px), each with the map, name, distance, climb, one button (Send… in the library,
  Export on the watch's list) and ⋯ for the rest (`RouteScreen.tsx`). POIs, Map view: one map
  beside the list from 600 px of width, above it when narrower; a tap on a pin marks its line
  and scrolls to it, a tap on a line takes the map to its pin, a second tap shows all pins
  (`PoiScreen.tsx`; `TrackPreview.tsx` gets `selectedIndex`, `onMarkerTap`, `focusOn`;
  `MapPanZoom.centredOn`). Seen on the tablet with the owner's own library (three routes, one
  POI): the squares with their maps, and the POI's line marked with the map on its pin
  (`sommet-builds/layout-test/shots-android/`). Not seen there: a tap on a pin, and a long
  list, since his library has one POI.

## 2026-11-22: Android: the "Pair?" question comes in front when a watch pairs

André, on the tablet: "I can't even connect the watch". The watch had been paired with the
P5Q in the afternoon, and the tablet no longer had a pairing with it, so it had to pair again.

- Tablet log, 21:02 and 21:03: the watch connects and starts pairing; Android has to ask the
  user to agree, and its Settings put that question in a notification, not in a pop-up
  (`LocalBluetoothPreferences: Found no reason to show the dialog`). Nobody answered and the
  watch left after 16 s and 13 s (`SMP_CONN_TOUT`). No Sommet byte had been exchanged yet, so
  the changes of that day to the Bluetooth protocol code are not involved.
- The rule, read in that tablet's own Settings (Android 14,
  `LocalBluetoothPreferences.shouldShowDialogInForeground`): the pop-up comes in front when
  the Bluetooth adapter is discovering, or stopped less than 60 s ago. A connect that can end
  in a pairing now starts a discovery and cancels it as soon as it has started
  (`AmbitBleModule.kt` `pairingQuestionInFront`). Nothing is looked for; it only tells Android
  that the user is pairing something now. Not done for a picked watch that is already paired,
  nor for the standing reconnect.
- When Android asks, the app also says where to look ("No pop-up? Look in the notifications"),
  and a pairing the watch gave up on now ends with words about what to do, not "Watch
  disconnected while pairing/bonding was in progress (status=0)".
- Android only: the desktop types the code in its own way on Linux and in Windows' pop-up.

## 2026-11-22: the first Bluetooth sync reads the log once, not three times; a Linux switch to keep Bluetooth privacy on

From the first sync with the Linux download on the P5Q (André: "pois took huge time, same for
routes but work").

- The routes (6 s) and POIs were quick; they waited behind the activity log, which was read
  three times in a row: 16 minutes instead of 5. Three pages each asked "everything" while the
  first read ran, the app asked "anything new?" in between, and the backend kept only the last
  answer, so each later "everything" read the whole 535 KB again.
  - Backend: one answer is kept per question for 2 minutes, not only the last one
    (`_handle_activities_ble`).
  - App: while a read of the watch's activities is under way, a page that opens does not start
    another (`ActivityService`, `m_watchReadsInFlight`).
- Settings, Experimental features, Linux only: **Pair a watch by Bluetooth without the
  password** (*renamed "Keep Bluetooth privacy on" on 2026-11-25, and only a fallback since:
  pairing asks for no password at all now*). It keeps the system's Bluetooth privacy on for good (`Privacy = device` in
  `/etc/bluetooth/main.conf`, a copy of the file kept as `main.conf.before-sommet`): the system
  asks for the password once, when the switch is turned on, and a pairing then asks for
  nothing. Off by default, and the text says the price: a Bluetooth mouse or keyboard paired
  before may need pairing again. Turning it off puts the setting back.
  (`tools/bt_privacy.py` `set_always`, `tools/sommet-bluetooth-privacy-always`.)
- Checked by tests (the file edit runs on a scratch copy) and the switch seen on a test
  display. Not turned on on a real system by me: it changes a system setting and is the
  owner's to press.

## 2026-11-22: Bluetooth in the Linux download (it asked for the password, then failed)

André on the P5Q (Mint): "it asks me sudo password ... and then it fails".

- The Bluetooth part on Linux (`tools/ble_server.py`) talks to BlueZ with the system's `dbus` and
  `gi` modules. The packaged backend never held them, so in the download it stopped on "No
  module named 'dbus'" right after the password prompt. Bluetooth on Linux had only ever worked
  from a source checkout.
- The packaged backend now starts that part with the system's own Python, which has the two
  modules, on the tools it ships, and with none of the download's library paths
  (`ble_bridge.daemon_command`).
- When the two packages are missing, Pair says which ones and how to install them, before the
  password prompt instead of after it.
- README and `docs/how-to/bluetooth-on-linux.md` say what Bluetooth needs on Linux and why the
  password is asked once.
- Checked: the start rule by tests; on this computer the daemon came up in 0.4 s started the
  way the download will; on the P5Q its system Python builds the daemon's classes and reaches
  BlueZ.
- **Seen on the P5Q (Mint 22.1, Orico stick, André's Peak), 2026-11-22 16:05:** the download
  pairs (code typed in Sommet), the watch subscribes 10 s after it is found, and the first
  sync of the whole log ends 5 minutes later (about 550 KB, some 100 KB a minute), with no
  damaged reply.
- From that test: the pairing text on Linux is now two steps, one at a time. Step 1, the
  password (with the reason), shown for as long as the system prompt is up; step 2, the watch,
  only once the service is ready. The watch's offer to pair is shorter than typing a password,
  so it had to be started twice. *Replaced on 2026-11-25: there is no password step any more,
  so the text is one step again.*
- The battery is read once before a Bluetooth sync starts: during the first, long one Home
  could only say "not available yet".

## 2026-11-22: Bluetooth fixes read from Suunto's own material

André: "fix for the traverse, fix the route, you have all firmwares and ghidra work, don't
guess, fix everything". Each point below was settled from the packet captures, SuuntoLink's
code and the watch programs before it was changed (ticket watch-protocol/05; the evidence is
kept with its scripts in `sommet-builds/re-ble-step2/FINDINGS.md`).

- **Android marked every move as synced whenever it updated the GPS data.** Before the orbit
  data it sent 0x0b1b, which openambit called "write_start" with the note "Really!? Just a
  guess...". In the Peak 2.4.17 program that command sets the synced mark on every move in the
  logbook (handler FUN_0001a45c, branch 0x1b; seen doing it in the emulated watch). SuuntoLink
  never sends it near the orbit data. Removed (`device_driver_ambit3.c` `gps_orbit_write`).
- **The GPS data area is at the same address on every model**, Traverse and Traverse Alpha
  included: 0x0704E0, from captures and each firmware's own table. Comments in five files said
  the Traverse differs and that the Peak's address had reset one on 2026-08-17; they are
  corrected. The cause of that reset is not known. The desktop over Bluetooth used the fixed
  address (right on every model) and now reads it from the watch's memory map first, as the
  cable path and SuuntoLink do (`ble_sgee.py`); a watch that declares another place is refused
  in words.
- **Route send and remove look at the two areas they write to** (Waypoints, Routes), which every
  model declares at the same place. A send used to print the comparison and write anyway; a
  watch without a Routes area passed the older check. Now both refuse before a byte when an
  area is missing or elsewhere (`write_nav.nav_map_error`), on the cable and over Bluetooth,
  as Android already did.
- **More reads are asked again when a reply comes back damaged** (desktop): the memory map, the
  POI count and POI pages, status, settings, log headers, the orbit head and the sync-lock
  check, besides the flash read. Each was checked to carry all it needs in the request, so a
  repeat changes nothing on the watch (`ble_server.py` `RETRY_SAFE`).
- **Android checks which request a reply answers.** The watch's reply carries the request's
  packet number; Android matched the command only, so a late answer to an earlier request could
  be taken for the next one of the same kind. A damaged reply now also ends the wait at once
  instead of after 20 s (`protocol_ble.c`), as on the desktop.
- **Marking a move as synced over Bluetooth** (off by default) sends the bytes SuuntoLink sends
  on the cable (`...01 00`); the desktop sent `...01 01` there. The watch program reads neither
  byte, so both worked.
- Checked by tests and, for the watch's side, in the emulated Peak. Nothing here was seen on
  a real watch yet. Not looked at: what 0x0b1b does on an Ambit1/2 (their waypoint writes send
  it, as openambit does) and on the Traverse, Vertical and Kailash programs.

## 2026-11-22: the route library and the POI library are shared between devices (Sommet Sync)

André: "these two should be similar and also synced to the nas", and the library is one, the
same on every Sommet install, apart from what is on a watch.

- With Sommet Sync set up, a route or POI saved, renamed or deleted in the library on one
  device reaches the others. Nothing here ever touches a watch.
- The rules, the same on the desktop (`tools/library_sync.py`) and Android (`LibrarySync.ts`):
  the newer change wins; a delete is remembered so it does not come back; the same thing saved
  on two devices before they met (a route with the same GPX, a POI with the same name within
  10 m) ends up once, the older one. A route's GPX travels with it.
- When: when the app starts and every 15 minutes with the rest of the sync, when Routes or
  POIs is opened, and a few seconds after a change in a library.
- A server whose `sync.php` predates this is skipped without an error; replace `sync.php` on
  the NAS to turn it on.
- Checked by tests: two stand-in devices against the test server on both platforms, one file of
  cases for both (`librarySync.fixture.json`, with the SHA-1 Android now works out as the
  desktop does), and the real backend route against the test server. Not yet run against the
  NAS or between two real devices.

## 2026-11-22: Bluetooth: one sync at launch instead of six, and a failed GPS data update can be tried again

Read from the P5Q's log after André's test ("failed to get gps... there is no way to try again,
but after some seconds it tried").

- Home, Activities, Calendar and Totals each ask the watch for its activities when they open.
  Over Bluetooth every ask was a whole sync: clock set, the watch's sync lock, the log header.
  At launch six of them ran in 55 s (the clock was set six times) and every other job waited
  behind them. The backend now gives the last good answer again for 2 minutes when the same
  question comes back on the same link, unless the watch itself asked to sync ("Sync now" on
  the watch always gets a real read). Requests that arrive together make one read
  (`_handle_activities_ble`, `tools/test_ble_activities_reuse.py`). The cable is unchanged.
- Home, GPS orbit: a failed update now ends with "tap to try again", and any status that says
  "tap to" is drawn as a link. It could be tapped before, but nothing showed it.
- Android, move sync: one piece of a move whose reply is lost or damaged is asked again (up to
  4 tries) and the reply is checked to be about that piece (`pmem20.c` `read_log_chunk`). One
  bad 1 KB piece used to end the whole sync; the desktop already asked again.
- Android, sending or removing a route: a copy of the POIs is saved on the phone first, and
  if the watch does not hold them after the write they are written back once more; an error
  names the copy (`PoiKeeper.ts`, as the desktop's `put_pois_back_safely`). A put-back the watch
  did not keep used to be reported as a success.
- Checked by tests only. Not yet seen on the P5Q or with a watch on the tablet.

## 2026-11-22: a POI library, like the route library (desktop)

André: "we have a library for the routes but not for the POIs... for me these two should be
similar", and "library is one thing, device library is another.. independent".

- The POIs page has a library of its own (`tools/poi_library.py`, the `Pois` folder in
  `SommetBackups`, routes `/api/poilibrary`). The list card has the Routes page's drop-down:
  **On the watch** or **Library (saved POIs)**.
- What goes in: **Save to library** on the Add card, every POI sent to a watch or SD card from
  that card, every POI of an imported GPX, and **Save to library** / **Save all to library** on a
  watch's list. The same POI twice (same name, within 10 m) is kept once.
- In the library: **Send to watch** (or SD card), and Export, Rename, Delete under **⋯**. The
  watch's rows moved to the same shape: Export, and **⋯** with Save to library and Remove from
  the watch.
- The library and a watch are independent: nothing reaches a watch until it is sent, and
  deleting on one side leaves the other. Said on the page, in the README and in the new
  `docs/how-to/routes-and-pois-library.md`; "Library" is in the glossary.
- A library POI keeps which family's list its type number is from, and goes to the other
  family by its icon (`ambit_format.waypoint_type_between`): Camp stays Camp on a Traverse.
- **POIs** is always in the side bar now, as Routes is. It used to need a connected watch.
- Seen working on a test display with a scratch library: save, the same POI twice, rename,
  delete, save all from the sample watch, the drop-down. Sending a library POI to a real watch
  uses the Add card's own write and has not been seen on a watch yet.
- Android has the same (`PoiLibrary.ts`, POIs screen): the drop-down (On the watch / Library),
  Save to library on the Add card, a copy kept on every send, an imported GPX kept, Save to
  library and Save all to library on the watch's list, and Send to watch, Export, Rename and
  Delete in the library. POIs is in the menu without a watch. The library file has the
  desktop's layout, and one file of cases (`poiLibrary.fixture.json`) is checked by both: the
  same saves give the same answers, and a type goes to the other watch family by the same
  icon. Its new words are in English only for now, like the route library's. Checked by tests
  only: not yet seen on the tablet.
- Sommet Sync can hold both libraries: the server takes two new collections, `routes` and
  `pois` (`sync-server/sync.php` and its Python twin; `tools/test_sync_library_collections.py`).
  Nothing sends to them yet: the apps' side is next (ticket routes/08, stage B), and the NAS
  needs the new `sync.php`.

## 2026-11-22: the watch no longer drops out for a second right after a Bluetooth link

Seen on the P5Q (Windows, Orico stick): POIs left the side bar and came back, and in the first
seconds Home said cable, then Bluetooth.

- Cause: two reads of "which watch is connected" under way at once. Before the link is up the
  backend looks for a watch on the cable, which takes seconds on a slow PC. The link comes up
  meanwhile, the app asks again and gets "connected"; then the older read comes back "no watch"
  and the app believed it. One second later the next read put the watch back. The same bounce
  set the clock and sent the GPS orbit data a second time.
- Desktop app: only the newest read counts (`DeviceService::refresh`, `m_refreshRound`).
- Backend: a cable search that finds nothing answers over Bluetooth when a watch linked
  meanwhile (`_handle_device`).
- Checked without a watch: a stand-in backend that answers the first read late with "no watch"
  while the link comes up. The old app asked again after 1 s and sent the clock twice; the new
  one keeps the watch and sends it once. `tools/test_device_link_up_during_cable_search.py`
  covers the backend. Not seen on the P5Q yet.
- Android has no such read (no cable search behind its connection state), so nothing to carry.

## 2026-11-22: sending a route or a POI says what it is doing

Found on the first write tests over Bluetooth on Windows (André's Peak).

- A route with a point below sea level was never sent from the desktop. One point at -1 m (a
  coast road, in a 207 km route) made the route builder fail, on the cable and over Bluetooth,
  and over Bluetooth the page showed nothing at all: no error, no result. The altitude of a
  route point is a signed number on the watch (30000 = none), so a route below sea level now
  keeps its altitudes: a start at -100 m is written as -100 m. Read from Suunto's own code:
  SuuntoLink stores it as a signed 16-bit value after rounding, and the Peak firmware adds 500
  to it before use, so -500 m is the floor (`ambit_format.route_point_altitude` names the
  places). Desktop and Android now agree:
  - desktop: writes and reads the field signed, and rounds like SuuntoLink (it cut the
    decimals off before);
  - Android and iOS: the writer already wrote these bits; the reader took a point below sea
    level for 65,436 m and now reads -100 m; the same rounding and floor.
  - One file checks both: the desktop builds a route that starts at -100 m, and the Android
    reader's test decodes those same bytes (`routeBelowSea.fixture.json`).
  Only checked without a watch so far.
- Routes page: while a route goes to the watch the button is busy and a note says where it is.
  Over Bluetooth: reading what is on the watch, "Sending the route over Bluetooth: 3.2 of
  10.1 KB", putting the POIs back. Then "Route sent to the watch." and the watch's list is read
  again, or the error. The Bluetooth answer had no text, and its errors were never shown.
- POIs page: "Sending the POI to the watch..." while it goes. A new add or remove clears the
  last result, and "POI written" / "removed" close by themselves after 10 seconds.
- Over Bluetooth the Routes page and every route sent read the whole routes database first
  (146 KB, about 2.5 minutes at 1 KB a second), and everything else waited behind it. Now only
  the used part is read, checked by the database's own CRC (10 KB for one long route; anything
  that does not add up reads it all, as before). Same result as the whole read on the four
  databases SuuntoLink wrote in the captures. The cable reads everything, as before.
- Linux: in the Bluetooth code dialog the field has the keyboard as it opens, and Enter
  confirms like OK. Built, not yet tried with a watch pairing.

## 2026-11-21: Ambit3 Bluetooth on Windows (Windows' own Bluetooth)

- Bluetooth move sync, after the first sync tests on the P5Q:
  - Only new moves are read: the newest entries are found from the log's own index, walking
    back, and each is read alone. A sync read the whole log before (about 430 KB on André's
    Peak, some 7 minutes at 1 KB a second); a new move is now 40-80 KB. Checked against the
    whole-log read on a Peak log and a wrapped Traverse log.
  - One Bluetooth job at a time: every Bluetooth handler takes the watch lock (now re-entrant).
    Home's device check answers at once from what is known while a long job runs, instead of
    queueing and timing out (the cause of Home flickering between Bluetooth and USB, and of
    the POIs page leaving the sidebar).
  - Windows: a long reply arriving slowly is no longer given up after 3 s (a 1 KB block took
    7 s and came out damaged); the watch's notices in the middle of a reply are passed on.
  - The watch's Sync request waits up to 20 minutes for the job ahead (was 40 s, then
    dropped), and every new link reads new moves first.
  - Home shows "Reading the new move over Bluetooth: 12 of 40 KB".
  - A failed pairing or a dropped link says so instead of "No watch found".
  - Windows: the code is typed in Windows' own pop-up, and Home says so; the Bluetooth
    service stops when Sommet closes.
  - Once a watch has paired over Bluetooth, Sommet starts the Bluetooth service quietly at
    every launch, so "Sync now" on the watch is heard without pressing Pair.
  - A read whose reply comes back damaged is asked for again (reads only, never a write).
  - The watch the last read was about is remembered across launches, so the first sync of a
    session reads only the new moves instead of the whole log.
  - The README says to prefer the cable on the desktop. (Home's button was "Pair / sync by
    Bluetooth" for a day; it is "Pair another device by Bluetooth" again, since a paired
    watch links by itself.)
  - POIs and Settings over Bluetooth name their entries with the watch's own schema (stored
    for its serial and firmware, or read from the watch), as the cable path does. They only
    looked in SuuntoLink's data folder, so POIs stayed empty on a computer without SuuntoLink.
  - Windows: two separate chunk swaps in one reply are repaired; a reply that cannot be
    repaired is known at once and asked again; a link the watch has left is dropped after two
    sends reach nobody (it was kept for 20 minutes); a dial refused at once three times in a
    row shows "unplug the Bluetooth adapter and plug it back in" (the P5Q's CSR stick hung:
    BTHUSB "A command sent to the adapter has timed out", cleared by replugging).
  - Choosing a device in the Pair dialog no longer also opens Activities.
  - Every Bluetooth command from the backend now waits its turn, not only the handlers named
    "_ble": time sync, steps and orbit status still ran in the middle of a move read.
  - Faster link at launch: the Bluetooth service is started as Sommet opens (was 3 s later,
    with a 5 s retry), the Windows service dials the watch paired before at once instead of
    waiting for a scan burst (up to 10 s), and Home says "Looking for your watch over
    Bluetooth…" meanwhile. It took 21 s on the P5Q before; not timed with the watch yet.
  - Seen on the P5Q with the Peak (2026-11-21, 23:02): a sync with no new move takes 1.5 s
    (one 1 KB read); the same sync read the whole log in 4 minutes before.
- Bluetooth is always on in the desktop app: the "Experimental features > Bluetooth" switch
  is gone, and Home always offers pairing a watch by Bluetooth next to USB (André: "if it
  doesn't work this way people tell us"). A saved "off" from the old switch is ignored.
- New tools/ble_server_win.py: the watch service Linux runs through BlueZ, on Windows' own
  GATT server (WinRT, the winrt packages bleak already ships). No driver change: Windows keeps
  its Bluetooth, so headphones, mice and pens keep working. The service is published without
  advertising (the computer dials the watch, as on Linux and Android), which also works on
  adapters that fail Windows' "peripheral role" check, such as the CSR8510 sticks.
- Seen on the P5Q (Windows 10, CSR8510 stick) with the Ambit3 Peak, read only: the watch linked
  in 4 s, handshake, compact serial (25 B) and the log summary (670 B, as in the Suunto app's
  capture), every frame with a good CRC. Not yet: a full move sync, writes, a fresh pairing
  typed in Sommet (the watch was already paired with Windows), the app itself driving it.
- Windows hands the watch's chunks over on several threads (the watch uses Write Command, no
  reply), so they can arrive in the wrong order; they are put back by the frame's own 0x7e ends
  and CRC. Write requests and notifications go through WinRT's Completed callbacks: awaiting
  them on the asyncio loop froze it inside Windows.
- Same control requests as Linux, over TCP 127.0.0.1 with a token (Windows' Python has no Unix
  sockets). The packaged download also launched the Bluetooth daemon wrongly on every platform
  (no "--tool", wrong tools folder): fixed in desktop/backend/ble_bridge.py.

## 2026-11-21: Remove a POI on the Ambit1 and Ambit2

- It said "not available yet" on desktop and tablet. SuuntoLink itself rewrites this family's
  whole POI list every time (write_start, 0x0b04 empties it, one 0x0b05 per waypoint: the Ambit2
  capture), so removing one is that same write without it: a copy of the list is saved first,
  route turn-points stay, the routes are kept, the list is read back and checked, and on a failed
  check the copy goes back. Desktop: legacy_link.poi_remove; tablet: AmbitLegacyNav.removeLegacyPois.
- Checked without a watch: from the 33 waypoints SuuntoLink sent the Ambit2, one removed, the
  other 32 pack byte for byte as SuuntoLink sent them (tools/test_legacy_poi_remove.py). The
  list write is the one proven on a real Ambit1 and Ambit2 on 2026-08-27 (backup/restore); a
  removal itself has not been seen on a watch.
- Desktop: the hand cursor now shows on the Activities maps (a full-page mouse-Back catcher set
  the cursor there). The firmware page's coverage note is gone (André).

## 2026-11-21: Android: maps inside pages move by touch; POI by double-tap

- Maps inside a page (POIs, Routes, Kailash places, Garmin POIs and routes) were fixed pictures.
  A quick swipe still scrolls the page; a finger held still for 0.3 s grabs the map (green
  frame), the page stops scrolling and the drag moves the map; two fingers pinch-zoom (André:
  "press and drag"). Activity cards stay pictures: a long-press there deletes the move.
- POI form: the map is bigger, opens on the weather place before a POI is chosen, and a
  double-tap puts the POI there. The Kailash home picker also picks by double-tap now (a single
  tap went off while dragging); pinch zooms.
- Sommet Sync banner: "Checking with your server" while comparing, "Sending" only for what goes
  (it said "Sending 3,600 / 4,696" on every sync while nothing was sent).
- Checked on the tablet: hold (frame shows, no zoom change) and hold-drag on a Routes map.
  Pinch and double-tap only by unit tests (adb sends one finger; the POI page needs the watch).

## 2026-11-21: Desktop: map drag in scrolling pages on Windows; POI picker uses right-click

- On the Windows build (Qt 6.10) the Routes and POI maps showed the drag hand but the page still
  took the drag (André, P5Q). While the mouse button is held on a map, every scrolling page or
  list around it now stops dragging, so the map gets it on any Qt version. The Routes import map
  uses the map's own drag instead of a copy of it.
- POI picker: left drag moves the map, right-click a spot and choose "Point here" to place the
  POI (André: "click to drag, right click, menu point here"). The pin stays on the POI while the
  map moves; the crosshair and drag-to-pick are gone. Checked on Linux (Qt 6.12) only.
- Windows used its native control style, which ignores the app's own button and box backgrounds
  and logged a warning for each one: 2,194 of 10,774 log lines in one P5Q run, poured out each
  time a page opened (the 0.6-1.2 s freezes when opening a page). The app now uses the Fusion
  style everywhere, as Linux already did (Linux screenshots unchanged).
- Cycling and Indoor cycling icons redrawn (André: "kinda bizarre"): a road bike with saddle and
  handlebar, and a spin bike with flywheel and floor bar. Desktop and Android share them.

## 2026-11-20: Watch read with nothing new skips the log

- A watch read when nothing is new read the whole activity log every time (430 KB, 11.6 of 13.5
  s on the P5Q). The backend now remembers each watch's log index from its last full read
  (SommetBackups/watch-log-index.json); when the index is unchanged and the app already holds
  that many moves, exercise_log.py stops after the 1 KB header. Any new, deleted or wrapped move
  changes the index, so it is read in full as before.

## 2026-11-20: Desktop: map drag inside lists works; the first light-library trim no longer freezes the window

- Maps inside a scrolling page or list (Routes, activity cards, POIs): a drag moved the page
  instead of the map. The map's drag now keeps the mouse (André: "you have the hand for drag
  but drag doesn't work"). Checked on Routes (import map and library map) and activity cards.
- Light library: the first trim on the P5Q (3,611 Tracks) froze the window for 11 s. Picking
  them counted same-minute twins row by row (5 s on a copy of that library here, 0.05 s now),
  and the clearing now runs 100 Tracks at a time with the window drawing in between.
- Windows download: assets/activity_types.json was not packed, so Sport modes' "Select
  activity" list could not load (the request now answers with an error instead of dropping).

## 2026-11-20: Desktop: maps of the last 90 days offline; pages jump the watch queue; window fits at 1080p

- Settings → Database → "Keep maps of the last 90 days offline" (off by default; sync/13
  option 7b): downloads the map tiles (zoom 12-16) along every outdoor activity of the last 90
  days, four at a time in the background, into the normal map cache. Runs 90 s after start, every
  6 hours, after a sync that brought something, and when switched on. Checked: 160 activities of
  a copy of the P5Q library = 3,445 tiles.
- Watch reads: the Sport modes and Settings pages' reads now go ahead of the background reads
  that start when the watch is plugged in (activity check, routes, POIs). A read already running
  finishes first.
- Window (André: at 1080p on Windows the close button was off the screen): the size is set once
  before the window opens instead of being bound to the screen, whose late update took a
  maximized window out of maximized. The un-maximized size is kept within 90% of the screen.

## 2026-11-20: Android: keep maps of the last 90 days offline (sync/13 option 7b)

- Settings → Database: "Keep maps of the last 90 days offline" (off by default). It saves the
  map around every outdoor activity of the last 90 days that has its Track on the device: each
  tile from zoom 12 to 16 under the Track, plus the tiles around it, up to 20000 tiles, 4 at a
  time in the background. Tiles already saved are skipped. The map screens use the same saved
  tiles, so those maps show without a connection. While it runs, the line under the switch shows
  "Downloading map tiles: N of M".
- It runs 90 s after the app starts, then every 6 hours, after a Sommet Sync that brought new
  activities, and as soon as the switch is turned on. Turning it off stops a download in
  progress. Same rules as the desktop.

## 2026-11-20: Desktop: every map zooms with the wheel and moves with the mouse; Sport modes opens faster

- Maps (André: "on every map to be able to zoom in and out with scroll and to drag with mouse"):
  every map now pans by dragging and zooms with the wheel by default. A map inside a scrolling
  page (activity cards, route list, POI list and picker, Home, the route import map) lets the
  wheel scroll the page until you click or drag that map; then the wheel zooms it until the
  pointer leaves. Hovering such a map says so. A click on an activity card's map still opens the
  activity. The + and - buttons keep the map where you moved it.
- Sport modes: the field-type list and the activity list are answered by the backend itself
  instead of starting a helper that waited behind any watch read. The activity list had never
  worked (the helper printed a table, not JSON), so "Select activity" was empty.

## 2026-11-20: Desktop: light library - older maps stay on your server (sync/13)

- Settings → Keep on this computer: "Last 90 days" (the default) or "Everything". Every activity
  stays in the list with its figures. With "Last 90 days", the Track (map) and original file of
  an activity older than 90 days leave this computer once your server holds them (or, for an
  intervals.icu import, intervals.icu can give it again). A watch-only setup keeps everything.
- An older activity's map loads when its card or detail is shown: from the server, else from
  intervals.icu. Those are kept up to "Space for older activities you open" (100 MB to 2 GB,
  default 800 MB); the oldest fetched one goes first.
- A sync no longer downloads older Tracks at all. The database is compacted once when most of
  it is empty space.
- Checked with a copy of the P5Q library and the local test server: all 3,610 older Tracks the
  server held left the computer, none of the last 90 days; scrolling back to June fetched 85 of
  them and drew their maps; the file went from 535 MB to 31 MB (compacting took 0.9 s) and the
  library loads in 0.1 s.
- Speed test: the watch activity read now prints how long each step takes.
- Android (same day): the same, in Settings → Database: "Keep on this device" and "Space for
  older activities you open" (a list, 100 MB to 2 GB, default 300 MB). The list card and the map
  fetch an older Track when shown. A FIT is removed only when the server holds it too. Checked
  with unit tests; not yet on the tablet.

## 2026-11-20: Desktop: Routes map at full size, Gear's Delete clear of the scrollbar

- Routes: the import map was a fixed 160 px strip, a thin band on a 1080p screen, and it could
  not be moved. It now grows with the page (up to 480 px), can be dragged, and has + and -
  buttons. Checked at 1920x1080.
- Gear: the cards were as wide as the scroll area, so the scrollbar covered their right edge,
  where Delete sits. They now leave the scrollbar its own strip. Not seen with gear on screen
  here (the test library has none).
- Speed test: SOMMET_STALL_LOG=1 logs every time the window was busy for more than 200 ms.

## 2026-11-20: Traverse Alpha and Ambit3 Vertical over Bluetooth use their own entry numbers (GitHub #25)

- Android and iPhone guessed the watch model from the advertised Bluetooth name, which is often
  missing and never matched a Traverse Alpha ("TraverseA ") or an Ambit3 Vertical ("Ambit3V ").
  Both ran as an Ambit3 Sport, with that model's entry numbers: the log read hung and POIs went
  to the wrong entry (on a Traverse Alpha 0x55 is the logbook count). The model now comes from
  the watch's own hello (one shared function, libambit_device_support_ble_pid_for_model);
  the advertised prefixes are Movescount's own table. Kailash is unchanged.
- The Traverse Alpha sets its clock like the Traverse (same watch program, byte for byte), and
  shows as "Suunto Traverse Alpha" instead of "Suunto Loon"; every codename has its real name.
- Desktop over Bluetooth already used the hello's model; a route sent to a Traverse or
  Traverse Alpha over Bluetooth now gets its direction pins, as on the cable.
- From our firmware files (Loon 2.0.22, Kaka 1.1.22) and the Suunto/Movescount apps, not yet on
  a watch: we have neither model.

## 2026-11-20: Desktop: the library loads about 4x faster after the first start

- Every load parsed each watch move's GPX file again for the list's HR, cadence and pace
  figures: 53 files, 2 of the 3 s a load took (P5Q library on the X230, measured). The figures
  are now kept in the database with a hash of the GPX they came from, so a load parses only a
  GPX that is new or changed. Second start: 3.2 s down to 0.7 s.
- Maps prepared before the list opens: 24 instead of 60 (two screens of cards); the rest load
  as they scroll into view, as before. About 1 s less on the P5Q.

## 2026-11-20: Weight readings are kept on your own server too

- Every weight reading a device sees (scale, typed in, intervals.icu, Garmin Connect) goes to
  Sommet Sync as one record per day, with the source it came from, and comes back to every other
  device. A device without intervals.icu still shows the whole history, and a copy is kept on
  the device for when the server can't be reached. Desktop and Android.
- The server needs the new `weight` collection: update `sync.php` on the NAS.
- Checked on desktop with the local test server and two scratch profiles: the first sent its two
  readings; the second, with nothing but the sync set up, showed both (70.9 kg, 14.2 % body fat)
  and did not send them back; with the server stopped it still showed them. Android: unit test.
- Not yet: deleting a typed-in reading doesn't remove it from the server.

## 2026-11-20: Desktop: always opens maximized; a watch read no longer waits 8 s for the helper

- The window always opens maximized. On the P5Q it opened as a window off to one side, partly
  off the screen. A window made smaller is centred on the screen.
- Windows: the watch helper ships as a folder instead of one packed file. It starts itself again
  for every watch tool, and a packed file unpacks all of itself first: 3.9 s per tool on the P5Q,
  and a watch read runs two (read the moves, set the clock), so 8 of the 12.3 s a read with
  nothing new took (measured there).

## 2026-11-20: Desktop: switching screens on an old PC no longer takes seconds

- On the P5Q (Core 2 Quad, Windows) every screen switch held the window for 4.5-6 s. The
  graphics card was not the cause (frames drew in 1-17 ms).
- Main cause on the P5Q: the Garmin check asks every drive whether it is ready, every 2 s and on
  every visit to Home, on the window's own thread. The P5Q's empty floppy drive takes 5.5 s to
  answer (measured there). A sleeping USB disk or a lost network drive would do the same. The
  scan now runs on a worker thread, one at a time. Checked on Linux: a GarminDevice.xml put on
  a mounted drive showed the eTrex within seconds, and removing it cleared it.
- Every visit to Home, Activities, Calendar or Totals asks for a refresh, and with no watch read
  that refresh still announced "activities changed". Each page then re-totalled the whole history
  (4,680 activities), hidden pages included. It is now announced only when the list or its
  state really changed. The 15-minute intervals.icu import did the same and reloaded the whole
  library (2 s on the P5Q) even with nothing new; it now reloads only when a row changed.
- QML rebuilt a JavaScript object from the C++ list on every read of every activity. The list is
  now copied into plain JavaScript once per change and every page reads that copy.
- Measured on the X230 with a copy of the P5Q library (QML profiler): about 0.27 s of work per
  screen switch, down from about 1.1 s. Not yet measured on the P5Q.
- Withdrawn: a first version also cut each Sommet Sync pull chunk to 40 ms. The "450 ms stalls"
  it was meant to fix were idle repaints in the log, not stalls, and smaller chunks mean more
  commits, so it is back to 200 records per chunk.

## 2026-11-20: Desktop: Sommet Sync sends only what changed (sync ledger, #SYNC-8/9/11)

- Every sync sent the NAS every activity (4,700 records) and read each one's track text just to
  say it had one. A small table now records which version of each activity the NAS holds; a sync
  sends only the activities changed since, in requests of 200 that pick up where an interrupted
  sync stopped. A record pulled from the NAS counts as held there, and each deletion is sent once.
- Checked against the local test server with a copy of the X230 library: the first sync sent all
  4,759; the next one sent none; after one change and one deletion it sent exactly those two.
- Android (same day): the same ledger, as two tables in the app's database. Pulled versions
  count as held by the server; changed moves go in requests of 200, each recorded once the
  server accepts it; each deletion is sent once. Checked with a unit test (450 moves: 200 +
  200 + 50, then no request, then exactly one change and one deletion); not yet on the tablet.

## 2026-11-20: Desktop: a full Sommet Sync pull takes seconds, not half an hour

- Sommet Sync looks up each activity by its watch and start minute, to apply, delete, fetch or
  send it. The library had no index for that, so every lookup read the whole table: 0.4 s each
  on 4,700 activities. A full pull of 4,800 records held the window for about half an hour (the
  P5Q "hang" on Windows: one core busy and 170 GB read from disk in 8 minutes). The pull also
  never saved its place when Sommet was closed during it, so the next start pulled everything
  again.
- The library now has that index, created when Sommet opens it. On a copy of the P5Q library a
  full pull of 4,943 records was applied in about 6 s.

## 2026-11-20: Desktop: Home, Activities, Calendar and Totals open at once after the first visit

- Home joined later the same day: it stays built too, refreshes the watch, devices, weather and
  activities on each visit, and polls for bike computers only while it is on screen.
- The three pages stay built after their first visit and are only shown again. Each visit built
  them afresh, which took 1.3-2.2 s for Activities on the X230 (André: "i click on a menu and it
  takes like 3s to open"). Measured on the X230 with the real library: reopening Activities went
  from 1.3-2.2 s to under 0.1 s, and Totals to 0.04 s. A visit still refreshes the list and opens
  on the list, as before.
- Activities builds only the view on show (map cards or list), and the activity detail only while
  an activity is open. The first visit went from 1.3-2.2 s to about 0.9 s.
- With a watch plugged in, a visit read the watch and then reloaded the whole list (1-2 s) even
  when the watch had nothing new. It now reloads only when the watch brought something.
- List view: the "Showing cached activities" line is no longer covered by the first row.
- Home is still built on every visit (0.7-1 s on the X230).
- Checked on the X230 in a test window: page times, a Calendar day opening its activity, Back,
  and Map/List. Not yet checked with a watch plugged in.

---

## 2026-11-19: Sommet Sync shows its progress and no longer freezes the window (sync/12)

- Desktop and Android: while Sommet Sync runs, a bar on every page says what it is doing and how
  far it is ("Saving activities", "Fetching tracks 68 / 600", "Sending to your server"). A first
  sync adds: "This can take a few minutes; you can keep using Sommet." A failed sync stays up
  with its reason until closed.
- Desktop: pulled activities are saved 200 at a time with the window drawing in between; Android
  gives the screen a turn every 25. On a new Windows install the first sync had frozen the window
  again and again.
- Desktop and Android: a track fetched from the server is no longer sent straight back to it.
  A first sync sent every fetched track back (seen in a test: 600 of 600; 0 now).
- Android: a sync reads a track file only when it still has to go to the server. It read all
  ~3,700 on every sync, which kept the tablet's CPU at one full core for minutes.
- Desktop: loading the activity list took 50 s on the X230 and every page crawled (3 s per menu
  click on the P5Q). Since sync/10 the NAS holds a points-only GPX for each intervals.icu import,
  and the desktop fetched and stored all ~3,700 of them, then read and parsed every one on each
  load. The list now skips those files (the track is already kept as points) and no longer
  fetches a track it holds as points: 50 s to 1.5 s.
- Checked: desktop with a made-up 4,800-activity first sync from a local test server; Android
  on the tablet's own sync. The glossary gains **Track** (the GPS line an activity recorded).

## 2026-11-19: A new Sommet Sync token reaches every device by itself (sync/11)

- Sommet Sync server: `php rotate_token.php [days] [address prefixes]` writes a new token and
  keeps the old one working for a while (`previous_tokens` in the config, optionally only from
  given address prefixes, e.g. the tailnet). A request with the old token gets the new one back
  in the `X-Sommet-Token-New` header. `rotate_token.php` answers 404 over the web.
- Desktop and Android save that new token when the request used the saved one (the activities
  sync and the Settings "Test" button), so after a rotation nobody pastes it into each device.
  A device that stays off for the whole window still needs it typed in.
- Desktop: the first Sommet Sync on a new install (about 4,800 moves) wrote each move in its own
  database commit on the window's thread, so the window froze again and again (seen on a new
  Windows install on the P5Q). The pulled moves are now written in one transaction.
- Android: a Sommet Sync track or FIT download that never answered held the whole sync, and
  no later sync could start until the app was closed. Seen on the tablet: it stopped after
  1,436 of about 3,700 traces. Every such request now gives up after 60 s.
- Android, a phone held sideways: the Activities list showed less than one move (two filter rows
  and a 160 dp picture). The sport chips and the column pills now share one row, and each card
  puts its picture on the left and the details on the right. Seen on the tablet set to a
  720x1280 phone screen; phone portrait and tablet unchanged.

## 2026-11-19: Charts from the watch's own track; a split reaches every device; intervals.icu FITs kept

- Android: a move read from an Ambit has no FIT, so its Charts tab was empty. The Charts are now
  drawn from its own GPX track when no FIT exists (`streamsFromGpx` in
  `shared/activity_streams.js`): time, distance, speed, altitude and, when recorded, heart rate,
  cadence, power and temperature. On a 17 Nov trek it gives 4,854 m against the Suunto app's
  4,847 m.
- Android: the GPX it writes from the watch now carries heart rate, cadence, temperature and
  power at every point (carried forward from the watch's periodic samples, as the desktop's FIT
  does). Before, it kept only position, altitude and time.
- Android: Sommet no longer crashes when Android rebuilds its screen (screen size or density
  change): react-native-screens' saved fragments are no longer restored.
- Sommet Sync (sync/08): a move carries a track version. "Split here" raises it, and a device
  that sees a higher one on the NAS fetches the track again and drops its old FIT, so part 1
  stops showing both rides on the other devices. Desktop and Android.
- Android, a phone held sideways: the move page had 116 dp of height and the map alone wanted
  128 dp, so the details under it didn't show. In any landscape under 500 dp tall the map now
  sits beside the details, half and half, and no strip is kept free for the menu button. Seen on
  the tablet set to a 720x1280 phone screen; tablet landscape (beside and above) and phone
  portrait unchanged.
- Desktop (sync/10): a move imported from intervals.icu keeps its trace as points only, so it
  never reached the NAS and the tablet showed no map for any of them (3,720 moves). Those traces
  now go to the NAS as a GPX track (positions and altitude).
- Desktop (sync/09): each move imported from intervals.icu gets its original FIT kept, so the
  next Sommet Sync puts it on the NAS. A Suunto pool swim on the tablet showed only distance and
  time; with its FIT it shows 46 lengths, heart rate and rest at the wall.

## 2026-11-19: Every move's original FIT on the NAS; Android sends and fetches FITs

- Android now sends each move's FIT to the NAS on sync (only GPX went before, so a move read on
  the tablet had no FIT on desktop), and its Charts tab asks the NAS for the FIT before
  intervals.icu, as desktop does.
- The NAS was filled from the Garmin Connect export it already held
  (`tools/nas/fit_backfill_from_garmin_export.py`): 4,711 moves got their original FIT, matched by
  UTC start within 2 minutes; existing FITs were not touched. 4,758 of 4,827 moves now have one.
- Android move page: the round buttons on the map are solid discs with a shadow, readable over
  any map.

## 2026-11-19: Android map thumbnails name the app to OpenStreetMap

- The activity list's map thumbnails now send "Sommet/2.0" as their User-Agent, as the move
  page, the offline map cache and the weather lookup already did. OpenStreetMap's tile policy
  asks every app to name itself, and on the tablet the thumbnails on the OpenStreetMap layer
  showed its "403 Access blocked" tile.
- `tools/make_screenshot_activities.py` refuses a library that already holds real moves.
- Android move page, map beside the details: the map and the details now share the page half
  and half. The details were sized from the whole window, menu included, so the map got about a
  fifth of the page.

## 2026-11-18: Desktop: one move's numbers no longer land on other moves (sync/07)

- On desktop a move is (number, device), and moves from different watches share numbers, as did
  Edge, Karoo and C406 rides imported before 2026-11-07. Five statements went by the number
  alone: the Sommet Sync pull update, the two intervals.icu "uploaded" marks and delete. A pull
  of one move wrote its duration, distance, ascent, kcal, name and sport onto every move with
  the same number. The bulk upload's mark could flag a ride as uploaded that never was, and
  deleting a move could delete others. Each one now also matches the device.
- `tools/test_activity_row_key.py` (run by `tools/check.sh`) fails on any new statement that
  picks a move by number alone.

## 2026-11-18: The move page: no IGN, no replay, a sport picture without a track

- The IGN (France) map is gone from desktop and Android: it only covers France, so moves
  elsewhere showed an empty map. A saved IGN choice becomes CyclOSM, and saved IGN offline areas
  are deleted on Android.
- Android's replay (play, skip, speed) is gone from the move page. Desktop never had one.
- A move without a GPS track (pool swim, indoor ride) shows its sport where the map would be:
  faint contour lines in a map tile's colours and the sport's Ambit badge, in the activity list
  and on the move page, the same picture on desktop and Android (`shared/sport_picture.js`).
- Android, move page: the weather line sits above the map, so it no longer covers the map
  chooser. On a landscape tablet a button switches the map between beside and above the
  details; the choice is kept.

## 2026-11-18: Moving time for long rides; a note for two rides in one file

**Checked without a watch or bike computer**, on a copy of real data and on made-up files.

- Every move now keeps its moving time (the FIT's timer time) beside its total time, on desktop
  and Android, and Sommet Sync passes it on. Bike-computer imports (Edge, Karoo, Bryton, Magene)
  fill it in; moves stored before get it from their own stored FIT.
- Sommet's own training load counts the moving time. An Edge 500 file of 6 November held 9 min
  of riding, a 16 h 17 min stop and 5 more minutes; it had counted as 16.5 h of riding.
- The longest move the load counts went from 2 days to 4 days of moving, so a 1200 km brevet is
  no longer dropped. Brevets stay one move, as recorded.
- The move screen shows a note when a file has a stop of 6 h or more with almost nothing on one
  side (under 2 km, or under 10% of the riding): "Two rides in one file?". A brevet's sleep stop,
  with real riding on both sides, never shows it. Nothing is split or changed on its own.
- The note has a "Split into two moves" button (asks first). It cuts the FIT itself at the stop
  into two valid FIT files (tools/fit_split.py on desktop, shared/fit_split.js on Android, the
  same bytes), each with its own totals and track. The first ride keeps the move, the second is
  a new one, and the file as recorded is kept (desktop: split_originals; Android: .orig.fit).
  Tried on desktop with the real 6 Nov file: 9 min / 17 m on 6 Nov and 5 min / 743 m on 7 Nov.
  Android: tests only so far.
- Checked against André's 600 km BRM of 6-7 June 2026 (Edge 1040, two files): day 1 is 16 h 54
  min total, 13 h 15 min moving, 312 km, longest stop 62 min; day 2 15 h 30 min total, 12 h 32
  min moving, 290 km. Neither shows the note, and neither is near the 4-day limit.

## 2026-11-18: Training load from intervals.icu or Sommet; SQLite on the sync server

**Checked without a watch.** The desktop app was looked at in a test window with a copy of real
settings and moves, against the real intervals.icu account. The mobile app has its tests but was
not yet looked at on the test tablet (it was off).

1. **Choose where fitness, fatigue and form come from.** Settings → Coach → **Training load from
   Sommet**. Off (the default) works as before: intervals.icu when it is connected, Sommet's own
   estimate when it isn't. On, the Coach always uses Sommet's own estimate, worked out from the
   moves in the app. When intervals.icu is chosen but doesn't answer, the Coach now says it is
   showing Sommet's estimate for now.
2. **Compare the two.** On the Coach page, **Compare intervals.icu and Sommet** draws both
   fitness and fatigue lines over the last 90 days and gives the average gap between them, so you
   can see how close Sommet's estimate is before you switch.
3. **Sync server: SQLite as an option.** `sync.php` can now keep its data in one SQLite file
   instead of one JSON file per collection (`'store' => 'sqlite'`), or run both side by side
   (`'shadow'`) and log how they compare. JSON stays the default. The deploy now needs
   `sommet_store.php` next to `sync.php`. See `sync-server/README.md`.

## 2026-11-13: Traverse Alpha shots, POIs on a Traverse (0.2.67)

**Checked without a watch.** No Traverse or Traverse Alpha was on hand. The watch side comes from
Suunto's Traverse Alpha 2.0.22 firmware file running in the PC emulator, and from what André's
own Traverse left on disk before it went: its field lists on firmware 1.0.4 and 2.0.22 (the
capture of its update) and the 37 moves it held, which all read as before. The desktop app was looked at in Testing mode as a Traverse Alpha. The mobile app
was built and looked at on the test tablet: two test Hunting moves put into its local data (one is
the emulated watch's own log) and Testing mode as a Traverse Alpha. The iPhone part was written
without a Mac: not built.

1. **Shots of a Hunting activity (Traverse Alpha).** The watch counts shots from the recoil and
   stores each one in the activity with the place where it was. Sommet now reads them: the
   activity page of a Hunting move shows **Shots** next to distance and duration, the map has a
   pin at each shot (hover or tap: its number and time), the Activities list has a **Shots**
   column, the GPX carries the count and one waypoint per shot, and the FIT marks each shot with
   a user-marker event. Both apps read the same thing; the mobile app's own log reader was run on
   the PC against the same two emulated logs.
2. **POIs on a Traverse or Traverse Alpha could not be listed or added, and a route write could
   lose them.** These watches send a POI in another entry than the Ambit3 (0x53 on firmware
   2.0.22, 0x52 on 1.0.4, against 0x55) and add an altitude to the record. Sommet knew only the
   Ambit3's. Reading, adding, removing and putting the POIs back after a route write now use the
   watch's own form. The emulated Traverse Alpha keeps a POI sent this way and lists it on its
   own POI screen.
3. **The Traverse's own 48 POI types.** Its type numbers are not the Ambit3's 18: number 2 is
   "Camp" on an Ambit3 and "Car" on a Traverse. With a Traverse connected, the Add a POI picker
   offers its 48 types, the hunting and fishing ones included (Big game, Small game, Bird,
   Prints, Rub, Scrape, Stand, Trail cam, Bedding, Shot, Fish, Fishing spot), and each POI on
   the watch shows the name and icon of its type. Ten icons were added to the app's icon font.
4. **Every POI in the desktop's "On the watch" list drew the plain icon**: the type was never
   read from the list. It is now, for every watch.
5. **Copy to watch between an Ambit3 and a Traverse** carried a POI's type number over as it
   was, so a "Camp" arrived as a "Car". The type now goes over by its icon; a Traverse type the
   Ambit3 has no icon for (Big game, Shot ...) becomes a plain Waypoint.
6. **Route waypoints and direction pins on a Traverse** were written with the Ambit3's plain
   type, which a Traverse draws as "Hill". They now get the Traverse's plain flag.
7. **A POI added over Bluetooth from the desktop** always got the plain icon: the picked type
   was dropped on the way. It is sent now, and a Traverse is recognised over Bluetooth too.
8. **A POI imported from a GPX keeps its elevation on a Traverse.** SuuntoLink hands the watch
   a POI's altitude, and a Traverse stores it (metres); an Ambit3 POI has none. Imported POIs
   also get the watch's plain type instead of the other family's number.
9. **Testing mode in the mobile app now has sample moves and sample POIs**, the desktop's own.
   Adding and removing a POI there works on a list in memory. A sample Traverse Alpha has a
   Hunting move with three shots in both apps, so the Shots tile, column and map markers can
   be looked at without that watch. The sample POIs got fitting types (mountain, water, start).
10. **Mobile app, Add POI: the chosen type's icon was an empty box.** The selected chip asked for
   a bold icon font, which does not exist, so Android drew a placeholder. Seen and fixed on the
   tablet. In Testing mode the type list follows the sample watch, as on the desktop.

Also in this release (desktop, seen on a 1366×768 screen unless said otherwise):

9. **Export all routes** (a user's request): "Export all..." next to the Map/List menu on Routes
   saves every route of the source shown (the watch, eTrex, Bryton, Magene or the Library) into a
   folder you pick, one GPX each, named after the route. The window opens in the last export
   folder. Never overwrites: a second "Tour du Lac" becomes "Tour du Lac (2).gpx". Checked with
   the Library in a test copy; the watch, eTrex and Bryton were not plugged in with routes on
   them. **Android**: the same link for the watch and the Library, into Downloads/Sommet routes
   <date>/. Built, not yet seen on the tablet.
10. **The window opens maximized**, then the way you left it: maximized, or the size you gave it,
    never bigger than the screen. It used to open at 1200×800, taller than a 768-pixel screen.
11. **The zoom fits the screen by itself**: 85 % on a screen 768 pixels high or less, 90 % up to
    900, 110 % from 1440, until you pick a size yourself. Settings > Appearance has "Fit to
    screen". Ctrl+wheel takes one 5 % step per wheel notch over any page (a touchpad's many small
    steps are added up), and a touchpad pinch zooms too.
12. **Activity page on a short screen** (under 900 pixels high, with a map): the map on the left,
    the data on the right, so both are visible without scrolling.
13. **"Linked to chart" works again**: zooming the map zooms the chart to the stretch on screen.
    The map worked out its visible area wrongly, so the chart never followed it.
14. **Click and drag to move the activity map**; the chart follows, as with the wheel.

## 2026-11-12: Export all activities, remembered export folder, Debian 13 fixes, the AmbitApp name gone (0.2.66)

From a user's report (Ambit3 Peak, building from source on Debian 13):

1. **The app didn't start on Debian's Qt** ("Cannot assign object of type Core.Settings to property
   of type QQmlSettings*"). Nine `property Settings x: Settings {}` declarations are now
   `property QtObject`, which no Qt build can reject. Their workaround (`Qt.labs.settings`) is
   deprecated; not used.
2. **Map warnings after closing an activity** (`_spanPxAt is not a function ... invalid context`): the
   map's delayed refit is a Timer that dies with the map instead of `Qt.callLater`.
3. **Remembered export folder**: GPX/FIT/route/POI save windows open in the folder of the last
   file saved, Downloads until then.
4. **Export all** (Activities page, top right; desktop): every activity in the list into a folder,
   one GPX each (the original GPX, or one built from the track) and the FIT where there is one,
   named "YYYY-MM-DD HHmm <name>". Never overwrites. Checked on a copy of a 4,601-activity
   database: 3,695 GPX, all valid XML, point counts equal to the stored tracks. **Android**: a
   download icon on the Activities screen saves them into Downloads/Sommet export <date>/ (the
   current sport filter applies). Checked on the tablet: 25 GPX files, byte-identical to the
   originals. In the list view, "Export all..." sits next to the List/Map menu.
5. The report's crash when saving a GPX (`Gtk:ERROR gtkpathbar.c`) is GTK's own save window, which
   a source build uses through Qt's gtk3 plugin. The AppImage doesn't ship that plugin; checked on
   a clean Debian 13: v0.2.65's AppImage starts (with `libopengl0` + `libegl1`), and its file
   windows are Qt's own. `build-desktop.sh` now checks Qt and the Debian/Ubuntu packages first and
   prints the `apt install` line for anything missing (`qt6-svg-plugins`, or icons stay blank).

Also in this release:

6. **The old name AmbitApp is gone everywhere.** Your folders move to the new names by themselves on
   the first start: `~/AmbitAppBackups` -> `~/SommetBackups`, `~/AmbitAppPlans` -> `~/SommetPlans`,
   and the config and cache folders. If a new folder already exists, items are moved in one by one
   and anything with the same name stays in the old folder; nothing is overwritten or deleted. A
   folder that is a symlink (backups kept on another drive) is renamed as a link and keeps pointing
   at the same place; if a folder can't be moved (a mount point), the new name links to it. The
   phone app moves its saved settings the same way. Checked on André's computer: every folder moved,
   nothing left behind. The Android app ID stays `com.ambitsyncmodern`, so phones update in place.
7. **Activity originals on the NAS** (Sommet Sync): each activity's FIT is also copied to your server.
   Settings > Database > Original files: "On this device and the server" (default) or "Only on the
   server", which drops local FITs older than 30 days once the server has them. Opening an activity
   looks locally, then on the server, then on intervals.icu. Tested against a copy of a real
   database; opening an activity from the server copy not yet clicked in the app. Two moves started in
   the same minute keep their local FITs (the server can only hold one of them). Export all writes
   only the FITs kept on this computer.
8. **intervals.icu pruning is capped**: one import never deletes more than 20 activities; more is
   skipped and logged.
9. **Every recording shows**: activities under 2 minutes and 100 m were hidden (desktop) or deleted
   (Android) as test recordings. That was for the developer's own tests; now every recording is
   kept, like the Suunto app. Ones an earlier Android build already removed stay hidden.
10. **Old CPUs**: numpy is pinned below 2.4, whose builds need a newer CPU (x86-64-v2) and failed
    to load on a Core 2 Quad. `tools/release_smoke.sh` checks each release on such a machine.
11. **Linux USB access**: AppImage users need a udev rule once (the README has the two commands);
    without it the app sees the watch but can't open it.

---

## 2026-11-08: Garmin login in the release builds, NAS sync losing late uploads, Bryton backups (0.2.65)

1. **Garmin Connect login failed on every release build** ("No module named 'garminconnect'", seen
   on the P5Q AppImage). The frozen backend only contains packages installed when CI freezes it,
   and CI installed just `pyinstaller bleak hid`. Tools that import lazily (inside a function)
   build fine and then die on first use. Same hole for the **Suunto T6/X6HR** cable (`pyserial`)
   and **sleep stages** (`numpy`). Now one `tools/packaging/backend-requirements.txt` feeds all
   three jobs; the spec refuses to build if any of those packages is missing, and every job runs
   `check_frozen_imports.py` inside the frozen binary after freezing. garminconnect 0.3 no longer
   uses garth: it needs `curl_cffi` (native) + `ua-generator` data, both collected. Verified with
   a local freeze: the probe imports all of them. The backend grows to ~74 MB.
2. **Sommet Sync (NAS) silently skipped uploads that arrived late.** Pulls filtered on the
   record's own `updated_at` (set by the device that wrote it), so a move read off a watch on one
   device and uploaded later was older than every other device's cursor and never delivered —
   ~35 watch moves and 81 eTrex rides were on the NAS but not on the ThinkPad. `sync.php` (and its
   Python twin) now stamp the server's receive time (`srv`) on every accepted write and filter
   pulls on that; `updated_at` still decides which edit wins. `test_sommet_sync_late_upload.py`
   fails on the old server and passes on the new. Tested on the NAS's own PHP 8.3, deployed.
   Server-side only; existing clients need one full re-pull to collect what they missed.
   **Also:** an activity deleted on intervals.icu was removed locally by the import but never
   tombstoned for Sommet Sync, so the NAS and every other device kept it (and a full pull brought
   it back, only to be pruned again): 85 such rides, mostly old eTrex logs, lived on in the NAS and
   on the P5Q. The import's pruning now tombstones like a delete in the app. The 85 were removed
   from the NAS (matched by intervals.icu activity id).
3. **Bryton Aero 60 backups**: screens over the cable (back up + restore `Grid.ini`), paired sensors
   over Bluetooth (a record with re-pair steps — the Aero 60 pairs sensors by scanning, it has no
   "write this id" command). Sensor commands read off a capture of Bryton Active, verified live.

---

## 2026-11-08: Desktop UI zoom + two Gear/Garmin fixes (0.2.64)

Three issues André hit using the app on his ThinkPad X230 (1366×768), driven/verified over
Tailscale SSH:

1. **Upload said the wrong destination.** The Upload tab's "Export to Garmin" button worked, but
   the success note always read *"Uploaded to intervals.icu."* — both buttons share one
   `onExportFinished` handler (`ActivityDetail.qml`) that hardcoded the intervals wording. It now
   reads `_uploadTarget` and says **"Uploaded to Garmin Connect."** / **"…to intervals.icu."**
   (and the failure line names the destination too).
2. **Long bike names were clipped in the gear pickers.** The per-sport "Default gear" dropdown
   (`GearPage.qml`) is only ~200 px wide, and the shared `RoundedComboBox` pinned its popup to the
   box width, so long names elided in the list as well as the closed box. The popup now **grows to
   fit the widest item**, capped to the window and shifted left if it would spill off the right
   edge. The closed box still elides; the open list shows the full name. Helps every combo in the
   app.
3. **Everything felt too big on a 720p screen; wanted a Chrome-style zoom-out.** Added a real UI
   zoom: `Theme.uiScale` now multiplies every font/spacing/radius token, so the whole interface
   **re-lays-out crisply** (not a blurry pixel-scale). Bound to **Ctrl+-/Ctrl+=/Ctrl+0** and
   **Ctrl+mouse-wheel**, plus a **Display zoom** control in Settings → Appearance (−  %  +  Reset).
   Persisted per-install, clamped 70–140 %. Verified on the X230 at 80 % (screenshot): the Home
   page that overflowed at 100 % fits with room to spare, text stays sharp.

Checked: `tools/check.sh` green; incremental build clean (Qt 6.12 from source on the X230); zoom
verified on-screen. The Garmin-label and gear-dropdown fixes compiled (qmlcachegen validates the
QML) but were not exercised by a live upload / opening the dropdown on-screen. Android parity for
the zoom control is not yet done (desktop-only so far).

## 2026-11-07: Settings page blank - the actual fix (0.2.63)

0.2.62 removed `Accessible.expanded` but the page was still blank: `Accessible.expandable` on the
line above is **also** absent from Qt 6.8.3. QML stops at the first invalid attached property, so
removing one just exposed the next. Checked against the AppImage's own bundled QtQuick
`plugins.qmltypes`: 6.8.3's Accessible attached type has `checkable/checked/selected/focusable/...`
but neither `expandable` nor `expanded` (both are newer-Qt additions, present on the dev box's Qt
6.12 where it builds from source). Removed both. Settings renders. (0.2.62's release was cancelled
mid-build and superseded by this.)

## 2026-11-07: Settings page no longer blank on the AppImage's Qt (0.2.62)

Found on the P5Q once the window finally opened (0.2.61): the nav rail rendered but the **Settings
page was white**. `SettingsSection.qml` assigned `Accessible.expanded`, an a11y attached property
that exists in a newer Qt (the dev box builds from source on Qt 6.12, where it is fine) but **not in
the Qt 6.8.3 the AppImage is built with**. Assigning a non-existent property makes the whole
component fail to load at runtime, so every `SettingsSection` - the entire Settings page - rendered
blank. `qmlcachegen` does not catch it (attached-property resolution is deferred to runtime) and CI
never opens the GUI, so it shipped silently in 0.2.60/0.2.61. Dropped the one line; `expandable`
stays, so the row is still announced as an expandable control. This is the real cause of the
"booted but Settings blank" symptom on the AppImage.

## 2026-11-07: Linux AppImage actually reads a watch on a clean machine (0.2.61)

Verified end to end on André's P5Q (Core 2 Quad Q9550, no AVX, Mint 22) over Tailscale. The
0.2.60 AppImage had three independent defects that together meant a fresh Linux box could not use
it at all; the CPU, glibc and FUSE were never the problem.

- **The window would not open.** Some QML imported `Qt.labs.settings` while the rest imported
  `QtCore`, both for the `Settings` type. With both modules bundled, the two `Settings`
  registrations clash and QML refuses to load (`Cannot assign object of type Settings to property
  of type QQmlSettings*`), so `QQmlApplicationEngine` bailed before any window appeared. Every QML
  file now uses `QtCore`.
- **The watch was seen but never opened.** The bundled backend could not load `libhidapi`: the Qt
  binary finds its own libraries via rpath, but a child process inherits none, and the AppImage's
  `AppRun` is a bare symlink with no `LD_LIBRARY_PATH`. The app now points the backend child at the
  bundled `usr/lib`, the Linux twin of the macOS `DYLD_LIBRARY_PATH` fix already in place.
- **Permission denied on the device node.** Linux needs a udev rule to let a normal user open the
  watch. Ship `desktop/packaging/appimage/99-suunto-sommet.rules` (`MODE="0666"`, as openambit
  does, plus a `uaccess` tag) for the whole Suunto family. The AppImage cannot install it itself,
  so it is documented for the user.

With the fix: the window opens, Settings populate, and a real read off the Ambit3 Peak returns
firmware, battery and the full settings set.

## 2026-11-07: Linux desktop as a one-file AppImage (0.2.60)

- **Linux.** The desktop app now ships as a single **AppImage** — download one file, make it
  executable, run it. No Qt install, no Python, nothing to set up, because Qt and the watch backend
  are bundled inside. Built to run on **older distros and older CPUs** (built on an old base for a
  low glibc floor, compiled at the x86-64 baseline so it runs on a Core 2 Quad). Fixes the old
  trap where building from source and launching the bare binary left Settings (and every
  backend-fed page) blank because the backend was never started. Updates are delta downloads, and
  the in-app "newer version" notice now offers Linux a direct download. Building from source stays
  a developer path (Qt 6.5+, maps are a Qt-only tile renderer — no MapLibre).

## 2026-11-06: Garmin Edge 500 on Android, data screen names (0.2.60)

- **Android.** Plug the Edge 500 into the tablet and it shows on Home as "Garmin Edge 500", with
  the same rides, profile, routes and workouts as on the PC. The first time, Android asks you to
  pick the drive: choose the GARMIN drive (or its Garmin folder) and tap Use this folder. Android
  remembers it. Checked on a real Edge 500: rides imported, profile read, a workout sent.
- **Data screens (PC).** The Edge 500's fields now show by name (Speed, Dist. - Lap, Speed - Avg. and so on)
  instead of numbers. The HR Graph field only goes in the slots where the Edge can draw it.
- **No more doubled moves.** The same move often reaches Sommet more than once: from the watch,
  and again through the Suunto app, Garmin Connect or intervals.icu. Sommet now recognises it as
  one move on the PC and the phone alike, whatever services you use: same start (in UTC, so the
  time zone of the computer or phone doesn't matter), then the same distance, or duration when
  there is no distance. A copy whose clock was stored in the wrong time zone (a pool swim without
  GPS) still matches when it is exactly whole hours away. Two different watches on the same ride
  stay two recordings. On the PC, every move from your own watch that was shown twice beside its
  intervals.icu copy is now shown once. The first intervals.icu sync after updating reads your
  whole history once, to note each activity's UTC start.
- **Bike computer rides no longer go missing (PC).** From the second sync on, a new ride from an
  Edge, Karoo or Magene could fail to save without a word, and was then never offered again. Each
  sync now carries on numbering after the rides already stored. If a ride ever fails to save,
  Sommet says so and keeps it on the device for the next sync.
- **Own server sync.** A new device now receives your whole activity history from your server.
  Before, the server only passed on activities that had been edited, so a fresh tablet or Mac got
  almost nothing. Update `sync-server/sync.php` on your server to get this.

---

## 2026-11-05: Garmin Edge 500 on the PC (0.2.60)

The Edge 500 (and the other Edges from that time) shows up as a plain USB drive, not like the
newer Edges, so Sommet didn't see it.

- **Rides.** Plug it in and it appears on Home as "Garmin Edge 500"; **Sync rides** imports
  the new ones, like any other bike computer (same duplicate check, same intervals.icu upload).
- **Profile.** GPS settings compares FTP, LTHR, max HR, weight, height, gender and age with
  intervals.icu and writes the intervals.icu values. The heart rate and power zones move with
  max HR and FTP. Unplug the Edge afterwards: it loads the new profile as it leaves USB mode.
  Sommet keeps a copy of the old profile files first.
- **Routes.** Send to → Garmin Edge 500 puts the route on the Edge as a course
  (Training › Courses).
- **Workouts.** The Training Program can create workouts for the Edge 500 and send them
  (time, distance or lap steps; power, heart rate, speed or cadence targets; repeats stay
  repeats). They appear under Training › Workouts.
- **Data screens.** The Edge screens page reads and edits the Edge 500's pages (1 to 8 fields
  each). Field names come later; for now fields show as numbers.
- Connect IQ is hidden for the Edge 500, which doesn't have it.

Everything is written to the Edge's own import folder (`Garmin/NewFiles`), never over its
files. Checked on a real Edge 500 (firmware 3.30): ride import, profile, course and workout.
(`tools/mtp_import.py`, `tools/edge500_profile.py`, `tools/edge500_course.py`,
`tools/edge500_workout.py`, `tools/garmin_edge_screens.py`.)

---

## 2026-11-03: Shorter About section, credits on GitHub (0.2.59)

The tablet's Settings → About listed all twenty credits in full plus a long legal paragraph,
which was too much for a settings screen.

- Both apps now end About the same way. A short note says Sommet is independent of Suunto and
  Garmin, and one line gives the license and the map, weather and icon sources. Then "Built on
  work by openambit, opensportsync, marguslt and many others" and a **Credits and licenses**
  button.
- The button opens the full list on GitHub (`docs/reference/credits.md`), which already holds
  every name the tablet showed and more. The tablet's own copy of the list is gone, so the two
  can't drift apart (`android/src/legal/credits.ts` keeps only the link).
- On the PC, "Full credits and licenses in the project README" becomes that same button.
  (`SettingsPage.qml`, `SettingsScreen.tsx`.)

---

## 2026-11-03: Both apps say when a newer Sommet is out (0.2.58)

Until now, the only way to hear about a new version was to look at the GitHub page.

- **The check.** Both apps ask GitHub's public releases API which version is the newest, at
  most once a day (about 20 hours apart) and when you press **Check for updates** in Settings →
  About. A switch there turns the daily check off. Only the request reaches GitHub; nothing
  about you or your watches is sent. The answer is kept, so a note stays after a restart
  without asking again.
- **The note.** "Sommet 0.2.58 is ready", the version you have, the first lines of what's new,
  and the buttons. On Home the × hides it until the next version; Settings → About always
  shows it.
- **PC:** **Download** opens the file for this computer in the browser (`Sommet-macos.dmg` on a
  Mac, `Sommet-windows.zip` on Windows). Linux runs from source, so it opens the release page.
  (`UpdateService`, `UpdateNotice.qml`.)
- **Tablet:** **Download and install** downloads the release's APK, checks its size, then
  checks it really is Sommet at that version before handing it to Android's installer, which
  asks you to confirm. The first time, Android asks to allow Sommet to install apps. The APK
  is deleted at the next start. (`AppUpdate.ts`, `UpdateNotice.tsx`, `AppUpdateModule.kt`;
  test: `AppUpdate.test.ts`.)
- Only links into this project's own release pages are opened or downloaded.
- **What's new.** Each release page now lists the changelog sections since the previous
  version (`tools/release_notes.py`, run by the release build; test: `test_release_notes.py`),
  and the apps show their titles. The 0.2.57 page was published before this, so it has none.
- It works from 0.2.58 on: 0.2.57 and older don't know how to check.
- Checked with test builds that pretended to be 0.2.50, against the real 0.2.57 release.
  On the PC (private test screen, light and dark): the note on Home, and × keeps it closed.
  Settings → About shows Check for updates (busy dots, then the new time) and the switch.
  A second test build looked like Windows and carried sample "what's new" lines, since
  0.2.57's page has none. On the tablet (dark): the note, Download and install with its
  percentage, the real 0.2.57 APK passing the checks, and Android's installer opening with its
  "allow this source" question. The install itself wasn't done: allowing Sommet to install
  apps is a choice for the tablet's owner.

## 2026-11-03: Finishing touches on both apps (0.2.57)

Five small things spotted while doing the picks, fixed on the PC and the tablet before the
0.2.57 download.

- **Coach "Fresh, ease in" colour** is now a theme colour (`tempered`, an olive between the
  green and the amber) instead of a fixed `#8FA33B`. It colours the words under the dot, and
  the old green was hard to read on white (2.8:1). The new one is 4.7:1 in light mode and
  6.2:1 in dark mode.
- **Coach number tiles:** the labels (Fitness, Fatigue, Freshness) were 9 px; they now use the
  caption size, 11 px.
- **Chat bubbles in dark mode.** On the PC the coach's bubbles used the page background, so
  they looked like dark holes in the chat card; they now use the nested-card colour, like the
  tablet. Your own green bubble had white text that was too faint in dark mode (2.8:1); it
  now uses the card colour, which is white in light mode and dark ink in dark mode (5.8:1).
  Two other white-on-green spots got the same fix: the "Update" tag on the PC's Connect IQ
  apps page and the choice buttons on the tablet's offline maps page.
- **Softer outlines on floating surfaces.** Menus, dialogs, and open dropdown lists on the PC,
  and the open dropdown list on the tablet, had an outline in the grey text colour; they now
  use the stronger hairline (`borderStrong`). Buttons, switches, and closed dropdowns keep
  their darker outline.
- **Gear wear bar.** On both apps the bar now ends where "2,740 / 3,000 km" ends, with the ×
  (and Snooze on the tablet) beside both lines. The PC no longer guesses the width of the ×.
- **Esc in dialogs,** checked again: Esc does close a dialog while you type in it. The earlier
  test sent the key to the wrong window, so nothing needed changing.
- Checked in light and dark on the PC (Coach, Gear, the Rename dialog, an open dropdown list)
  and on the tablet (Coach, Gear with sample reminders in a temporary build, the Sleep score
  list, offline maps). The "Fresh, ease in" colour itself wasn't on screen: both readiness
  lights read "Fresh" today.

## 2026-11-02: The same picks on the tablet (Android 0.2.57)

The 15 of the 19 PC picks that apply to Android, so both apps look and behave alike. Not
needed on Android: the menu colour bug (React Native reads `#RRGGBBAA`, so it never happened;
the menu highlight is now 12% like the PC) and the side-menu hover (touch screens have none).
Already there: the info buttons (tap shows the explanation).

- **Shared pieces** in `components/ui/primitives.tsx`, ported from the PC components of the
  same name: `PulseDots`, `StatusChip`, `StatusNote`, `SearchField`, `EmptyState`,
  `StatTile`, `SegmentedControl`, `SkeletonList` and `Checkbox`. Three icons were added
  (magnifier, ×, error).
- **Buttons.** A busy button keeps its name and shows pulsing dots (`Button busy`; `loading`
  works the same). About 20 buttons no longer change their name to "Saving…". Delete, Remove,
  Forget and Clear are the calm red (`danger`, or the older `tone="alert"`).
- **Status tags** for Connected / Not connected / Listening / Experimental / Soon / Due, on
  Home, the Settings connections, Show in the sidebar, Weight, Gear, and Coach.
- **Result notes** in place of about 45 dot-and-text lines, and of the route send and route
  removal pop-ups: Routes, Backup, Garmin routes and POIs, Bryton, Magene, Sport modes, Home,
  Settings, Health, Weight, Firmware. A line that only gives information, such as "No backups
  yet", stays as it was.
- **Gear: a wear bar per reminder,** with a Soon or Due tag, "2,740 / 3,000 km" and a ×.
- **Coach.** Pulsing dots while Claude writes; bold, italics, and lists in its answers (a small
  Markdown renderer, `components/Markdown.tsx`). The recent conversation goes to Claude with
  the PC's rules (12 turns or 12,000 characters, error notes left out). Answers come in the
  PC's fixed shape (structured outputs) and can carry workout cards, number tiles, and tips.
  A refused API key says so. "Send it to my watch" is hidden until it works.
  (`CoachChat.ts`; tests: `CoachChat.test.ts`, `Markdown.test.tsx`.)
- **Firmware update as a checklist:** Download, Recovery mode, Erase, Write (with %), Check,
  Restart. The native side now reports the erase and the write percentage: counters in
  `firmware_flash_android.c`, read every 400 ms by `AmbitUsbModule.kt`. The flash itself is
  unchanged (same commands, order, timeouts, and retries).
- **Search boxes** with a magnifier and a clear × (App Zone, Ember meals).
- **Empty pages say what to do:** Activities, Routes (library and watch), Gear, Health,
  Weight, Totals.
- **Health** shows its numbers as tiles, with the 7-day comparison and an "N days old" tag
  (`HealthTrend.ts`; test: `HealthTrend.test.ts`).
- **Grey rows while a list loads** on Activities and Health.
- **Switches for 2 or 3 choices:** appearance, map style, and the scale's sex setting.
- **The workout builder's checkboxes** have the drawn tick.
- **Plain errors** on Activities, Health, and Weight: one sentence, Try again, Details and Send
  logs (`ErrorBanner.tsx`). Android now keeps a log file (`sommet.log` in the app's files,
  kept under 200,000 characters); Send logs opens a mail with its last lines, like the PC
  (`LogService.ts`; test: `LogService.test.ts`).
- Checked on the tablet, in light and dark: Home, Settings, Routes, Activities, Health,
  Weight, Coach, Training Program, Gear. A temporary build with sample data showed the gear
  wear bars, a Coach answer with cards, the firmware checklist, the grey rows, and both kinds
  of error. Not seen yet: a real update going through the checklist, and a real answer from
  the Claude API (the tablet's Coach is on pre-written answers).

## 2026-11-02: André's 19 picks for the look of the PC app (desktop 0.2.57)

- **Menus highlight in light green.** Qt reads an 8-digit colour as `#AARRGGBB`, so
  `Theme.primary + "26"` made every menu highlight olive. It is now
  `Qt.alpha(Theme.primary, 0.12)` (`ThemedMenuItem`).
- **The side menu shows where the mouse is.** Its hover colour was the menu's own background;
  it is now `Theme.cardNested` (`NavItem`).
- **Gear: a wear bar per reminder.** Each reminder shows how far it has come ("2 740 / 3 000 km",
  in the computer's number format), a Soon or Due tag, a bar that turns orange then red, and a
  × to remove it (`GearPage` `WearRow`, `GearService` `progress`).
- **Coach.** Dots pulse while Claude writes. Bold text, italics, and lists show properly. Claude
  now gets the recent conversation (up to 12 turns or 12,000 characters) instead of only the
  last message, so "And tomorrow?" works. "Send it to my watch" is hidden until it works.
  Answers come in a fixed shape (structured outputs) and can carry workout cards, number tiles
  and tips. A refused API key now says so, and where to paste a new one, instead of "try again
  in a moment" (`CoachPage`, `coachservice.cpp`).
- **Buttons.** A busy button keeps its name, shows pulsing dots and ignores clicks until done
  (`RoundedButton.busy`, about 40 buttons). Delete, Remove and Forget are a calm red
  (`RoundedButton.danger`, 17 buttons).
- **Status tags and result notes.** States like Connected, Not set up, Experimental, Soon and
  Due are small tags (`StatusChip`). The result of an action is a note with a coloured bar, an
  icon and a × (`StatusNote`), in place of 48 loose green or red lines; a step still
  running shows pulsing dots.
- **Firmware update** shows its steps as a checklist: Download, Recovery mode, Erase, Write
  (with %), Check and Restart. The update itself is unchanged.
- **Search boxes** have a magnifier and a clear ×; Esc clears the text (`SearchField`, 5
  places).
- **One tooltip style** with a hairline, round corners and a small arrow that points at its
  item, also near the window's edge (`ThemedToolTip`, `InfoDot`).
- **Empty pages say what to do** (`EmptyState`): Activities, Routes, Gear, Health, Weight,
  and Totals.
- **Health** shows the latest numbers as tiles. Resting HR, both HRVs and sleep compare with
  the 7 days before, and an old value says how old it is (`StatTile`).
- **Grey rows while a long list loads** (`SkeletonList`), on Activities and Health.
- **Switches for 2 or 3 choices** in place of round buttons (`SegmentedControl`): appearance,
  weigh-in source, map style, scale setup, calendar, and watch settings.
- **Checkboxes have a drawn tick** that fades in.
- **Errors on Activities, Health, and Weight** show one plain sentence with Try again and Send
  logs, never raw text. When the cause is already a plain sentence ("Sommet's watch helper
  isn't running - close Sommet and open it again."), that sentence is shown
  (`ErrorBanner.showPlainDetail`).
- Checked on a private test screen in light and dark: menus, side menu, Activities, Routes,
  Coach, Health, Weight, Gear, Settings, Ember, and a sample page with every new piece. Not
  seen yet: the firmware checklist (it needs a watch being updated) and an answer from the
  real Claude API (the replies were checked with a local stand-in for the API).

## 2026-11-02: A message after a save or a send, and a menu style per device (Android)

- **Sport modes and Send a route said nothing when they worked** (audit 30/10, F23). A sport
  mode change now shows "Saved to the watch." under the card it came from (settings or
  displays), and a route send ends with a pop-up "“name” sent to the watch.". A failed send
  shows its error as before. (`SportModesScreen.withWrite`, `RouteScreen.runUpload`.)
  Checked on the Peak: an identical autolap write showed the line and left the sport modes
  byte-identical; a test route showed the pop-up and was then removed (routes and POIs
  byte-identical to the backup taken before).
- **The menu, on every page, in the style that suits the device.** Settings › Appearance ›
  Menu picks how the menu opens: a pop-up list, a fan of round buttons, a floating bar, or
  (tablet only) the side menu, which now shows on every page and folds with ☰. The fan and
  the bar show the places picked under the choice (up to 5 and 4, numbered, with "More" for
  the rest). Each device keeps its own choice; the tablet starts on the side menu, a phone on
  the pop-up list. A jump goes back to Home first, so Back always leads Home. The menu hides
  while the keyboard is up, and the hardware Back closes it. Switching style changes only the
  menu: the pages keep their place and the watch link stays. (`navigation/menuModel.ts`,
  `MenuContext.tsx`, `MenuHost.tsx`, `MenuSettings.tsx`; `NavShell` is now Home's top bar;
  tests: `menuModel.test.ts`.) Checked on the tablet in all four styles, and at a phone size
  in the three phone styles.

## 2026-11-01: The PC and the tablet no longer erase each other's workouts (desktop + Android)

- **The tablet's Sync to Watch erased the PC's workout of the day.** The PC and the tablet keep
  separate Training Program plans, and each sync treated every dated workout on the watch
  ("Www dd/mm name") as its own: anything not in its plan was erased. On 31/10 the PC had put
  "Sat 31/10 W9 Final Workout" on the Peak, and the tablet's sync erased it that day. Each
  device now erases only dated workouts whose day has passed, and its own workouts that left
  its plan. Another device's upcoming workouts stay and keep their WORKOUT-menu places, like a
  workout installed by hand; this device's later workouts wait for a free place. The same
  date and name in both plans goes on the watch once. The PC already kept a record per watch
  of what it installed (`~/SommetBackups/calendar/installed-<serial>.json`); the tablet now
  keeps one too (`files/calendar/installed-<serial>.json`). A desktop auto-start rule pointing
  at another device's workout stays as well. (`training_calendar.left_to_others`,
  `TrainingCalendarCore.leftToOthers`, `CalendarRecord.ts`; tests: `PlanDiffOtherDevice` and
  `test_another_devices_workout_stays_and_is_not_recorded` in `test_training_calendar.py`,
  `CalendarOwnership.test.ts`, `TrainingCalendarCore.test.ts`.)
  Checked on the Peak (01/11): the tablet installed its own workout; the PC then added its
  own and left the tablet's; the tablet then erased only its own, and kept the PC's.
- **The tablet can sync an empty plan (02/11).** Sync to Watch used to stop with "The
  calendar is empty", so the tablet's last workout stayed on the watch until its day passed.
  An empty plan now syncs and only cleans up: past dated workouts and the tablet's own go;
  another device's upcoming workouts and workouts installed by hand stay.
  (`WorkoutCalendarScreen.doSync`; test: `CalendarOwnership.test.ts`.)
- **The PC can sync an empty plan too (02/11).** Its Sync to watch button was greyed out with
  nothing planned, and the backend refused an empty list. Now it syncs and only cleans up, the
  same way; the planned-move cards are cleared, as they already were for a plan of guided
  workouts only. The result line reads "Erase:" (it can be one of the PC's own upcoming
  workouts, not only past ones), and a new line lists the workouts left on the watch for
  another device. Plugging the watch in with an empty plan still syncs nothing by itself.
  (`server._handle_trainingprogram_sync_calendar` / `_planned_moves`, `TrainingProgramPage`;
  tests: `test_backend_training_calendar.py`, `test_an_empty_plan_only_cleans_up`.)

## 2026-10-31: Intervals.icu copies without a date, Backup without the watch model, App Zone copy, speeds (Android)

Found in the second part of the tablet audit (FZ-M1 + Ambit3 Peak, after the plug-in fix).

- **816 copies of intervals.icu moves, without a date, and about 40 more per import.** Since
  23/10 an intervals.icu move "icu:<n>" keeps its track as "icu_<n>.gpx" (Android can't take ':'
  in a file name). The orphan-file scan on Activities compared that file name with the ids, took
  every such file for a lost move and stored it again with no date and no duration. Deleting one
  of those copies would also have deleted the real move's track. The scan now matches a file by
  the name its row's file is saved under, and never adds a track with no time
  (`OrphanGpx.ts`, tests: `OrphanGpx.test.ts`). The start-up tidy-up removes the copies already
  stored, only where the real "icu:" row exists (checked on a copy of the tablet's database:
  816 removed, all 4588 real intervals.icu moves kept).
- **Backup never saved the swim styles, and would have backed up an Ambit1/2 the Ambit3 way.**
  Backup opens from Settings since 31/08, which doesn't pass the watch model, and the screen
  relied on it: no swim styles in the backup, no "Restore swim styles", and the Ambit1/2 and
  Kailash checks always said no. The screen and the backup now ask the plugged-in watch; a swim
  style restore reads the model of the watch it writes to (tests: `NavBackupModel.test.ts`).
  Checked on the Peak: the backup holds the swim styles and offers "Restore swim styles".
- **The Training Program sync and an app install rewrote the watch's App Zone with no copy.**
  Both rewrite the whole region (Suunto Apps and the WORKOUT menu's workouts); the sport modes
  already had their copy, the App Zone had none. A copy of what was read is now saved first,
  under backups/Apps/<serial>/Apps_pre_<time>.bin, and nothing is written when it can't be
  saved (`AppsBackup.ts`, tests: `AppsBackup.test.ts`).
- **Average and max speed 10 times too high on an Ambit3's moves synced on Android** (since the
  calories fix of this morning, never released): the move's summary already holds them in m/h,
  and they were scaled again for the Ambit3 (68.0 km/h and 0:53 /km for a 7 km/h run). Fixed in
  `jni_bridge.cpp`; the 7 moves on the test tablet were corrected by hand.
- Checked on the Peak and working: the 30/10 swim (lengths, heart rate, calories, strokes chart),
  Watch settings, a sport-mode save (the app's own re-read matched byte for byte), a route sent
  and removed (the 6 POIs kept both times), Training Program, Apps.

## 2026-10-31: Watch link clash on plug-in, calories from the watch (Android)

Found in the tablet audit of 30-31/10 (FZ-M1 + Ambit3 Peak).

- **Every plug-in broke the clock and GPS orbit, then the Peak stopped answering.** After the
  activity read, the sync started the "activity class" update without waiting for it. It
  opened the watch while Home was setting the clock, on the one native watch handle: the clock
  write failed ("Failed to set watch clock"), the settings read failed, the orbit refresh got
  "Not initialized". After that the Peak, on its time screen, answered only "who are you"
  until the clip was pulled (3 times out of 3, also after a re-plug). Fixes:
  - Native (`AmbitUsbModule.kt`): opening the link, closing it and the device-info read now
    run on the same single thread as every other watch call. They ran on the React Native
    module thread, so two jobs could talk to the watch at the same moment.
  - `AmbitUsbModule.ts`: one USB session shared by every watch job. A job that starts while
    another holds the watch joins it, and the last one to finish closes it; joining never
    waits, so a job inside another can't block. A plug-in event makes the next job open a
    fresh handle. Tests: `UsbSession.test.ts`.
  - Home: one auto-sync at a time (a bouncing clip sends two plug-in events), the activity
    class update is awaited, and the clock is set once per plug-in: the sync already sets it,
    so Home only sets it again when the sync didn't.
- **Calories, heart rate and the other summary values from the watch.** The tablet's track
  writer (`jni_bridge.cpp`) wrote only duration, distance, ascent and sport; it now writes the
  watch's calories, average/max heart rate and cadence, average/max speed, descent, recovery
  time, peak training effect and max altitude, as the desktop does (`tools/exercise_log.py`).
  The sync saves the calories with the move, and the watch serial as its device, the name the
  desktop uses (else "0x" + the USB product id, the desktop's fallback). All 847 watch moves on
  the tablet had 0 kcal and no device. Tests: `SyncDeviceKcal.test.ts`.
- **The moves still on the watch are read again once** (`FitReimport.ts` generation 2), so they
  get the values above and the FIT files the 30/10 clash lost. That one-time re-read was marked
  done even when the sync failed; it is now marked only after a sync that finished.

## 2026-10-30: Swim styles in backups, Bryton GPS data (desktop 0.2.56 + Android)

- **Learned swim styles are backed up, restored and copied.** They are settings
  (`Sports.Swimming.StyleCoeff`, one record per stroke: style byte + 4 int16), so no backup
  held them. New `tools/swim_styles.py` reads, saves and writes them back: it writes only the
  swim entries in one 0x1101, saves the watch's settings to `~/SommetBackups/swim-styles/`
  first and confirms by reading back. Hardware-tested on André's Peak: a test value written and
  removed again, the full settings reply byte-identical afterwards. The entry id comes from
  each watch's schema (0x40 on the Peak, Sport and Run, 0x41 on the Vertical).
  - Desktop: "Swim styles" is a Copy category (onto another watch that learns them, also
    across models), every backup's snapshot carries them, a backup row has "Restore swim
    styles", and the full backup (`backup_all.py`) saves `swim_styles.json`.
  - Android: watch backups save `_swim-styles.json`; the backup list offers "Restore swim
    styles" (`SwimStyles.ts`, same write).
  - Checked in the desktop app with the Peak plugged in: "Restore swim styles" on its own
    backup answers "The watch already had these swim styles" (nothing written), and Copy
    lists "4 swim styles" for the backup.
- **Bryton Aero 60 GPS prediction data.** The device's `System/AssitOff.alp` is u-blox's
  14-day AlmanacPlus file (`https://alp.u-blox.com/current_14d.alp`, no account) and
  `System/date.txt` says until when it is good (4 bytes, big-endian Unix time). Bryton's USB
  Update Tool fills both: the file, and midnight (local) 14 days after today. Its newer Wi-Fi
  and Bluetooth routes use other files, so the USB route follows the Update Tool.
  `tools/bryton_ee.py` shows how long the device's data lasts and replaces both files, after a
  backup to `~/SommetBackups/bryton-ee/<time>/`, and only when the device already holds the
  same kind of file; the date is never later than the end the file covers. Desktop Home Bryton
  card: "GPS data good until …" and "Update GPS data"; Android Bryton screen: the same card
  (`BrytonEe.ts`). Tried on André's Aero 60: its data had run out on 6 October; after the
  update it is good until 12 November, both files read back identical.

## 2026-10-30: Backstroke colour, watch picked over an asleep Magene (desktop 0.2.56 + Android)

Found while checking André's Peak moves on 2026-10-29.

- **Backstroke has its own colour in the swim chart.** It used the theme's secondary grey,
  which looked like the grey rests (and in the light theme was the same grey as "Stroke not
  recorded"). It is now magenta (`palette.backstroke_*` in `shared/activity_view.json`),
  checked with the palette validator against the other strokes and both greys, in both themes.
  Desktop and Android.
- **A watch that answers late takes over from a bike computer the app picked by itself.** With
  no watch answering after 5 s, Home falls back to the remembered Magene C406; a Peak that was
  plugged in but answered after that stayed second. Now the watch becomes the active device
  when it connects, unless the user picked the bike computer. Desktop only (Android has no
  automatic pick). Checked with the Peak plugged in and the Magene asleep: the Peak
  stays the active device.

## 2026-10-29: Sport-mode edits keep the POIs and survive a restart (desktop 0.2.55)

Found in a desktop audit on 2026-10-29.

- **Editing a sport mode no longer erases the watch's POIs.** Rename, Autolap, HR limits,
  interval timer, display edits and creating or deleting a mode all sent 0x0b04 after writing
  the sport modes. SuuntoLink never sends it there, and on its own 0x0b04 empties both POI
  lists (Autolap Set erased 9 POIs in the audit). `send_plan` now refuses 0x0b04 after an Apps
  or CustomModes write.
- **Rename, Autolap, HR limits, display field and interval timer write only the used part of
  the sport modes.** They wrote the whole 12 KB region, so the closing hash covered the padding:
  the hash the watch rejects after a restart (err:62, then factory sport modes - Finding 28 and
  the 2026-09-26 reset). The last-gate check missed them because they label the region
  "CustomModes (...)"; it now matches the label by prefix.
- **Set and Rename use what you typed.** Clicking the button took focus from the box, the box
  went back to the watch's value first, so Rename did nothing and Set wrote the old value. A
  box now keeps a typed value until the app re-reads the watch or another mode is picked. The
  interval timer no longer loses High when you move on to Low.
- Tests: `tools/test_sport_mode_writes.py` runs all six editors against a fake watch (used
  extent only, its hash, no 0x0b04). Android was not affected: its writer already sends the used
  extent and no 0x0b04.
- Hardware, Ambit3 Peak (USB): Autolap on two modes and a rename, each changed and put back.
  The 8 POIs stayed and the watch reported the used-extent hash after every write.

---

## 2026-10-29: Restore, backups and the rest of the desktop audit (desktop 0.2.55 + Android)

**Backup & Restore**
- **Restore puts back exactly what the backup holds.** It rebuilt the routes from whatever was
  left in the saved region, so a route removed before the backup came back, and it kept the
  POIs the watch held at restore time. It now sends the routes the backup's own header lists
  (through the proven route writer) and the backup's POIs. A backup now saves the POI list as
  read (`-pois.bin`); older backups use the list in their `-sync.json`, and a backup with
  neither leaves the watch's POIs alone and says so. A cut-short or corrupt backup is refused
  before anything is sent (file sizes and the route CRC). The old leftover recovery stays as
  `write_nav.py restore PREFIX --from-leftovers`. Tests: `tools/test_backup_restore.py`.
- **Restore asks first** ("The watch's routes and POIs are replaced by this backup's: 1 route
  (…) and 8 POIs"), shows "Working…", and reports one plain line under the backup instead of
  the tool's log. If the watch part fails, Ember data is not restored either.
- **Backup page:** each card has its own "Create backup now" and "Save … to a folder"; the
  separate "Backup database to folder" card (which saved the watch, not the database) is gone,
  its button and cloud hint now sit in the Backup & Restore, Ambit1/2 and Kailash cards (🟣87).
  "Open backup folder" is no longer cut off. The description says what a backup really holds
  (no more "Profiles are future").
- **The app-data backup includes weigh-ins**, typed-in and from a Bluetooth scale.
- **Pre-write backups go to `~/SommetBackups`, named per watch.** The workout installer,
  intervals workouts, plan sync, Apps/CustomModes recovery and the Ambit1/2 route sender saved
  them next to the program (temporary or read-only in the packaged app), in a relative folder,
  or in a path hard-coded to one computer.

**Watch writes**
- **Plugging in no longer rewrites the workouts and Today cards when the plan hasn't
  changed.** Apps and TrainingProgram are skipped when the watch reports the hash of exactly
  what would be written and holds the same bytes; any doubt still writes (USB and Bluetooth).

**Activities, routes, Coach**
- **An exported FIT carries the move's climb.** Ascent and descent went into session fields
  25/26 (first lap index, number of laps) instead of 22/23, so other apps read 0 m. Fixed in the
  desktop, Android native and iOS writers. Tests: `tools/test_fit_ascent.py`.
- **A route shows one climb and one name everywhere.** The planner, the route library and the
  watch use the same rule (`route_elevation_m`, SuuntoLink's); days of a split route add up to
  the total; the GPX's own name is used, not the file name. Android counts the same way now
  (`RouteClimb.ts`): it rounded to nearest and lost the rise across a point without altitude, and
  that number is what it writes to the watch. Tests: `tools/test_route_climb_agree.py`,
  `RouteClimb.test.ts`.
- **With no watch, Activities shows what's saved right away** instead of "reading off the watch"
  for seconds and ending on an error.
- **"Recorded on" shows the watch's name**, not its serial.
- **Coach says there isn't enough data yet** instead of "fully rested, go hard" when nothing is
  stored (Android already did).
- **Numbers take a comma or a dot.** On a French or Portuguese system (LC_NUMERIC) a typed "."
  was dropped, so Autolap "2.50" was sent as 250 km and nothing was written, and "72,5" read as
  72. Every typed decimal (Autolap, interval distances, weight, POI and home coordinates, watch
  settings, plans, gear, race plan, Magene autolap) now takes either (`WatchUnits.parseDecimal`).
  Found in the post-build check on André's own locale.
- **A failed sport-mode change says so.** The re-read after every write hid the write's error;
  Autolap beyond what the watch holds (65.53 km) is refused on the page, and the field writer
  refuses a value it can't store before opening the watch instead of crashing after the read.
- **Small UI fixes:** the route weather chart writes 12°/11° (it read like a date); the HR limits
  switch says "Use HR limits" (a fixed "enabled" showed while it was off); activity maps no
  longer fetch open-ocean tiles at 0,0 before the track loads; dialogs no longer log binding
  loops.

---

## 2026-10-28: Bluetooth mouse and keyboard keep working next to the scale (desktop 0.2.54)

- **The scale listener scans in bursts** (about 3 s in every 10, nonstop only while the scale is
  talking). 0.2.53 scanned without a break once a scale was set up, which stopped a Bluetooth
  mouse from reconnecting on a ThinkPad X230 (Broadcom Bluetooth 4.0, BlueZ 5.72).
- **A scan can't get stuck on any more.** While the watch was connecting, BlueZ sometimes left
  a scale burst's stop unanswered, or refused the watch link's stop, and the scan then ran for
  an hour or more. A scale burst now waits at most 5 s and closes its own BlueZ connection
  (which ends the scan); the watch link retries a refused stop every 10 s, also while linked.
  Hardware: scale listener and watch link on for 30 min, no stuck scan, mouse working. README:
  "Linux: a Bluetooth mouse or keyboard stops working while Sommet runs".
- **The watch link's scan runs on its own BlueZ connection and is reset when BlueZ stops
  answering.** Overnight on 2026-10-28 (20:34, no watch linked) a scan start was never
  answered, BlueZ then refused every stop from the watch link for ten hours, and the mouse
  stayed dead until Sommet quit. Retrying can't clear that, because BlueZ only lets go when the
  client leaves the bus. The scan now waits at most 5 s for BlueZ, and after an unanswered start
  or two refused stops in a row it closes its own connection (the scan ends within a second,
  checked on the X230) and opens a new one. The watch service stays registered on the main
  connection.

---

## 2026-10-27: Bluetooth scale, weigh-ins to intervals.icu, sport modes and apps over Bluetooth (desktop 0.2.53)

Checked on André's Ambit3 Peak (fw 2.4.17) over Bluetooth and an Etekcity FIT 8S scale, 2026-10-27.

- **Bluetooth scale (Etekcity FIT 8S), desktop and Android:** set it up once from Settings →
  Connections; every weigh-in lands in Weight, with a body-fat estimate from the impedance. A
  weigh-in counts only after three identical final readings (a stray packet once read 13.2 kg
  for 93 kg). Set-up no longer asks for height or sex when intervals.icu or the watch already has
  them.
- **Weigh-ins go to intervals.icu** (scale and typed-in ones), on by default when an account is
  connected; the body-fat estimate only if you tick it. intervals.icu keeps one weight per day,
  the last one sent.
- **intervals.icu writes to devices, never the other way:** Bryton and Magene profile sync only
  sends intervals.icu's values to the device.
- **Desktop over Bluetooth (Ambit3):** sport modes, apps, workouts, the Training Program and its
  Today cards, the watch profile from intervals.icu, and the clock now work without the cable
  (before, the desktop couldn't even read sport modes or apps over Bluetooth). Hardware: sport-mode
  rename and back (byte-identical), clock, Today cards, weigh-in 91.78 kg → intervals.icu → watch
  weight. The cable is used whenever it is plugged in.
- **Today cards** use the workout's own sport.
- **Ambit3 Vertical:** its settings show with their own numbers (read only).
- **Android:** sets the watch clock and GPS orbit data when the watch connects.
- **Linux pairing:** a cancelled password prompt is reported as cancelled.

---

## 2026-10-27: Windows build fixed (desktop 0.2.52)

- 0.2.50 and 0.2.51 have no Windows download: one lambda in the activity-weather code used
  `[=, this]`, which MSVC rejects in C++17. Same app as 0.2.51 otherwise.

---

## 2026-10-27: Routes show their distance and climb; "Training day on the watch" stays off (desktop 0.2.51)

Checked on André's Ambit3 Peak (fw 2.4.17), 2026-10-27.

- **Routes sent by Sommet show their distance, ascent and descent** in the watch's route list
  (always 0 m before). Worked out like SuuntoLink's own route.js: distance summed over the whole
  GPX (6371 km radius - exact on Movescount's LyricanTrail, within 5 m of SuuntoLink's totals),
  ascent and descent as the sum of every rise and drop (the descent is exact on SuuntoLink's
  128 km capture; SuuntoLink takes its ascent from the Suunto cloud, which a GPX doesn't carry).
  Hardware: Boucle 5 km read back as 5269 m, 46 m up, 47 m down; the 8 POIs unchanged.
- **"Training day on the watch" (auto-start) is off unless you tick it again.** It is saved under a
  new name, so a value left on from before 21/10 no longer sends the plan the auto-start way
  (silent on stock firmware, no free run on a training day). The default stays the WORKOUT menu:
  pick the day's workout by hand, full beeps and melody on any watch.

---

## 2026-10-27: Bluetooth sync that holds, POIs and routes you can remove, Settings split (desktop 0.2.50)

Checked on André's Ambit3 Peak (fw 2.4.17) over Bluetooth and USB, 2026-10-20 to 2026-10-27.

- **Bluetooth on the desktop:** the link holds and the watch's own questions get answers; a sync
  starts when the watch asks for one; every sync sets the watch clock to this computer's time.
  The watch is named by the same serial over Bluetooth as on the cable, so it's one watch in the
  list. A watch that vanishes mid-link is a disconnect; a refusing watch isn't hammered.
- **Pairing on Linux:** Sommet turns Bluetooth privacy on while a watch pairs (one password
  prompt), and turns it off again if the Bluetooth helper fails to start. New how-to: keep a
  Bluetooth watch paired on Linux.
- **POIs and routes:** remove a POI or a route from the watch. Sending or removing a route keeps
  every POI: they're saved to `~/SommetBackups/POIs/<serial>/` first and put back, with one
  retry from an empty list. A route goes to a watch with no POIs over Bluetooth. A new route
  replaces the one of the same name. POI names are cut to the watch's 15-byte limit. A removal
  over Bluetooth is refused if another watch connected since the list was read.
- **Routes over Bluetooth** get the same direction pins as on the cable, and a GPX with no
  `<metadata><name>` takes the route's or track's own name instead of failing.
- **Settings** is split: a few cards open, the rest one click away. Watch settings and POIs work
  without SuuntoLink installed (the schema comes from the watch). A failed change keeps its
  message until you switch watches or open the page again.
- **Health:** every watch's days merged, a This week activity card, steps per weekday, the
  watch's own activity calories and recovery time (the recovery tile reads the newest day only).
- **Training calendar:** an edited workout reaches the watch and keeps its own rule id, so a new
  workout can't take it; a slow compiler stops after 3 minutes and the rest go at the next sync.
- **Sport modes:** only your own displays are counted, and a copy is saved before every write.
- **Testing mode** never writes to a real watch, and the browser tools say so. The Workout
  Builder never hangs on "creating workout..." and installs while Sommet is running.
- **Errors** say what went wrong ("the watch isn't connected"), not "Bad Gateway".
- **intervals.icu:** workouts carry a description (so Wahoo takes them); indoor activities get no
  map track and are left out of outdoor totals.
- Known: a route written by Sommet still shows 0 m distance and ascent in the watch's list (the
  values SuuntoLink computes are not worked out yet); the route itself is complete.

---

## 2026-10-19: Card-started workouts play the step melody and show "Workout ended" (firmware patch, desktop 0.2.49)

Checked on André's Ambit3 Peak (fw 2.4.17), 2026-10-19, hardware-confirmed.

- **Card → Start → Running now plays the step melody at each step change and shows "Workout ended"
  at the finish**, matching what starting the same workout from the WORKOUT menu has always done.
  Previously the card-start path only gave the step pop-up, the light and the HR-zone beep (see
  2026-10-18 entry) - no melody, no end screen - because only the WORKOUT-menu's own start
  registers the firmware's guidance listener. A 14-byte MSP430X trampoline at the card-start call
  site now registers that same listener before the original call runs.
- **This is a one-off firmware patch to this specific watch**, not an automatic app behavior - it
  required finding and fixing a real bug in the firmware container's per-packet CRC handling (the
  watch's own updater silently drops any 512-byte block whose inner USB-packet CRCs don't all
  check out, which is why two earlier, address-correct attempts both failed with E02 before this
  one). Full account, including the two real failures and what they taught:
  `.scratch/watch-emulator/issues/01-run-the-ambit3-watch-program-on-the-pc.md`.
- The very first step of a workout (no prior step to transition *from*) doesn't get a melody,
  on the card-start path or the WORKOUT-menu path - expected, not a regression.

---

## 2026-10-18: Training day runs from plain "Running" (desktop 0.2.48 + tools)

Checked on André's Ambit3 Peak (fw 2.4.17), 2026-10-18, on stock firmware.

- **Card → Start → plain "Running" runs the day's workout with its step pop-ups**: "Brisk Walk",
  "Jog", "Walk", ... then the end of the workout, matching the watch emulator second by second. On
  other days Running is a free run. The separate "Running workout" sport mode is no longer needed.
- **Sync:** with "Training day on the watch" on, the upcoming workouts (up to five, each gated on
  its date) become rules of the sport mode the plan names. The rules go on the exercise mode that
  sport mode's own `Exercises` list points to, never the one at the same position. A real sync on
  the Peak was read back: Running held 19, 21, 24, 26 and 28/10, every gate on its date, no rules
  left elsewhere. The "Create <sport> workout" prompt is gone.
- **Beep:** a step change gives the pop-up and the light. The workout's only beep is its HR-zone
  alarm (HR outside the step's zone), so a step whose zone the HR is already in changes silently.
- The 2026-10-16 entry's "Running workout" mode is replaced by plain Running.

---

## 2026-10-16: The training card starts the day's workout with its steps on screen (desktop 0.2.47 + tools)

Checked on André's Ambit3 Peak (fw 2.4.17), 2026-10-16, on stock firmware.

- **Card → Start → "Running workout" runs the day's workout with the step pop-ups**: "Brisk Walk 0'30",
  "Jog", "Walk 0'30", a beep and the light at each change, the card's own 50 % / 100 % screens in
  between. No WORKOUT-menu pick, no firmware patch.
- **Why it failed before:** the date gate we put in front of each workout renumbered the workout's
  slots but not the references the step natives take, so the pop-ups were empty and every step ended
  after a second. Found by running the workout in the watch emulator (`tools/emu`); fixed in
  `iamrule_code.add_date_gate`, and a sync reinstalls workouts gated the old way.
- **Sync fix:** a rule kept in the workout mode now follows its app by name when the app list is
  rebuilt (it could point at another workout).
- The 2026-10-15 entry's "what the stock watch can't do" was wrong for the step pop-up; only the
  fixed guidance screen stays WORKOUT-menu only.

---

## 2026-10-15: Training plan on the watch: the right day, no false "completed", no belt needed (desktop 0.2.46 + tools)

Checked on André's Ambit3 Peak (fw 2.4.17), 2026-10-14.

- **The day is right.** `SUUNTO_DAYS_AFTER_1_1_2000` is plainly the days since 1 Jan 2000
  (`training_plan.FIRMWARE_DAYS_OFFSET` 1 → 0): a workout gated on 9783 ran on 14/10. A sync now also
  reinstalls a kept workout whose gate day is not its date (`iamrule_code.date_gate_days`).
- **No more "Training program completed!"** The watch keeps a list of finished planned moves by id and,
  on every load, marks done every card whose id is in it. Sommet sent id 0 for every card, so one
  finished card exercise ticked off the whole plan. Each card now gets its own stable id
  (`training_program.plan_move_id`); the card then showed "D14 14 min Easy 56-198".
- **Workouts run without a heart-rate belt.** The compiler skips the whole workout on any second where
  one of its inputs is missing, and a workout with HR targets reads the heart rate, so with no belt
  (or a dry one, or a dropout) nothing ran. HR now feeds only the zone alarm
  (`iamrule_code.tolerate_missing_hr`): a 4 × 10 s test stepped through on time with no belt.
- **What the stock watch can't do**, found in its program: a workout that starts on its own (card →
  Start → "Running workout") runs its steps - timing, light and beep at each change - but the watch
  only shows the step name and countdown for a workout picked in the WORKOUT menu. A firmware patch
  to make the card do that pick was tried and refused by the watch's bootloader (E02); stock firmware
  restored, everything on the watch restored from backup. Next: read that bootloader (ticket
  watch-emulator/01).

## 2026-10-10: The watch picks the day's workout by itself; the training day is the selector (desktop + tools, unreleased)

André, after the plug-in sync: "and I don't plug what it does?" - "not ideal.. can you go further and try to
have a workaround to work properly without connecting?" Then, on the card: "when it is training day, the
watch creates a new screen on main ... it says today 30 min easy (which then switches to w6.3 workout). I
want to be able to select from here. not automatically when running."

- **Date gate inside the native stepped workout** (`iamrule_code.add_date_gate`): the compiled guidance
  binary gets `if (SUUNTO_DAYS_AFTER_1_1_2000 == <its day>)` in front of its code - one more symbol, one
  more slot record, the later slots renumbered, the compiler's own encoding of the test. Diffed against
  the community compiler's output for the same source with and without the line: header, symbol table,
  slot records and pool come out byte-identical (two reference pairs now in `testdata/iamrule_oracle.json`).
  So every upcoming workout can be an ACTIVE rule at once: on its day it runs, on any other day its
  first four instructions jump to `end` and it does nothing. The watch schedules itself from its clock;
  the computer only refills the five slots as weeks pass.
- **The sport's workout mode is the selector** (`training_calendar.WORKOUT_MODE_RE`, "<sport> workout"):
  the card's Start opens the sport list, and that list is the only choice the firmware offers. So the
  date-gated rules go into "Running workout" alone: card → Start → "Running workout" runs the day's
  steps; "Running" is a free run. A sport without such a mode is reported (`needsMode`) and the
  Training program page offers to create it; the watch at its 10-mode limit (André's) gets an existing
  mode renamed instead ("Running Couch25k -W1" → "Running workout", the mode made for this program).
- **Checked before claiming**: the firmware image has no app variable for "started from the card" (no
  `SUUNTO_` names at all - the watch resolves built-ins by id), so the mode is the honest selector.
- On André's Peak, 2026-10-10 evening: four workouts (10/10, 12/10, 14/10, 17/10) date-gated, all four
  rules in "Running workout", none in "Running"; written and read back. Awaiting his run.
- Auto-start off now reinstalls gated workouts plain (a gated one would do nothing on a WORKOUT-menu
  pick on another day); a sync that changes no rule no longer rewrites the sport modes.

## 2026-10-09: The training plan syncs itself when the watch is plugged in (desktop, unreleased)

André's run on the 7th: "I believe the watch didn't match intervals.icu timings... like 8min run..
I think I saw like two", then "at a moment I didn't see the watch telling me to run or walk so I run
as I could". Read back from the watch: both running modes still pointed at the 5th's W6.1 (walk 5',
jog 5', walk 3', jog 8', walk 3', jog 5' - the one 8-minute jog he saw), not the 7th's W6.2 (jog
10', walk 3', jog 10'), and W6.1's 29 minutes ran out 9 minutes before his 38-minute run did. The
auto-start rule is re-pointed only by a sync, and the last sync was the 5th.

- **Sync on plug-in** (`TrainingPlanSync.qml`, on by default, switch on the Training program page:
  "Update the watch when it's plugged in"): once per connection, as soon as the watch is recognised,
  the plan is synced exactly as the button does - past workouts off, the next ones on, the training
  day pointed at the next one. Confirmed on André's Peak the same evening: plugged in, the 5th and
  7th left the menu, the 14th and 17th went on, both running modes → 10/10_W6.3.
- **Why not the watch itself**: it cannot pick a native stepped workout by date. The stepped binary
  is the compiler's (one step table the firmware reads), and the only date-aware mechanism is the
  older display-field app family (`tools/training_plan.py`, `SUUNTO_DAYS_AFTER_1_1_2000`), which has
  no step screen or target band. So the date logic stays on the computer, and the computer runs it
  without being asked.
- **Compiler change caught**: by the 9th the community compiler returned the guidance binary WITH
  the IAMRULE magic and a large ruleId (11000001, symbol still "rule0"); on the 5th it was magic-less
  with ruleId 0. The rule-id stamp refused it and the first plug-in sync died with "with_rule_id
  wants the magic-less binary". It now takes either shape and always stamps our own 1..9 id; the
  backlight patcher adds the magic itself when the compiler leaves it off.
- The sport → watch-mode matching moved out of the page into the singleton so the plug-in sync and
  the button send the backend the same entries.

Still open: the Android app has no plug-in sync (it syncs when the plan screen asks); and the
"% km" wording in the card's 50%/100% pop-up.

## 2026-10-05: Planned moves and guided workouts on the Ambit3 - four fixes and an auto-start (desktop, unreleased)

André ran his Couch to 5k W6.1 from the watch's "Today" card and got "something completely different
from any workout I've done in the past": "Maximal", no steps, "50% % km" at 2 km. Then the WORKOUT
menu ran the swim test under the name of the run. Then: "I challenge you to find a solution,
applicable via sommet to the watch to have the card load the workout with its steps and without the
hr limits." All settled on his Ambit3 Peak the same evening; the firmware facts come from Ghidra on
the MSP430X image in `assets/Firmware/re-out`.

- **Card intensity**: the item byte is 0-based (0 Easy .. 4 Maximal); we sent 4 for "hard", so every
  HR-targeted run read "Maximal". Fixed (`25acb59`).
- **Card and guided workout are two features**: on Movescount a Planned move was "a training session
  with a set date, activity type, duration, and intensity" (Suunto's Training programs tutorial,
  2015) and an interval workout came from the app's Workout planner; the card's Start never opens a
  workout. Without an auto-start mode, workouts with steps get no card any more (`9decace`).
- **WORKOUT menu ran the wrong workout**: the watch lists rows per sport but runs the picked row's
  position in its unfiltered 5-slot table; with a swim test first in storage, Running's first row ran
  the swim. Every native workout now carries the any-mode sport byte, so each mode lists all five in
  storage order and a pick runs what it names; the sync repairs older installs (`a57b5e3`).
- **"Today card starts: <mode>"** (Training program page, off by default): that mode runs the plan's
  next upcoming workout on every recording (a RULE in its RULES list), re-pointed at each sync, so
  card -> Start -> that mode -> recording = "Brisk Walk 5' 1/6" with the step's own band, no menu.
  The card's own HR target can't be switched off, only widened: intensity Easy with header zones
  97/98/99/100 = rest HR .. 97% of max (`b99a59a`). Keep a mode for the program (every recording in
  it runs the workout) and sync after each workout (the rule is set at sync time).
- Known, unexplained: the 50%/100% pop-up prints "% km" on a duration-only card (firmware text).

---

## 2026-09-29: Roadbook PDF on Android; roadbook + timeline fixes on both (Android 0.2.42, desktop 0.2.45)

Merged into main 2026-09-30 as desktop 0.2.45: main had used 0.2.43 and 0.2.44 for other work (Coach,
SuuntoLink warning) while this branch used them for the activity screen and this entry.

André, 2026-09-29, on the Race Plan open points: roadbook PDF on Android "can we implement it?",
the two small engine quirks "fix".

- **Android reads roadbook PDFs**: Import roadbook > "…or load a PDF roadbook: From PDF…" (the
  desktop dialog's wording). The desktop runs `pdftotext -layout`; Android has no poppler, so
  Mozilla pdf.js (6.3.289, Apache-2.0) runs in a hidden WebView with no file access
  (components/PdfTextReader.tsx) and shared/pdf_text_layout.js rebuilds the lines like pdftotext.
  pdf.js is inlined by tools/gen_pdfjs_inline.js (android/src/config/pdfjsInline.js, ~1.8 MB, loaded
  only when a PDF is read). tools/test_roadbook_pdf.js checks the same controls come out as on the
  desktop: 3 test PDFs (cairo = Word-like fonts, Ghostscript, and a hard one - rows drawn out of
  order, uneven baselines, a wrapped name, two pages) all identical in km and times. Tablet: 6
  controls from the hard PDF in ~10 s; a scanned (no text) PDF and a non-PDF file give a clear message.
- **Roadbook parser, desktop + Android** (tools/roadbook_import.py and its twin): accepts "C1 − NAME"
  (the minus sign PostScript-made PDFs put for "-") and "C1 — NAME"; a long place name wrapped in its
  table cell (Excel puts the km and times on the second line) is joined with the next line - before,
  that control was silently skipped on both.
- **Timeline, desktop + Android**: with "model fatigue" on, each control's ride time and speed now
  include the fatigue slowdown, so they add up to MOVING (a 308 km ride showed 12h49 at the finish row
  vs 12h52 moving). Finish times unchanged.
- **"Left for short stops"** cuts to whole minutes like every other duration (1.03 h read 1h02 there
  but 1h01 in STOPS).
- **Desktop: pasting a roadbook is reachable again** (André: "add it"). Step 6's "Import roadbook
  (PDF)" went straight to the file picker and the paste dialog was never opened; now "Import
  roadbook" opens it (paste the table, or "From PDF…"), like Android. Its three dialogs (import
  roadbook, paste checkpoints, save scenario) were bare Dialogs - square, light-only; now
  ThemedDialog (rounded, themed, centred over the dimmed window) with themed text boxes. Checked by
  running the worktree build: button opens the dialog, "From PDF…" closes it and opens the picker,
  a pasted line imports.
- Race parity 145/145 (new roadbook text cases added).

## 2026-09-29: Android - Race Plan, the whole desktop planner (Android 0.2.41)

André, 2026-09-29: Race Plan on Android, "Everything in one go".

- **Engine**: the desktop's Python race modules (event, timeline, calibration, stops memory,
  scenarios, days/nights, sleep and "Suggest my sleep", weather, alerts, PitStopper POIs, roadbook
  import) have TypeScript twins in android/src/services/race/, computed on the phone - no backend.
  tools/test_race_parity.js runs each twin against the Python on real routes (BRM 200 Thiérache,
  a 600 km brevet FIT from 2026-06-06) + synthetic PitStopper files: 144/144 identical.
- **Screen** (RacePlanScreen, a port of RacePlanPage.qml): the same 6-step wizard and results -
  verdict, per-control table with weather, planned stops, wind fold, Suggest my sleep, days &
  nights, critical points, what-if, saved scenarios, roadbook export (share sheet).
- **Menu + settings like the desktop**: off by default; Settings > Race Plan > "Show Race Plan in
  the menu".
- Differences from the desktop: the roadbook is pasted as text (no PDF reading - Android has no
  pdftotext); "Suggest my sleep" shows its progress (plan n of 50).
- Tested on the tablet: BRM 200 with a pasted 3-control roadbook (finish, moving time, each control
  and margin identical to the Python), what-if, scenario save/open/delete, export; 308 km with
  no-ride hours + fatigue (days & nights, sleep suggestion, "Suggest my sleep" in ~12 s, same
  ranking as the Python; "Use" applies it).
- Fixed on both desktop and Android: a sleep suggestion with no nearby control showed "near km 227 ()";
  the brackets now only appear with a control name. Android also got the desktop's column headers
  on saved scenarios.
- Picking a GPX now uses the route's own `<name>` instead of "picked_route_….gpx".

## 2026-09-29: Android - one Routes screen with a saved-routes Library, like the desktop (Android 0.2.40)

André, 2026-09-29: "I see route and ROUTES what are the differences? ... good moment to check
parity" - the desktop merged its Route planner and Routes page on 2026-09-26; Android still had two
menu items. Plan approved incl. a Library ("yes").

- **One "Routes" menu item** (the separate "Route" item is gone). The screen: the import card
  (preview a GPX, send it to the watch / Bryton / Magene) now also has "Open planner" and "Open in
  planner"; the list card shows one source from a drop-down - On the watch, or the Library.
- **Library** (services/RouteLibrary.ts, desktop layout: one GPX per route + index.json): every GPX
  imported in Routes or the planner is kept, the same file twice is one entry; each entry has a map
  preview (a small stored polyline - no GPX parsing to draw the list), Open in planner, Send…,
  Rename, Delete.
- **Planner "Send to…"** returns to Routes with that route ready to send to what's connected.
- Found on the tablet and fixed: "Send to…" stacked a second Routes screen (React Navigation 7 needs
  pop: true to go back to the existing one), and each planner round trip re-saved a copy.
- Not yet: a connected Garmin/eTrex still opens its own routes screen (desktop shows it as a source).

## 2026-09-29: Android - Activities list in pages of 30; menu like the desktop (Android 0.2.39)

André, 2026-09-29: "why activities take like minutes to load on android ... load 2-3 scrolls.. and
then load it progressively ... I would say 30"; "no capitals ... the rest should be similar".

- **Activities list:** measured on the tablet at ~113 s before anything showed - 5 s reading all
  4,850 rows, then ~107 s parsing every activity's GPX for the metric columns, on every visit.
  Now 30 rows per page (db.getActivityPage), the sport filter and every sort done in SQL, the next
  page fetched within ~2 screens of the end, and each GPX parsed once ever: its metrics are cached
  in a new activity_metrics table (keyed to synced_at). Sorting by a GPX-only column (HR,
  calories...) first fills that cache for the few moves with a GPX, once. Orphan-GPX adoption runs
  after the first page is on screen. Result: under 3 s per visit; 30 flings deep with no
  duplicate rows (ORDER BY ends on the id so pages never overlap).
- **Menu:** labels as on the desktop, no capitals - Activities, POIs, Sport Modes, Routes,
  Training Program (was "Workout Calendar" / bike "Workouts"); French likewise - and the
  desktop's order. T6/X6 stays desktop-only on purpose.

## 2026-09-28: SuuntoLink warning on app open and in every firmware flash (desktop 0.2.44)

André, 2026-09-28: "suunto link warning should be present in every firmware flash or even when
opening our app".

- **Why:** SuuntoLink (Suunto's desktop app, Mac/Windows) takes any Ambit's USB; on a Mac its
  launch agents (com.suunto.suuntolink.launcher.*) restart it whenever the watch re-enumerates,
  including into the bootloader mid-flash - that killed a real flash at 23.7% (old GitHub #14).
- **On app open:** a banner at the top of the page when SuuntoLink is installed ("is running" +
  "Quit SuuntoLink" when it runs; how many auto-launch entries it has). Closable for the session;
  re-checked every 15 s, since plugging a watch in can start it.
- **Every firmware flash:** the confirmation always carries the warning (all platforms, live
  status, Quit button) - replacing the Mac-only line. During the flash the backend closes
  SuuntoLink before the flasher starts and a watchdog closes it again every time it reappears
  (0.3 s poll; Electron takes seconds to open the USB); each closure shows under the progress.
- **tools/suuntolink_guard.py** (stdlib): status / quit_app (polite, then forced) / Watchdog;
  `/api/suuntolink/status`, `/api/suuntolink/quit`. Mac: /Applications/Suuntolink.app, pgrep -x
  Suuntolink, osascript quit then pkill; Windows: %LOCALAPPDATA%\Suuntolink\Suuntolink.exe,
  tasklist/taskkill, Run-key autostart; Linux: only a Wine-run Suuntolink.exe.
- Tested: tools/test_suuntolink_guard.py (Mac + Windows paths against faked pgrep/osascript/pkill/
  tasklist/taskkill; it caught a Watchdog bug - an attribute named _stop shadowed Thread's own);
  on Linux a dummy "Suuntolink.exe" process showed the banner on app open and the quit endpoint
  closed it. Not yet on a real Mac/Windows with SuuntoLink. Android: nothing to do (SuuntoLink
  doesn't exist there).

## 2026-09-28: Coach local load on intervals.icu's scale; personal USDA key (desktop 0.2.43)

André, 2026-09-28, on two leftovers: "let's fix these".

- **Coach local load, calibrated.** It counted 1 minute = 1 load point and read about 2x
  intervals.icu (61 vs 29). Now, from André's own 443 intervals.icu activities of the past year:
  a move without HR gets its sport's typical load per hour (rides 70, indoor/virtual 55, runs 40,
  swims 40 (no samples, generic), walks/hikes 9, yoga/gym/climbing 15, unknown 30), and a move
  with HR gets 0.80 x Banister TRIMP (intervals' load/TRIMP median, n=292). Replayed on his
  activities.db: 44 / 27 / +14 against intervals' 29 / 22 / +7, same light. The rest of the gap
  is real: intervals gives no load to his 91 moves without HR or power (walks, runs without a
  strap), the local estimate still counts them. Same table on both apps (coachservice.cpp,
  LocalLoad.ts).
- **USDA key in Settings → Ember → Food search** (both apps): a free personal key lifts the
  shared demo key's ~30 searches an hour; "Get a free key" opens the sign-up page. Stored on the
  device only. A mistyped key (USDA answers 403) falls back to the demo key instead of silently
  dropping the generic foods.
- Tests: jest 137/137 (new: per-sport rates, TRIMP x 0.8, key fallback with mocked network).
  Desktop builds; not re-screenshotted (André was using the desktop).

## 2026-09-27: Activity screen - more workout data, per sport, without the overload (desktop 0.2.43, Android 0.2.38)

André, 2026-09-27: "plan and go" (after the mockup artifact 8KKpqaVBCdPUvDUAhzya8h and the
per-sport chart benchmark T9CVRh5amedT9nRA5EQbSx).

- **Per-sport choice of what shows**, from one config (`shared/activity_view.json`): run, ride,
  indoor ride, hike, walk, pool swim, open-water swim, gym and other each have their own headline
  tiles, secondary numbers, zones and chart. Anything the file doesn't record (heart rate, power...)
  is hidden, never faked. Watch temperature shows for swims only (roughly the water temperature).
- **Overview tab:** tiles with an (i) explanation each, a "compared with your usual" line (same
  sport, similar distance, last 12 months, at least 5 similar - otherwise nothing), time in
  power/heart-rate zones from full-resolution data, and a folded "More details". NP/IF/TSS/work
  sit behind Settings > Activities > "Advanced power numbers" (off by default).
- **Charts tab - one overlaid chart:** pick the lines (e.g. pace + heart rate + altitude); one is
  the main line with the scale, its average and a max flag, the others are stretched to fit. Hover
  (or touch-scrub) for every value at once, drag or pinch to zoom into a stretch and read its
  numbers, mouse-wheel zoom, double-click/double-tap for everything, overview strip to move
  along. Distance on the x axis outdoors, time indoors, switchable. Walks have no chart.
- **Colour by zone** on both the chart and the map track (green = easy/slow/flat, red =
  hard/fast/steep, blue = downhill), with a dark casing so it reads on any map tile. The map
  zoom follows the chart zoom and the other way round ("Linked to chart").
- **Indoor rides:** that day's planned intervals.icu workout drawn behind the power line.
- **Pool swims:** time or pace per length, coloured by stroke or speed, rests at the wall,
  sets split at rests of 10 s or more, and "Longest non-stop swim" as the benchmark. Garmin
  idle lengths are folded into the rest before them.
- **Laps tab** only when laps were pressed (auto-laps and pool lengths don't count).
- **Ambit pool swims now carry their lengths** (ACT-18). The watch logs a record per turn; its
  layout was decoded on 2026-09-28 from two test swims on the Ambit3 Peak (fw 2.4.17): after the
  running distance and length count come the length's swim time (0.1 s) and its stroke count
  (openambit skipped these bytes), then running length counts per style. The style byte is the
  watch's own FT_SWIM_STYLE list (0 Other, 1 Butterfly, 2 Backstroke, 3 Breaststroke,
  4 Freestyle, 5 Drill). openambit's "time compensation" in the same record reads 1028-2544 s
  there (two equal bytes) and clamped every turn to t=0 - now ignored above 120 s. The FIT gets
  Garmin-style `length` messages (active per length, idle per rest at the wall), pool length and
  active-length count, so the swim chart, sets and "longest non-stop" work for Ambit swims and
  intervals.icu sees the lengths too. Swim times and strokes are exact; the watch writes a turn a
  few seconds late, so starts are chained and rests are good to a few seconds. Written in
  `tools/exercise_log.py` and its twins (Android `jni_bridge.cpp` + libambit `pmem20.c`, iOS
  `AmbitUsbModule.mm`) - byte-identical FITs from all three on the real log dump (host-built
  harness). Only moves read from now on get them (already-synced rows keep their old FIT). An
  Ambit1/2 may lay these bytes out differently: an implausible length (> 30 min) writes none.
  Python now rounds half away from zero like the C++ twin (it wrote 26 vs 27 degC for 26.5).
- **How:** a FIT decoder in Python (`tools/activity_streams.py`, backend
  `/api/activity/streams`) and its JavaScript twin (`shared/activity_streams.js`, Android),
  parity-tested on 11 real files (`tools/test_activity_streams_parity.js`). The maths
  (`shared/activity_view_logic.js`) and the canvas drawing (`shared/activity_chart_draw.js`) are
  one source each, copied into both apps by `tools/gen_activity_view.py` (`--check` confirms
  every copy matches). The desktop draws in a QML Canvas, Android in a WebView canvas - same code. Zones come
  from intervals.icu sport settings (cached); the FIT is the one next to the activity, or
  fetched from intervals.icu.
- **Tested:** desktop on real run, ride, indoor ride (+ planned target), hike, walk and pool
  swims (light theme). Android on the tablet (2026-09-28, JS from the branch via Metro): a ride
  (overview, speed-coloured track, chart, hover dot on the map, chart zoom -> map zoom, tab
  switch) and a 2021 pool swim (lengths, 31 sets, 125 m, stroke legend), portrait and
  landscape; then a walk, a hike and a run (2026-09-29). Android 0.2.38 (debug APK rebuilt for
  the Ambit swim-length C++).
- **Fixed on the way (found on the tablet):**
  - The activity map was blank on Android (main too): Leaflet arrived via
    injectedJavaScriptBeforeContentLoaded, which Chromium WebView runs after the page script
    -> "L is not defined". Now inline in the page head, as OfflineMapsScreen already does
    (CoordinatePicker and RouteWeatherScreen still use the injection).
  - Map zoomed to the max / grey on ~1 open in 3: Leaflet had cached a 0x0 box size and its
    re-measure is a no-op before the map has a view - it now gets a provisional view, re-measures,
    then fits; it also re-fits when the box changes size.
  - Zone colours drawn before the map had a view threw inside Leaflet ("reading 'min'") and
    aborted the track; they now wait and are drawn right after the track is fitted.
  - A ride with no power or heart rate opened an empty chart: the default lines now fall back to
    the first two the file has (both apps, AVL.defaultChannelsOn).
  - An intervals.icu "Swimming" (not a Suunto activity name) showed as a generic sport: an
    unknown type now takes the sport the FIT records (AVL.refineSport, both apps).
  - Opening a move without a GPX no longer pops "Cannot read GPX file".
  - The chart came back blank after switching tabs; the hover card's long values overlapped their
    label; speed bands read "Faster of this activity" (now "Fast fifth of this activity").
  - Swim bars: every stroke has its own colour and the legend lists the strokes the swim has
    (backstroke used to be coloured and labelled as breaststroke).
  - A chart line that never changes (a watch left on a table: altitude 27 m for 11 minutes) is
    hidden like a missing one; with nothing left, the Charts tab goes (AVL.channelUseful).
  - "Compared with your usual" quotes the same pace/speed as the Overview tile (it used
    distance / list duration and could read 11:29 under a tile of 11:30).
  - Android: the old altitude profile under the replay bar is gone (André, 2026-09-29: "a
    residue of the beginning") - the Charts tab has altitude in the new style. It was also the
    replay's drag-to-seek; play / rewind / forward remain.
  - The overview strip under the chart only shows while zoomed, captioned "Whole activity · drag
    the box to move along" instead of a bare "all" (André, 2026-09-29), both apps.
  - Also seen right on the tablet 2026-09-29: a walk (no Charts, as designed) and a 5.2 km run
    (pace-coloured track and legend).

## 2026-09-27: Ember - scan a food's barcode with the phone camera (Android + iOS)

André, 2026-09-27: "go" (issue #20, after the desktop webcam scan).

- **"Scan" next to the meal search** shows the camera inline in the sheet; the first EAN/UPC read
  fills the search and finds the product.
- **react-native-camera-kit 18.0.1** (MIT, one native dependency, no JS deps): CameraX + Google ML
  Kit's bundled barcode model on Android (works without Play Services), AVFoundation on iOS.
  Chosen over react-native-vision-camera 5, whose built-in code scanner is iOS-only and whose
  Android scanning needs a further Nitro/worklets plugin chain.
- **Permissions:** Android `CAMERA` (camera hardware optional, so camera-less devices can still
  install); iOS `NSCameraUsageDescription`, and the request goes through camera-kit's native
  module (its JS helper only checks the status).
- Release APK builds (camera-kit + ML Kit compiled). Not yet installed: the phone dropped off
  adb Wi-Fi. iOS needs `pod install` on the Mac before its next build.

## 2026-09-27: Ember - scan a food's barcode with the webcam (desktop 0.2.42)

André, 2026-09-27: "nobody uses a bar code scanner. on the other hand everybody has a webcam. go"
(issue #20).

- **"Scan" in the meal dialog** opens a live webcam preview with an aiming box. The first barcode
  read on two frames in a row is filled into the search, and the product appears.
- **How:** Qt Multimedia captures the camera; ZXing-C++ v3.1.1 (Apache-2.0, fetched and built
  static) decodes EAN-13/8 and UPC-A/E on a worker thread, one frame at a time (frames arriving
  while it works are skipped). A frame that fails is tried once more sharpened (unsharp mask):
  fixed-focus laptop webcams blur the bars. On synthetic 720p frames (tilted 7°, noise, 1.6 px
  blur) the sharpen pass is what makes a 4.5 px-bar EAN-13 readable; 3 px bars under that blur
  stay unreadable, hence the on-screen hint: 15-25 cm, good light.
- **Optional at build time:** a Qt kit without Qt Multimedia still builds, just without the Scan
  button. CI/release now install the module (install-qt-action `modules: qtmultimedia`, aqt
  `-m qtmultimedia`); windeployqt/macdeployqt bundle it. macOS: Info.plist gains
  NSCameraUsageDescription (template `desktop/macos/Info.plist.in`), and the view asks for the
  camera permission. The ZXing licence is embedded in the app.
- Local: Qt Multimedia 6.12.0 added to the kit with aqtinstall (module only). Not yet read from a
  real pack in front of the webcam.

## 2026-09-27: Ember - log a meal from a food database (desktop 0.2.41)

André, 2026-09-27: "go for ember" (issue #20).

- **Tap "kcal in" to log a meal** (both apps; there was no meal logging before). Search by name,
  or type/scan a barcode - on the desktop a USB barcode scanner types into the box, so it just
  works. Pick a food, set the grams, and kcal / protein / carbs / fat are filled in. Recent picks
  show while the box is empty, offline too; "Just kcal" logs a plain number when nothing matches.
- **Sources:** Open Food Facts (packaged products, barcodes; ODbL, attributed in the dialog) and
  USDA FoodData Central (generic foods; public domain), everything normalised to per 100 g.
  Results ranked by how many query words the name contains, then shortest name - "banana raw"
  now leads with USDA's "Bananas, raw" instead of branded granola.
- **A meal ends an active fast** (the dialog says so first), like a fast-breaking drink. Backend
  and Android store both, checked in isolation (throwaway HOME / jest) - no test entry was written
  to the real Ember store or the NAS.
- Why not SparkyFitness's code: its licence is non-commercial only, which GPL-3.0 can't carry -
  same databases, queried directly.
- Still open on #20: camera barcode scanning on Android (needs a native camera dependency and a
  phone build).

## 2026-09-27: Sleep score (desktop 0.2.40)

André, 2026-09-27, on Train Libre's Sleep Health Score: "5 yes why not".

- **A 0-100 sleep score per night**, ported from [Train Libre](https://github.com/rfivesix/train-libre)'s
  engine (SHS v3.5, GPL-3.0 like this app): duration, continuity (sleep efficiency + awake
  time), architecture (deep/REM minutes, light-sleep share), circadian timing (mid-sleep near
  03:30) and regularity (spread of mid-sleep over the last nights), weighted 30/20/25/15/10 and
  renormalised over what the source provides, then multiplied by the worst bottleneck (short
  REM, short deep, short night, late mid-sleep). One deliberate difference: no duration, no
  score (Train Libre's fallback would still produce one).
- **Sources.** Garmin nights now carry stages, awake time and bed time (`garmin_sync.py
  --sleep`: deepMin/lightMin/remMin/awakeMin/onsetHour), so they use all five parts;
  intervals.icu nights only their duration. Desktop: tile + trend on Health. Android: a "Sleep
  score" chart on Health (intervals.icu, duration-based).
- Engine twice, kept in step: `desktop/src/services/sleepscore.cpp` and
  `android/src/services/SleepScore.ts` (7 unit tests; the C++ checked against the same cases -
  a 5.47 h night scores 36.55 on both).
- Honest limits: on André's data the last night with sleep is 2026-08-27 (intervals.icu, from the
  Suunto; Garmin has none), outside Health's 30-day window, so nothing shows yet. Duration-only
  scoring is harsher than Suunto's own (5.47 h: 37 vs 74). The Polar band's overnight
  recordings have no sleep/wake detection yet, so they don't feed it.

## 2026-09-27: The weather each move was done in (desktop 0.2.39)

André, 2026-09-27, on OpenAthlete attaching weather history to every activity: "2 super nice".

- **A weather line under every activity's map**: conditions, temperature range, rain, mean wind
  with direction and gusts, and how much of the track went into / across / with the wind (the
  same 60°/120° split as the race planner's weather). Asked once from Open-Meteo at the track's
  first point, for the hours the move spans (start and end in UTC; intervals.icu rows' local
  times are converted).
- **Archive first, and cached for good.** Moves older than ~6 days use Open-Meteo's historical
  archive (ERA5); those answers never change, so they're written to `activity-weather.json` next
  to activities.db and never asked again. Newer moves use the forecast API's recent past, kept
  in memory only until the archive has them. Moves without GPS (indoor, pool) show nothing;
  offline, the line just stays hidden.
- Checked against Open-Meteo by hand: the 2026-09-23 37 km ride (10:15-11:28 UTC) shows
  "Overcast · 18–21 °C · 8 km/h S (gusts 19)", exactly the 10:00/11:00 hours (18.3/20.5 °C,
  9.0/6.8 km/h from 204°/194°, gusts 19.4, code 3). The 2026-08-20 Karoo ride came from the
  archive and was cached.
- Credit: the idea from [OpenAthlete](https://github.com/openathleteorg/openathlete)'s weather
  processor (AGPL - idea and API choice only, no code copied); data Open-Meteo (CC BY 4.0).

## 2026-09-27: Coach readiness without intervals.icu - on-device HR load (desktop 0.2.38)

André, 2026-09-27, on taking OpenAthlete's transparent training load: "nice, but keep
intervals.icu as the first, only when not connected".

- **intervals.icu first, on both apps.** The desktop Coach used to compute fitness/fatigue only
  from activities.db, as minutes per day; it now reads intervals.icu's own ctl/atl/rampRate
  first, exactly like Android already did. The caption under the tiles says which source the
  numbers came from.
- **On-device fallback when it isn't connected (or can't be reached).** Android used to show
  "No training load yet"; both apps now estimate locally. A move with an average HR gets
  Banister's TRIMP (needs max/rest HR and sex, remembered each time the watch's personal
  settings are read); a move without HR counts its minutes, as before. Same 42/7-day curves and
  the same light thresholds.
- **Two data guards the old minutes proxy never had.** Moves longer than 48 h are ignored (two
  copies of a corrupt 59,841-min "Running" on 2026-06-21 put the local Fitness at 356), and one
  move stored twice - the watch's own copy (UTC) beside its intervals.icu import (local time), or
  two identical imports - is counted once (46 duplicates in André's last 120 days).
- Tested on the desktop against André's real activities.db: intervals path 29 / 22 / 7, local
  path 61 / 46 / 9, same "Fresh" light. Android: 8 new unit tests (`LocalLoad.test.ts`), full
  suite green; not yet run on the phone.
- Credit: formula idea from [OpenAthlete](https://github.com/openathleteorg/openathlete) (AGPL,
  formula only - no code copied).

## 2026-09-13: Copy a watch's setup from a backup, one button per watch (0.2.36)

Reworked "Copy one watch to another" end-to-end (hardware-tested on André's Ambit3 fleet: one
correctly-set-up Peak copied onto several others).

- **A backup can now be the copy SOURCE.** Every backup writes a `-sync.json` alongside its
  other files — the same snapshot the Copy page reads off a live watch, containing *everything
  available*: settings, POIs, routes and custom sport modes. So you no longer have to keep the
  base watch on hand (André: "I already had a backup of an Ambit that I used to copy — give me
  the option of 'choose a backup' … or 'plug in the watch to base your copy on'"). Best-effort
  and never a reason to fail a backup; older backups simply don't have it. `/api/backups`
  reports `hasSettings` plus a lightweight per-category summary; the page lists the backups that
  carry a snapshot, each labelled with what it holds, and picking one loads it as the source
  (`/api/sync/snapshot-from-backup`).
- **One button per target watch.** Set the base once (read a watch, or pick a backup), then for
  each watch: plug it in and press *"Copy the base onto the plugged-in watch."* That single
  press reads the watch, backs it up, writes the base's setup and verifies every byte — no
  separate read/review/confirm steps. Plug the next watch, press again. Every write still
  rechecks the connected serial, refuses a cross-model write, and backs the target up first.
- **Sport-mode difference is shown honestly.** The device-settings of two same-model watches are
  often identical (units, HR, backlight); what actually differs is usually the sport modes. The
  copy compares a content signature of the sport-mode regions and copies them when they differ.

Also in 0.2.36, two USB reliability fixes to the keep-alive handles (both hardware-seen while
testing the above, both on the libusb hidapi backend some Linux setups use — where a watch has
no `/dev/hidraw` node and opening the device claims its USB interface *exclusively*):

- **Keep-alive no longer makes a watch read as "not connected."** A held keep-alive handle
  claimed the interface, so a tool couldn't open the watch — the device showed as absent though
  it was plugged in. `run_tool` now drops the keep-alive handle for the duration of a watch
  tool (the next device poll re-acquires it); harmless on a hidraw host where two opens coexist.
- **Fixed a keep-alive/tool deadlock that froze a long Copy.** The drop above took `WATCH_LOCK`
  then `_KEEPALIVE_LOCK` while `keepalive_sync` took them in the opposite order, so a device
  poll overlapping a write deadlocked the two threads. `keepalive_sync` now takes both in the
  same order (`WATCH_LOCK → _KEEPALIVE_LOCK`); stress-tested with concurrent reads and polls.

## 2026-09-05: keep-alive holds EVERY plugged watch (0.2.35)

Follow-up to 0.2.34, found with an Ambit2 and an Ambit3 Sport plugged at once: the chime came
back for the UNSELECTED watch. hid_enumerate opens every watch to read its product/serial
strings, which the Home watch-picker (/api/devices) does every ~10s, so a watch with no
keep-alive still re-presented on each of those. keepalive_sync now reconciles a handle for
EVERY Suunto watch on the bus (serial -> handle), not just the selected one, opening for any
newly-plugged watch and closing for any that unplugged. Hardware-confirmed: no chime with both
watches plugged, and both still read fine with two idle handles held (Ambit2 activities via the
legacy CLI, Ambit3 via SBEM - no interference). The multi-watch picker is also steady now (the
unselected watch used to flicker out of the list while it was mid-re-present).

Also in 0.2.35 - a desktop scroll fix (André: "on poi screen it doesn't scroll fully unless full
screen"). A wheel handler on a nested item is delivered before, and can fully swallow, the wheel
meant for the page it sits in, so in a short/windowed window the page couldn't be scrolled past
that item. Audited all 24 pages; two were affected: (1) PoisPage's mid-column "Add POI" map had
scroll-to-zoom on (scrollZoom) - turned off there so the wheel scrolls the page (zoom stays on
the map's own +/- buttons; full-screen/dedicated maps keep scroll-zoom, there's no page to
scroll past them); (2) SportModesPage's horizontal display filmstrip is a Flickable that still
ate the vertical wheel even though it only scrolls sideways - it now forwards a vertical wheel to
the page and keeps horizontal gestures for itself. The other 22 pages were already correct.

## 2026-09-05: stop the Ambit1/2 USB connect/disconnect chime (0.2.34)

Hardware-confirmed on Windows (André's Ambit2): the watch no longer chimes on/off every few
seconds. The Ambit1/2 re-presents on the USB bus whenever the LAST open HID handle to it
closes, and every watch command here is a short-lived subprocess that opens and closes its own
handle, so the Home page's ~10s heartbeat alone made it cycle endlessly - Windows announcing
each re-present with the device connect/disconnect sound. Suunto Link never does this because
it keeps one handle open the whole time; the backend now does the same. On a successful
/api/device read it holds ONE idle "keep-alive" HID handle to the connected watch so its handle
count never drops to zero and it stays claimed on the bus. The handle does zero I/O and opens
shared (FILE_SHARE_READ|WRITE), so - verified live - it neither blocks nor interferes with the
subprocess tools reading the watch (orbit, POIs, activities all still work with it held); it
follows a hot-swap by serial and is released when the watch unplugs. No change for Ambit3+
(they don't exhibit the re-present), and it's best-effort: if the keep-alive can't open, the
only consequence is the chime isn't suppressed, never a failed request.

## 2026-09-05: Windows Ambit1/2 actually works now, take 3 (0.2.33)

Hardware-verified against a real Ambit2 on Windows (André's watch): every Ambit1/2 feature
that goes through the compiled helper — GPS orbit update, activities, POIs, personal settings,
routes — now works, where before the Windows `.zip` shipped without the helper at all and each
of those endpoints 502'd with "ambit_legacy_cli is not built". Takes 1 and 2 (0.2.31/0.2.32)
got the CMake and endian breaks but the helper still never built on Windows (the vendored
libambit hit more MinGW gaps: `fmemopen`, one-arg `mkdir`, BSD `u_intN_t`, `setenv`, a 64-bit
`time_t` vs 32-bit `tv_sec` mismatch, and it needed libiconv, which MinGW ships no dev files
for). Fixed by making the Windows build **self-contained and static**: `build.sh` now compiles
the whole thing in one gcc call — no cmake, no `libambit.dll`, no external libiconv. A small
`tools/vendor/ambit_legacy_cli/win_compat/` supplies a tiny iconv (the vendored `utils.c` only
ever converts to UTF-8) plus `u_intN_t`/`setenv` shims, alongside the existing endian shim; the
helper also now keeps stdout binary (so the `@@JSON@@` marker survives), retries the device open
across the Ambit1/2 USB re-present window, and reads its activity index without `fmemopen`.

Also: `/api/device` (the Home page's 10s heartbeat) now reads identity first and only
enumerates the bus if that fails, instead of doing both on every poll — one USB open per beat
instead of two. On the Ambit1/2, whose USB link drops and re-presents on each handle close, that
halved the open/close churn that showed as the watch constantly "connecting/disconnecting" and a
status stuck on "Checking…", and cut the read from ~0.7–1.2s to ~0.3s. No change for Ambit3+.

## 2026-09-04: Windows packaging fix, take 2 (0.2.32)

The Windows `.zip` now always builds. v0.2.31 got past the CMake error but then hit a compile
error building the vendored Ambit1/2 helper on Windows (`le16toh`/`htole32` don't exist under
MinGW — the same missing-`<endian.h>` class of break macOS had). Fixed with a Windows endian
shim, and the helper's build step is now non-fatal: if that vendored code ever fails to compile,
the Windows app still ships (Ambit3/Traverse/Kailash unaffected; only Ambit1/2-over-USB on
Windows would degrade, exactly as before the step existed). Otherwise identical to 0.2.30/0.2.31.

## 2026-09-04: Windows packaging fix (0.2.31)

Same as 0.2.30, plus a Windows-build fix: the Windows desktop package failed to build the
Ambit1/2 helper (`ambit_legacy_cli`) because the vendored libambit's old CMake minimum is now
rejected by the CI's CMake. The build script already worked around this on macOS; it now does so
on every platform, so the Windows `.zip` builds again. No app behaviour change from 0.2.30.

## 2026-09-04: average-user UX pass, Training Program native cards, morning HRV (0.2.30)

A release focused on making the app clearer for a non-technical owner, plus two feature
additions. All new watch-facing features default OFF or are opt-in, so nothing changes for an
existing setup unless you turn it on.

**Usability pass (from a full average-user audit; desktop + Android):**
- **Copy one watch to another** — the old two-watch "freefly" Sync page was rewritten as a
  guided flow: plug the watch to copy *from* (read automatically), swap the cable, plug the
  watch to copy *to*, review exactly what will change, then one **Write** button. No more
  mirror/merge/snapshot jargon or greyed-out placeholder options.
- **Activity detail** — tabs now appear only when that activity actually has the data (charts
  when it logged app outputs, etc.); no more empty "not built yet" tabs.
- **Routes** — removed the confusing "Rehearse (no write)" button; it's just one **Upload to
  watch**, which validates before writing.
- **Sport Modes** — screen/field edits now save themselves (no separate "Save to watch").
- **Training Program** — a single **Sync to watch** button.
- **Totals** — removed the "More to come!" placeholder.
- **Coach** — clearer wording that AI chat needs a developer API key from console.anthropic.com
  (separate from a claude.ai login).
- **Connections** — one-tap "Open Settings → Connections" from the Health / Weight / Coach /
  Gear empty states.
- **Feedback** — invalid coordinates, over-long names and bad dates now say what's wrong instead
  of silently reverting; backend errors show a friendly line with an expandable **Details**.
- **Feature discovery** — the workout builder, App Zone and the HR-belt features are on by
  default now (T6/X6 and GPS Pod stay off); watch-only menu items are hidden when no watch is
  connected.

**Training Program — native "Today" planned-move cards:** one **Sync to watch** now writes both
the WORKOUT-menu guided workouts *and* the watch's own "Today 1/2" planned-move cards shown on
the time screen.

**Morning HRV from a heart-rate strap (opt-in):** measure morning HRV (RMSSD) from a COOSPO/BLE
chest strap on desktop and Android — no watch needed. Off by default; enable in Settings → Health.
Desktop measuring needs the `bleak` Python package.

**Fixes:**
- **Two watches at once** — with a Peak and a Sport (or any two Ambit3) plugged in together,
  activities now import from **both**, not just the selected one. Each watch is read scoped to
  itself and its activities are kept under its own device, so neither clobbers the other.
- Locale-dependent GUI text, Ambit1/2 GPS-orbit status, and the Windows legacy-CLI build.

## 2026-08-30: two-watch "freefly" sync (0.2.16)

André: "we have the option to backup our watch... would be nice both [watches] had the same
sports modes, settings etc." A new **Sync watches** page copies data between two watches of a
compatible model. One watch connects at a time, so the flow is sequential: snapshot watch A,
swap the cable, snapshot B, preview the diff, plug the target and apply. Every write reuses an
already-proven per-category path - no new watch-write mechanism was invented - and the backend
re-checks the connected serial before every write (409 SYNC_TARGET_MISMATCH), so a plan built
for one watch can never be applied to another.

- **Backend `/api/sync/{snapshot,state,plan,apply,clear}`** (`desktop/backend/server.py`),
  category-generic. Four categories, all hardware-verified on a real Ambit3 Peak pair + Kailash:
  - **Settings** (0x1101) and **Sport modes** (whole CustomModes+Apps region mirror,
    byte-exact readback via new `tools/sync_write_sportmodes.py` + `dump_sportmode_regions.py`):
    **same model only** - sensors/hardware differ (Ambit3 Peak → Peak, Sport → Sport, ...).
  - **POIs** and **Routes** (item-list union / add-missing): allowed **across** models too, as
    plain geographic data, when both watches support them.
- **Mirror / two-way-merge** modes, A→B / B→A direction, per-category selection, a grouped
  dry-run **preview** before any write, and the serial guard. Desktop `SyncPage.qml` +
  `SyncService`.
- **POI write bug found & fixed (the hard one).** The Ambit3's `0x0b25` POI write only ever
  **appends** on its own - it never replaces or shrinks the list. The clear is the nav-region
  commit that must run *first*: `0x0b16` writes + `0x0b18` tail + **`0x0b04` commit** (which
  clears the POI SBEM region), *then* `0x0b25` sets the whole list - the SuuntoLink `poiimport`
  sequence. New `write_nav.py --set-pois-json` does exactly this (empty list = clear all), and
  packs POIs into ≤254-byte single-byte-length entries, never the extended `0xFF+u32` header
  (which the watch only emits on read and corrupts on write). Verified live: a watch left with
  34 duplicate POIs was cleared and set to a clean 9, routes untouched.

## 2026-08-30: back up the app's own database (activities + gear) to any folder (0.2.15)

André: "I believe we have backup of database, but I believe we don't know, can't choose where
to save the database". Investigation confirmed the gap: every existing "Backup" card saves the
connected **watch's** nav regions - the app's own SQLite databases (`activities.db`, which is
also where each activity's GPX/FIT text lives, and `gear.db`) had **no** backup path at all. On
desktop that made `activities.db` a silent single point of failure.

- **New "Your activities & gear" card on the Backup page**, always visible (app data exists
  with or without a watch). Two actions: *Create backup now* (writes to `~/SommetBackups`) and
  *Save to a folder…* (a `FolderDialog` - point it at a Dropbox/OneDrive/Drive-synced folder for
  keyless cloud backup, the same model as the watch-backup cards), plus *Open backup folder*.
- **`LocalFileService::backupDatabase()`** - pure local copy, no watch and no Python backend, so
  it works offline and with nothing plugged in. Writes a timestamped `sommet-data-YYYYMMDD-HHmmss/`
  folder containing `activities.db` (+ `gear.db` when present).
- **Consistent snapshot via SQLite `VACUUM INTO`** from a private second connection, not a raw
  file copy - can't tear even if a sync is writing the live DB. Verified: snapshot passes
  `PRAGMA integrity_check`, all 41 activities carried across with their `gpx_text` intact.
- Still **open** (tracked): a setting to relocate the *live* DB/tile cache, and a maps
  backup/destination option - see the storage-location roadmap issues.

## 2026-08-13: native Training program (planned moves) breakthrough + Suunto nomenclature

Two related pieces of work; see `training_program_andre.md` Finding 59 and its Nomenclature
block for detail.

- **Nomenclature made coherent with Suunto's own manual terms**, across the docs: **Training
  program / planned moves** (§3.39, native dated targets in the `TrainingProgram` flash
  region), **Interval workouts** (§3.18), **Suunto Apps** (§3.35). "Training plan" was our own
  drift and is retired. This also disambiguates the two features that had collided under the
  name "Training Program".
- **The Finding 58 desktop feature is a scheduled *Suunto App*, not a §3.39 Training program** —
  a workout gated on `SUUNTO_DAYS_AFTER_1_1_2000`, pinned to a sport-mode data field. Its page/
  service/routes (and `tools/training_plan.py`) are mislabelled; rename pending, feature set
  aside by André for now.
- **Native Training program / planned moves — real progress on the harder, previously-walled
  feature** (`tools/training_program.py`, the native region):
  - The region write is now **proven firmware-accepted** — the 0x0b21 `TrainingProgram` hash
    (empty sentinel when erased) changes after a write to SHA256 of the used extent, exactly.
    Findings 30–32 never ran this check; the write mechanism was never the problem.
  - **The header base date is a packed calendar date `[u16 year][u8 month][u8 day]`**, decoded
    from `TrainingProgramAreaConverter::createBinary` (its date helper is a Julian-Day-Number →
    Gregorian converter). Every prior test wrote a raw timestamp there, so the firmware read a
    garbage date — the real reason the feature never surfaced.
  - A decompile-correct, firmware-accepted write still did not surface a Today target on
    hardware; remaining suspects are a same-day date match, per-item validity, or an
    app-triggered re-parse. Region restored to empty; watch left clean.

## 2026-08-12: sport-mode creation/deletion and the multisport format, from André's new capture

- **`tools/sport_mode_manage.py`** - new tool, one file for this format per the project's
  own rule. Creates and deletes sport modes, and creates, edits and deletes multisport
  combos, reusing `custom_modes`/`custom_modes_write` and `write_nav.send_plan`, with the
  same "refuse to write what we cannot re-encode byte-exact" gate `custom_modes_edit.py`
  uses. `--selftest` replays André's `removeandaddsportsmodeandmultisport` capture and
  reproduces **all 16 real SuuntoLink transitions byte-exact** - the create/delete rules
  are SuuntoLink's, demonstrably, not ours.
- **The choreography, from the capture**: creating a sport mode is THREE region writes
  (append with no displays and `AppMeta {now, 0}`; the same mode with its 8 default
  displays and `{now, now+2}`; then the `SPORT_MODES` menu entry). Creating a multisport
  combo is ONE write and creates no exercise mode at all - a combo is purely a
  `SPORT_MODES` entry pointing at modes that already exist. Deleting a mode renumbers
  every leg index above it, which is the part that had to be got right.
- **The limits, now sourced rather than guessed**: 10 sport modes with a combo spending
  one of them (SuuntoLink's own `countSportModes`), 2 combos, 2-6 legs with repeats
  allowed, and a transition being an ordinary sport mode (activity 99) you create first
  that also costs a slot. Only three activities can be containers - Multisport, Triathlon,
  Adventure racing - from `activity.js`'s `getMultisportPhrases()`.
- **Two long-open questions closed as a side effect.** `UseHw 0x0004` is
  **UseAccelerometer**, not an unidentified sensor (`sport_mode.js` exports
  `useAccelerometer()`, and it matches the bit on all 11 modes), and `0x0080` is the
  **cadence pod**, which was missing from the list entirely. Separately, the old "Cycling
  decodes to 15 displays but the UI says 8/8" puzzle is answered: only `Type=10` displays
  are user screens, and counting just those reproduces SuuntoLink's own per-mode screen
  counts exactly.
- **`assets/sportmode_rows.json` regenerated** with three additions, all from SuuntoLink:
  `activityDefaults` (per variant, per activity - what a freshly created mode starts out
  as), `multisportActivities`, and the 2/6 leg bounds.
- Docs: full derivation appended to `custom_modes_andre.md`; `BUGS_ANDRE.md` items 20, 21
  and 23 updated - the format work is done on all three, what remains is the desktop and
  Android UI.

## 2026-08-11: BLE settings writes proven real; a route-write data-loss bug found and fixed; BLE scoped to an off-by-default Experimental Feature, macOS/Windows dropped

- **Settings writes over BLE, visually confirmed**: read the real settings blob, previewed
  a dry-run change, then sent two real writes - `backlight_brightness` and `display_dark`
  (dark -> light) - the watch's own screen visibly changed live over Bluetooth.
- **Real incident**: a route write reported success but wiped two of André's existing
  routes - `build_routes()` rebuilds the entire on-watch Routes region from exactly the
  GPX paths given, and neither the new BLE path nor the existing USB path had ever
  included what was already on the watch. Not a BLE-specific bug - identical gap existed
  over cable, just never triggered before. Root-caused and fixed at the source: new
  `write_nav.existing_routes_as_gpx()`, read by both `ble_routes.write_route()` and
  `server.py`'s USB handler before every real write, so an add-a-route no longer deletes
  what's already there. Confirmed live after the fix.
- Also found and fixed live: a silent-data-corruption bug in outgoing BLE writes larger
  than one ATT fragment (no pacing between notify() calls - fixed with real per-fragment
  delay), a `ble_bridge.BleBridge` shape mismatch against what `write_nav.py`'s functions
  actually need (`dry_run`/`sent` attributes, `command()`'s full signature), and two
  smaller bugs in the new route-preservation code itself.
- **Real scope decision**: BLE now sits behind a new, off-by-default "Experimental
  Features" toggle (Settings page) - cable stays the default. macOS/Windows BLE backends
  are dropped from scope entirely, not deferred. See `HANDOFF.md` Milestone 7 item 19.

## 2026-08-11: Garmin eTrex manuals linked, new SUPPORTED_DEVICES.md - written, NOT yet compiled/tested

- **Garmin manual links** (André added the two real eTrex guide PDFs to `manualslinks`):
  `GarminService.model`/`GarminModule`'s model field is free text off the watch's own
  `GarminDevice.xml` (e.g. "eTrex 30", "eTrex 32x"), not a codename, and Garmin's own manual
  pages group several models under one guide each - so this matches by family ("22x"/"32x"
  substring -> the eTrex22x-32x guide, everything else in the 10/20/30 generation -> the
  eTrex_10_20x_30x guide) rather than an exact key. Desktop: `HomeViewModel.garminManualUrl`
  + a new Manual field on the Garmin info row in `HomePage.qml`. Android:
  `garminManualUrlFor()` in `config/manuals.ts` + a manual row on the Garmin device card in
  `HomeScreen.tsx`.
- **New `SUPPORTED_DEVICES.md`**: every device this project targets (all 11 Suunto
  codenames + the two Garmin eTrex manual families), its manual link, and how the family
  match works - one place to check instead of re-deriving it from `_modelNames`/
  `manualslinks` each time.
- **Not yet built or hardware-tested** - PROJECT_RULES.md rule 4 (never compile without
  asking).

## 2026-08-11: per-device manual links + Home info layout - written, NOT yet compiled/tested

- **Device -> manual correlation**: new `manualslinks` at the repo root (Suunto's own
  ns.suunto.com Userguides PDF per model), mapped onto this project's existing codename
  table (`_modelNames` in `HomeViewModel.qml` / `SUUNTO_PID_NAMES` on Android) - one entry
  per supported device (Ambit, Ambit2/S/R, Ambit3 Peak/Sport/Run/Vertical, Traverse,
  Traverse Alpha, Kailash). Desktop: `HomeViewModel._manualUrls`/`manualUrl`. Android: new
  `android/src/config/manuals.ts` (`manualUrlFor()`), same table.
- **Desktop HomePage.qml**: the two Ambit3 info `Row`s became one `GridLayout` (André:
  "move clock up, and put the manual next to hardware") - Clock moved up next to
  Battery/Firmware, a new Manual link sits next to Hardware, GPS orbit kept its own row
  rather than being dropped. Exact target screenshot (`Screenshot from 2026-08-11
  19-48-07.png`) wasn't found on disk to check pixel-for-pixel - this is a reasonable
  read of "move clock up"/"manual next to hardware" pending André's visual confirm.
- **Android HomeScreen.tsx**: a "View manual (PDF)" row added to the Ambit device card,
  next to the existing Sync time row (`homeManualLink` i18n key, EN+FR) - Android's info
  card never had the desktop's Serial/Hardware/Clock row layout to begin with, so this is
  parity on function (a manual link exists), not a pixel-identical port of the desktop
  rearrangement.
- **Not yet built or hardware-tested** - PROJECT_RULES.md rule 4 (never compile without
  asking).

## 2026-08-11: desktop BLE reaches the actual UI - CONFIRMED WORKING END TO END

- **New "Connect via Bluetooth" button + passkey dialog on HomePage.qml**, backed by new
  `DeviceService` properties/methods (`connectBle()`/`disconnectBle()`/`submitBlePasskey()`,
  polling `/api/ble/status`). Everything through the previous entries only worked from
  Python scripts directly against the backend - this is the first time any of it is
  reachable from the app itself.
- **`/api/ble/connect` no longer blocks server-side** waiting for the watch to subscribe
  (used to, up to 25s) - a fresh pairing's passkey relay needs longer than that in the
  general case, so the client now polls status itself instead.
- New `POST /api/ble/passkey` endpoint.
- **Built clean on the first try, then confirmed live**: André paired a fresh Ambit3
  through the app's own dialog - screenshot shows `Suunto Ambit 3 Peak, Connected`,
  battery 100%, firmware 2.4.17, hardware 70.2.17414, serial XXXXXXXXXX. Three more real
  bugs fixed along the way, found only by testing this live: a startup-timing race in
  `/api/ble/connect`'s status reporting, an orphaned daemon process silently blocking new
  connect attempts from binding the control socket, and a stale pairing-agent log message
  still saying "NoInputNoOutput" after item 16 switched to "KeyboardDisplay". See
  `HANDOFF.md` Milestone 7 item 18.

## 2026-08-11: desktop BLE - activity-log transport proven (first request of three)

- New `tools/ble_logs.py` + `GET /api/ble/logs/summary`: the first of three real
  post-handshake `0x1200` requests in the activity-log sequence (found by decoding the real
  Suunto app's own capture). Confirmed live against real hardware: a 670-byte reply
  containing a live timestamp read straight off the watch's clock.
- The other two requests (paginated per-activity entries) are intentionally not
  implemented yet - the capture doesn't settle what ends the pagination loop, and guessing
  risks an infinite or silently-truncated read. See `HANDOFF.md` Milestone 7 item 17.

## 2026-08-11: desktop BLE - fresh pairing solved, clean serial recovered

- **Fresh pairing now works standalone on Linux**: registered a real `org.bluez.Agent1`
  with `KeyboardDisplay` capability (this watch family needs LE Legacy Passkey Entry, not
  Just Works or Numeric Comparison - confirmed from this project's own prior IO-capability
  decode). `RequestPasskey()` blocks until a human reports the passkey the watch is
  displaying, submitted via a new control-socket op / `ble_bridge.submit_passkey()`.
  Confirmed live: watch showed a code, submitted it, pairing completed, real device data
  read straight after - no more depending on the desktop environment's own Bluetooth applet.
- **Clean numeric serial** ("XXXXXXXXXX") now read via a real post-handshake `0x0b1e`
  request, reverse-engineered by decoding the real Suunto app's own capture directly
  (btsnoop + tshark). Previously only the handshake's raw hello id was available.
- **Two real bugs fixed** that were making retries look like protocol failures: the
  scanner's own "already seen" bookkeeping permanently blacklisted the watch after any
  dropped connection instead of allowing a retry, and the daemon subprocess wasn't properly
  detached, so it could die between tool calls independent of anything BLE-related.
- See `HANDOFF.md` Milestone 7 item 16 for the full story.

## 2026-08-11: desktop BLE - real handshake fix, confirmed working end-to-end on hardware

- **Fixed the actual protocol bug**, found by testing the bridge below against a real
  Ambit3: `ServerLink` was sending `0x0000` and waiting for a reply, the USB pattern - over
  BLE the watch pushes first (`0x1201`, then `0x0002` hello) and the phone must answer, not
  ask. Ported Android's already-proven native handshake responder
  (`protocol_ble.c`'s `libambit_ble_handshake_device_info()`) into `ServerLink`, and fixed
  the post-handshake driver-path flags (0x05, not `ble_link.py`'s client-role 0x0A).
- **Confirmed live**: real device identity (`fw 2.4.17`, `hw 70.2.17414` - exact match to
  this project's own documented value) parsed from the handshake, and a real post-handshake
  `0x0306` battery read (99%) - the first watch-facing BLE read to work through the actual
  app. See `HANDOFF.md` Milestone 7 item 15 for the full story, including a real pairing-
  agent gap hit along the way (fresh pairing needs a Bluetooth agent this project doesn't
  register itself yet).

## 2026-08-11: desktop backend can reach the BLE connection, not just USB

- **`tools/ble_server.py` gained a local control socket** (`ControlSocketServer`, Unix
  socket at `~/.cache/Sommet/ble.sock`) so it can stay the one long-lived process holding
  the watch's BLE connection open while other processes issue commands through it - it was
  previously only reachable from a terminal.
- **New `desktop/backend/ble_bridge.py`**: starts/stops the `ble_server.py` daemon and
  presents a `Link`-compatible `.command()`, so code that already knows how to read the
  watch's replies (`device_info.py`'s `read_device_info()`/`read_battery()`) works against
  it with no changes.
- **New endpoints** `/api/ble/connect`, `/api/ble/status`, `/api/ble/disconnect` in
  `desktop/backend/server.py`; `/api/device` now answers over BLE when a watch is
  subscribed. Daemon start, socket status, and clean teardown proven end-to-end on real
  Linux/BlueZ hardware this session; the watch-facing reply itself still needs a real watch
  in range to confirm. See `HANDOFF.md` Milestone 7 item 14 for the full architecture and
  what's still open (every other watch-facing endpoint still USB-only; macOS/Windows need
  their own GATT-server backend behind the same bridge interface).

## 2026-08-08: eTrex screen inset further; Workout Builder gets a real light/dark/system theme and text cleanup

- **eTrex icon screen inset further** - the white/grey-framed screen from the same day's
  earlier pass was still touching the body's own outline at this icon's small sizes; shrunk
  (0.74/0.5 of body size -> 0.62/0.42) with a bit more bottom margin so it sits clearly
  inside the frame.
- **`tools/workout_gui.py` (the Intervals launcher's actual UI) reworked, then rebuilt into
  `dist/linux/Ambit3 Workout Builder`** (the packaged binary `IntervalsService` launches -
  without a rebuild the running app keeps serving whatever was packaged before, which is
  exactly what happened mid-session here: the first round of fixes were correct in source
  but invisible until the binary was actually rebuilt):
  - Real light/dark/system theme (CSS variables + a `data-theme` cycle button,
    `light -> dark -> system`, persisted in `localStorage`) - previously just a bare
    `color-scheme: light dark` hint with no explicit light palette and no way to force one.
  - Intro text split into real paragraphs instead of one comma/semicolon-run-on block; the
    "Add to SuuntoLink" / SuuntoLink's own "Add Suunto App" picker relationship got its own
    dedicated paragraph, spelled out as two separate steps (this tool's button, then
    SuuntoLink's own picker) rather than folded into the compile explanation.
    "Important"/macOS-permission/disclaimer text moved out of the top of the page into a
    `#notes` section at the very bottom, so the page opens on the actual builder instead of a
    wall of caveats.
  - New inline Linux note (two paragraphs, split at "Either") explaining the real options
    since there's no native SuuntoLink for Linux: copy the compiled `.json` to a Windows/Mac
    SuuntoLink install, or run SuuntoLink under Wine/a VM on the same machine and do the same
    "Import compiled JSON" + "Add to SuuntoLink" steps there - explicitly marked untested/
    unsupported either way, not a documented path. The old "Open instructions" button (which
    just opened a README file saying roughly the same thing) was removed on Linux along with
    its now-dead backend route/handler (`/api/open-instructions`, `open_path()`) - the
    guidance lives on the page itself now, nothing to click for it.
  - `VARIANT_NAMES` (the compiled-app compatibility list) gets the same "Ambit3" -> "Ambit 3"
    spacing as `desktop/`'s own `HomeViewModel._modelNames` - the tool's own product name
    ("Ambit3 Workout Builder") is intentionally unchanged, only the Suunto watch model names
    it reports.

---

## 2026-08-08: Intervals menu, Ambit3 Peak icon export, eTrex icon redrawn against a real photo, "Ambit 3" naming

- **New "Intervals" nav entry (Suunto-only)**: launches `tools/workout_gui.py` (the App-Zone
  interval workout compiler, already packaged via PyInstaller - `dist/linux/Ambit3 Workout
  Builder`) as a real detached process rather than embedding a browser view in-app (would
  need `Qt6::WebEngine`, a dependency this project doesn't otherwise carry, just to duplicate
  what the user's own default browser already does once the tool's local server is up). New
  `IntervalsService::launch()` prefers the packaged build for the current OS (checked
  directly - only Linux exists so far), falling back to `python3 tools/workout_gui.py`; the
  repo-root path it needs is baked in at CMake configure time (`SOMMET_REPO_ROOT`), the
  same "fixed convention" reasoning `DeviceService`'s hardcoded backend address already uses.
  Live-verified: clicking "Open Workout Builder" opened a real browser tab on
  `127.0.0.1:8765` showing the real tool. New `IntervalsIcon.qml` (four bars, alternating
  low/high heights) redraws `tools/packaging/icon.png`'s own motif as a monochrome
  `color`-driven shape instead of embedding that raster PNG directly - keeps NavItem's
  selected-state color inversion working the same way it does for every other nav icon,
  which a fixed two-tone PNG sitting on a solid selected background would have broken.
- **Ambit3 Peak icon exported to Downloads**: no such asset existed inside `desktop/`
  itself (it draws the Ambit hero icon as a plain Material Symbols glyph, not a custom image -
  see `HomePage.qml`'s own comment on why a real product photo isn't embedded there, a
  licensing call, unrelated to this). The real one turned out to already be sitting in the
  decompiled SuuntoLink assets, found via the codename match confirmed elsewhere in this repo
  (`ambit3peak_Emu-fw...zip` -> codename "Emu"): `assets/WIndows apps/suuntoapp_local/img/
  watch-emu.png`, copied to `~/Downloads/Ambit3_Peak_Icon.png`.
- **eTrex icon redrawn against a real reference photo** (`etrex10.jpg`) instead of the first
  pass's guessed silhouette: removed the antenna "bump" (a real eTrex 10 has a flat/rounded
  top, no dome - that detail belonged to a different model), added the real side button nubs
  (up/down/menu on the left, back/page on the right) and the backlight-button circle, and
  enlarged the screen to fill most of the lower body instead of a small upper strip. Follow-
  up same day: screen fill changed from solid grey to white with a grey frame, closer to a
  real monochrome GPS LCD than a flat grey block.
- **"Ambit3" -> "Ambit 3" spacing** added everywhere the app displays a Suunto model name
  (`HomeViewModel._modelNames`' whole Ambit2/Ambit3 family, its static fallback, and
  Settings' "Supported devices" list) - explicit request, applied consistently rather than
  just the one Home-screen instance first reported.

---

## 2026-08-08: Real-hardware follow-ups - map zoom actually fits now, Garmin re-detects live, Ambit disconnect no longer gets stuck

- **Map auto-fit zoom, second pass**: the first fix (padding margin 0.8→0.65) still cropped
  the track on one side, confirmed by zooming into the actual screenshot pixels rather than
  guessing ("as you can see the route still doesn't fit totally when you are inside the
  activity"). Tightened the margin further (0.65→0.5) and moved the initial-fit trigger
  (`Component.onCompleted`, `onTrackPointsChanged`) to `Qt.callLater(_refitZoom)` to rule out
  a layout-timing race in deeply-nested items (`Card`→`Column`→`Item`→`MapView`) not having
  their final resolved width/height yet on the first call. Confirmed live against the same
  real eTrex "Current Track" file ("now the map is fixed").
- **Garmin device state going stale on Home** ("I had two devices connected at the same
  time. It only shows one, and it takes a bit of time to re-detect the etrex after I unplug
  the suunto"): `GarminService::detect()` used to only ever run once, from `HomePage.qml`'s
  own `Component.onCompleted` - if you're already on Home when the other device's state
  changes, nothing re-triggers it. Unlike `DeviceService`'s Ambit3 polling (a real USB round
  trip through a Python subprocess, deliberately not polled continuously), `detect()` here is
  a cheap filesystem check (`QStorageInfo` + one small XML file) - now runs on its own
  continuous 2s `QTimer`, decoupled from page navigation, only re-parsing activity/route
  files on an actual connect-state transition rather than every tick.
- **Self-caused regression, found and fixed same day**: the earlier "if watch is connected
  don't refresh, remove the refresh button" change (this same file, 2026-08-08 entry below)
  had no mechanism left to ever notice a *subsequent* disconnection once
  `DeviceService::deviceInfoOk` went true - no timer running, no button to fall back on. Real
  symptom: "it is blocked on ambit connected even if it disconnected." Fixed with a slow
  10s heartbeat (`m_heartbeatTimer`) that only runs while connected, distinct from the fast
  1s "searching" `m_pollTimer` - a real disconnect is now noticed within a bounded time
  without going back to continuous fast polling.

---

## 2026-08-07: Qt's OSM plugin abandoned too - a plain direct tile renderer instead; real connection-speed fix; Runalyze corrected

- **Maps, for real this time**: the "missing API key" watermark survived two separate
  parameter-based fixes against Qt's `"osm"` GeoServices plugin. Before guessing a third
  time, ran `strings` on the actual installed plugin binary
  (`libqtgeoservices_osm.so`) and the core `libQt6Location.so` - **zero** occurrences of
  any documented `osm.mapping.*` parameter name anywhere in either. This Qt 6.12 build's
  plugin doesn't match what's documented, full stop. `MapView.qml` is now a plain, direct
  XYZ slippy-tile renderer - no GeoServices plugin, no `Qt6::Location`/`Qt6::Positioning`
  dependency at all, standard Web Mercator tile math (the same formula every slippy map
  uses), a `Canvas` for the track polyline (a long-stable QML API, not a newer
  version-sensitive one like `QtQuick.Shapes`). Every caller kept the exact same public API
  (`latitude`/`longitude`/`zoomLevel`/`trackPoints`/`showMarker`) - none of them changed.
  CyclOSM's click not doing anything was a real, separate bug in the same batch (see below).
- **A real QML scoping bug, found in the same log check**: `oauthDialogService = modelData`
  inside a `Repeater` delegate's `TapHandler` was writing to the wrong scope entirely
  (`Error: Invalid write to global property`) - needed `root.oauthDialogService =`.
  Silently broke the Runalyze/Strava status dialog and was very likely why CyclOSM's radio
  button appeared to do nothing too (same file, same session).
- **Removed the offline MBTiles checkbox** - a "future, not built" placeholder with no real
  function, asked to be removed rather than sit there half-implemented.
- **Home was slower to show "Connected" than the real Android app - found why, fixed
  properly, not just papered over**: `DeviceService.refresh()` used to also fetch
  `/api/nav` (a full read of the Waypoints+Routes flash regions, ~146KB over USB) purely to
  use its success/failure as the connectivity signal - checked directly, nothing in the UI
  ever showed `navOk`/`navRawOutput` otherwise. `/api/device` (a single ~40-byte `0x0000`
  command, already being fetched in parallel) is a real, much faster connectivity signal on
  its own. Removed the nav fetch from `DeviceService` entirely - `HomeViewModel` now checks
  `deviceInfoOk` instead of the old `navOk`.
- **Real auto-retry added**, matching what the real Android app does on its own Home screen
  (poll while searching for the device on startup) - a bounded `QTimer`-based retry (6
  attempts, 3s apart) on connection failure, found missing via real testing ("it didn't
  refresh automatically... like it was implemented on android version").
- **Raw technical errors no longer shown directly in the UI** - "Error transferring
  http://127.0.0.1:8766/api/nav - server replied: Bad Gateway" is accurate but not useful
  to look at; `DeviceService` now shows a plain "Watch not connected" and logs the real
  detail to a real file (`QStandardPaths::AppDataLocation`/`sommet.log`) instead, so
  nothing is actually lost, just moved somewhere a person debugging this can find it without
  it being thrown at whoever's just using the app.
- **Activities got a real "Retry" button** on its error state - the only way to retry used
  to be navigating away and back (which happens to re-trigger the fetch since Main.qml's
  `Loader` recreates the page, not exactly discoverable) - a real problem if the page's
  first load raced the watch still connecting on startup, which is very likely what
  happened in the "activities couldn't load" report.
- **Runalyze corrected**: checked the real Android app's own code
  (`src/services/ApiRunalyze.ts`) after being corrected - it's simple personal-API-key auth
  (a single token header), **not OAuth** as this project wrongly assumed initially. Now set
  up for real in `ConnectionsService`/Settings, the same way Intervals.icu already was.
  Only Strava genuinely needs real OAuth (confirmed: `src/services/ApiStrava.ts` has a real
  registered client ID/secret, authorize/token URLs, refresh tokens) - still honestly
  unbuilt, not faked.

Not yet re-confirmed live against real hardware - this is a lot of change in one round
(maps rebuilt from scratch twice, the connection-speed path restructured) and deserves a
real, careful look before assuming it's actually fixed rather than just plausible.


## 2026-08-07: a full real-testing round - maps' real "missing API key" cause, real track/pin rendering, real POI import from GPX, real Connections, real IP-based weather location

A big round of real, hands-on-hardware feedback, each item root-caused and fixed rather than
guessed at:

- **Maps really did show a "missing API key" watermark** - real, not a misdiagnosis on
  André's part. Root cause: Qt's `"osm"` plugin, in its default configuration, routes every
  tile request through Qt's own shared proxy (`maps-redirect.qt.io`), which gates/rate-limits
  unregistered traffic - OpenStreetMap's own tiles were never the ones asking for a key.
  Fixed by setting the plugin's own `osm.mapping.host` parameter to a real tile server
  directly (`osm.useragent` set too, since tile providers' usage policies expect a real
  identifying user agent, not a blank one) - bypasses that proxy entirely. Confirmed via
  Qt's own current docs (doc.qt.io/qt-6/location-plugin-osm.html), not guessed.
- **Real provider choice added**: OpenStreetMap and CyclOSM, both real and working (same
  standard tile-addressing scheme the override mechanism needs). Esri World Topo and IGN
  were asked about specifically - not offered, for real reasons: Esri uses a different tile
  scheme (z/y/x order, no file extension) this mechanism doesn't support, and IGN has the
  same scheme mismatch on top of being France-only coverage.
- **Maps never actually drew anything on top of the tiles** - every route/activity/POI
  preview just centered the map on content without rendering it, so imported GPX tracks and
  POI coordinates showed a plain map with nothing marked. `MapView.qml` now takes real
  `trackPoints`/`showMarker` and draws a real `MapPolyline`/pin - wired into Routes' import
  preview, POIs' Add form, Activity cards, and Activity detail.
- **Activities was a blank white screen while loading** - real bug, not a crash: no loading
  indicator existed at all, and the real ExerciseLog read takes a couple of minutes (~5.3MB
  over USB). Added a real "this can take a couple of minutes" message.
- **Routes' "no routes / couldn't read it" message was ambiguous** - showed the same text
  for a genuinely empty watch (confirmed live: the reference watch currently has zero
  routes) and a real read error, both with an empty trailing `lastError` either way. Split
  into two distinct, honest messages.
- **POI import from GPX, built for real** - confirmed missing, confirmed present and
  working on the real Android app (`oss/opensportsync-main`'s "POI import (GPX file and
  manual coordinates)"). Parses real `<wpt>` waypoints (GPX's own POI element, distinct
  from `<trkpt>`/`<rtept>`); submitting each one still goes through the same honest
  `addPoi()` 501 as manual entry, since the actual watch-write isn't in this repo's tools
  yet either way.
- **Route export's disclaimer was stale** (said "not built yet" when the real Android app
  has shipped it since V2/0.2.1) - corrected, and the fabricated search-by-name filter on
  Routes' on-watch list removed (didn't reflect the real, simpler Android workflow).
- **Connections went from static/unclickable to real** - checked the real Android app's own
  implementation first this time (`src/services/ApiIntervalsIcu.ts`) rather than guessing:
  Intervals.icu uses simple personal-API-key auth (HTTP Basic, athlete ID + key from
  intervals.icu's own Developer Settings), not OAuth - genuinely implementable, so a new
  `ConnectionsService` (QSettings-backed local storage) plus a real credential dialog now
  exist on both Home and Settings. Strava/Runalyze are clickable too, honestly stating real
  OAuth (a redirect flow) isn't built rather than staying inert or faking it.
- **Weather gained real computer-based location** - IP geolocation (ip-api.com, no key),
  since desktops have no GPS; stated as approximate/city-level, not overstated as precise.
- **About was missing the LICENSE/CREDITS.md content that already existed in the repo** -
  added real GPLv3 + full credits text to the in-app About section, not just repo files
  nobody opening the app would ever see.

Also, precisely: a real backend serialization bug from the previous round
(`ThreadingHTTPServer` letting concurrent requests race each other for the watch's USB
connection) was fixed with a `threading.Lock()` in `server.py` - not yet re-confirmed live
under this round's testing, worth watching for if "still not openable" reappears.

**Not yet done, known real gaps**: GPS orbit validity on Home (separate query, never wired
into this app - "Not available yet" means the feature doesn't exist yet, not that the data
is stale), and cross-page navigation from Home's Connections card to Settings (no shared
navigation state between Loader-loaded pages yet, real but small plumbing).


## 2026-08-07: MapLibre-to-osm swap confirmed real on hardware, plus one more real bug: the backend's own concurrent requests race each other for the watch

Ran the Qt-osm-plugin build against real hardware (Routes GPX-import, Backup, Settings,
Home). **No crash anywhere in the session** - a real difference from every MapLibre-backed
run before it, which crashed within a page or two every time. The Routes import map
rendered real tiles (previously blank/black). Both accuracy fixes from the entry below
(Settings' "Maps"/"About" text, Weather's city name) confirmed live: Weather correctly
showed "Paris" above the temperature.

**One more real bug, found in the same session**: Backup and Firmware both failed with
`write_nav.py`'s new "still not openable after 5 tries" message, and Home hit a nav "Bad
Gateway," all within about 40 seconds. Root cause: `backend/server.py` uses
`ThreadingHTTPServer` - every incoming request gets its own thread - and the app fires
several independent requests close together in normal use (Home's device+weather refresh,
each page's own `onCompleted`, a Backup/Firmware check). Each of those calls
`run_tool()`, which opens the watch's USB connection fresh in its own subprocess; only one
process can hold it at a time, so concurrent requests from different threads genuinely race
each other for it - a real, correctly-reported failure, just not one the reconnect-race
retry (`Link.open()`'s 5 tries/2s) was built to cover, since that's about a single caller
retrying, not two callers colliding. Fixed with a single `threading.Lock()` around
`run_tool()` in `server.py`, serializing every watch-touching backend call regardless of
which HTTP request thread it came from - the correct fix (deterministically avoids the
race) rather than a bigger retry budget (would just narrow the window, not close it).

Not yet re-confirmed live (needs the backend restarted and another real session) - real
next step, alongside actually confirming Activities and POIs specifically, which this
round's screenshots didn't capture.


## 2026-08-07: MapLibre replaced with Qt's own "osm" plugin - real crashes on real hardware, root-caused and swapped out

A second round of real testing (POIs, Routes' GPX-import preview, Activities) found MapLibre
itself - not just the GridView instantiation-count issue from the entry below - genuinely
unstable: `std::bad_alloc` crashes on real hardware, reproducible even with
`LIBGL_ALWAYS_SOFTWARE=1` forcing pure software OpenGL rendering, which rules out "just a
buggy Intel driver" as the explanation (confirmed separately: this machine's GPU is a real
OpenGL 4.2 core profile part with 1536MB shared VRAM, not unreasonably limited on paper).
Something in `maplibre-native-qt`'s own rendering path is unstable here regardless of
renderer.

**Switched to Qt's own built-in `"osm"` GeoServices plugin** - real OpenStreetMap tiles
(same source, same attribution requirement, already correctly handled), ships with Qt
itself, no separate native library, no ~1.7GB build, no `QT_PLUGIN_PATH`/`QML2_IMPORT_PATH`
setup. `MapView.qml` needed one real change (`Plugin { name: "osm" }` instead of
`"maplibre"` + its style-JSON parameter; `map.copyrightsVisible: false` since this app's own
attribution overlay already covers it) - everything above it (`MapService`, every page/card
using `MapView`) needed zero changes, confirming the spec's own "the UI must never care
where tiles come from" abstraction actually held. `CMakeLists.txt` lost the whole
`find_package(QMapLibre ...)` block and gained `Qt6::Positioning`/`Qt6::Location` instead
(already-installed Qt modules, no extra build step). `assets/map/osm-raster-style.json`
(MapLibre's own style file) is now unused, left on disk but out of the build.

Considered and ruled out: IGN (the tile source `oss/opensportsync-main`'s Android app also
uses) - France-only coverage, not a fit for a worldwide default.

Real clean rebuild (not incremental - CMake cache fully regenerated to avoid stale MapLibre
references) succeeded, app launches clean. Not yet re-confirmed on real hardware that this
actually fixes the crash (that needs eyes on Activities/Routes-import/POIs again) - real
next step, but every known cause of the previous crash (the heavy native renderer itself) is
now gone from the binary entirely, not just worked around.

**Same round, a real accuracy fix on Routes**: the "On the watch" section's disclaimer
claimed real GPS-point route export "isn't built yet" and paired it with a search-by-name
filter that implied more interactivity than the real capability. Checked against
`oss/opensportsync-main`'s own `CHANGELOG.md`: real GPS-point route export ("read
routes/waypoints from the watch, save as GPX") shipped in that app's real V2 (0.2.1) - the
disclaimer was stale, same category of mistake as the earlier POI one. Fixed: corrected the
disclaimer to say the capability is confirmed real (elsewhere), just not yet ported into
this repo's own `tools`/`RouteService`, and removed the search box since it didn't reflect
the real, simpler on-Android workflow.

**Same round, a real weather improvement**: `WeatherService` now reverse-geocodes
latitude/longitude into a place name via Nominatim (OSM's own geocoder, no API key - same
provider this app's map tiles already come from) and `WeatherCard.qml` shows it above the
temperature. Same "just don't show it" failure handling as weather data itself if the lookup
fails.


## 2026-08-07: first real end-to-end run - four real bugs found and fixed against real hardware

With the app actually built and launched (see the entry below), André ran it for real against
the connected watch and reported back what broke - screenshots, not just logs. Four separate,
real bugs, each found and fixed the same way: reproduce directly, find the actual root cause,
fix it precisely.

**1. Every page's cards overlapped each other.** `Card.qml`'s content container was a plain
`Item`, whose `implicitHeight` is always 0 regardless of children - unlike `Column`/`Row`, a
bare `Item` doesn't compute implicit size from its content. Every card collapsed to just its
padding, so the next card in a page's Column started drawing over whatever the previous one
actually rendered. Fixed by binding to `contentItem.childrenRect.height`/`width` instead,
which does track children's real bounds. Confirmed with real before/after screenshots -
every page (Home, Settings, Backup, POIs, Routes) now spaces correctly.

**2. Activities always failed with "Bad Gateway", hiding all 7 real recorded moves.**
`exercise_log.py`'s `to_fit()` deliberately raises on an entry with zero GPS points (a real,
unremarkable case - this watch has one, a 7-second accidental start/stop) since a FIT file
needs a track to build records from. `main()` never caught it, so one ordinary entry crashed
the whole run and `server.py`'s `_handle_activities()` correctly reported that as a 502 -
discarding the 6 other, perfectly good entries along with it. Fixed in `main()`: catch that
specific `ValueError` per-entry, skip FIT for that one entry (its GPX, which doesn't need
GPS points, is unaffected), and keep going. Confirmed live: `/api/activities` now returns
all 7 entries, the GPS-less one correctly marked `has_fit: false`.

**3. The watch looked disconnected right after a physical reconnect, and Refresh didn't
seem to help.** Root cause traced through `lsusb`/`getfacl`/sysfs, not guessed: `write_nav.py`
opens the watch through `hid`, which (confirmed by checking which `.so` Python actually
loads) is the **libusb**-backed variant of the `hidapi` package, not the separate `hidraw`
module - meaning the already-installed `/etc/udev/rules.d/99-suunto.rules` (written for
`SUBSYSTEM=="hidraw"`) has never actually done anything for this transport. Real permission
for this backend comes from `/dev/bus/usb/<bus>/<device>`, granted dynamically per desktop
session by systemd-logind's "uaccess" ACL tagging - and there's a real, short race between
the kernel creating that device node on plug-in and logind finishing that tagging. A request
landing in that window fails with a real, correctly-reported "none of them openable" error
that would have succeeded half a second later. Fixed with a bounded retry (5 attempts, 0.4s
apart) in `Link.open()`, and rewrote the error text to describe the actual mechanism instead
of the hidraw advice that was never applicable. Confirmed: current device node reads
`crw-rw-rw-` already, so the fix specifically targets the reconnect race window, not a
persistent misconfiguration.

**4. Maps never rendered tiles anywhere - attribution text showed, the map itself was
blank.** The app's log (only visible once a page with a map actually loads, not at
cold-launch) was full of `QGeoServiceProvider::NotSupportedError`. Cause: `maplibre-native-qt`
installs its actual map-rendering plugin as a native Qt **GeoServices** plugin
(`plugins/geoservices/libqtgeoservices_maplibre.so`) - a completely separate discovery
mechanism from `QML2_IMPORT_PATH` (which only covers the QML-visible `MapLibre.Location`
import, already working). Qt's plugin system needs `QT_PLUGIN_PATH` pointing at the
directory *containing* `geoservices/`, which nothing had ever set. Fixed by adding it
(alongside Qt's own plugin directory, so window-system plugins like `xcb` stay found too)
and persisting it in `~/.bashrc` next to the other Qt environment variables from the build
setup below. Not yet re-confirmed visually (needs a real screenshot of a map-bearing page
after this fix) - real next step.

---

## 2026-08-07: first real Qt6 build - `desktop/` compiles, one real bug found and fixed

The build gap flagged since `desktop/` was first written - "structurally correct Qt6/QML,
but nobody has actually compiled this yet" - is closed. Built for the first time, on André's
own Linux Mint (Ubuntu-based) machine, with real terminal access shared between André and
this session.

**Environment, for anyone reproducing this:**
- Qt 6.12.0 via `aqtinstall`/`pipx` (`sudo apt install qmake6`'s own suggestion would have
  installed an unrelated, much older system Qt - the distro's own `apt` package for Qt6 tops
  out at 6.4.2, below the `6.5` this project's `CMakeLists.txt` requires). `aqt`'s CLI calls
  the architecture `linux_gcc_64`; it actually installs into a directory named `gcc_64` - a
  real gotcha worth remembering, cost one failed `qmake6: command not found` round trip.
- System libs `qt_add_qml_module`'s Wayland/EGL plugin dependencies needed that weren't
  installed by default: `libwayland-dev`, `wayland-protocols`, `libgles2-mesa-dev`,
  `libegl1-mesa-dev`.
- `maplibre-native-qt` - no packaged version exists anywhere, built from source (its own
  `docs/Building.md`, Ninja + OpenGL backend). Needed `ccache`, `libicu-dev`,
  `libxcb-xkb-dev`, `ninja-build`, plus Qt's own `qtlocation` module (separate from
  `qtpositioning`, easy to miss). ~1.7 GB cloned (it vendors the full MapLibre native
  rendering engine as a submodule), all 535 build targets succeeded clean. Given the
  machine's internal disk only had 8.9 GB free, everything large - the Qt SDK itself, the
  MapLibre clone/build/install, and the `ccache` cache - was deliberately kept on the
  external drive `sommet` already lives on, not the internal disk.
- Machine has 4 cores but only ~8.8 GB available RAM and no swap - built at `-j2`, not
  `-j4`, specifically to avoid an OOM kill partway through a long native C++ build.

**The one real compile bug, found and fixed:** every one of the app's six `QML_SINGLETON`
C++ service classes (`DeviceService`, `WeatherService`, `ActivityService`, `RouteService`,
`PoiService`, `BackupService`) failed identically - "was not declared in this scope" inside
`qt_add_qml_module`'s auto-generated `sommet_app_qmltyperegistrations.cpp`. Root cause: that
generated file looks up each header by bare filename
(`#if __has_include(<deviceservice.h>)`), not by its real path under `src/services/` -
without that directory explicitly on the include path, every check silently fails and the
`#include` gets skipped. Fixed with one line, `target_include_directories(sommet_app PRIVATE
src/services)` in `CMakeLists.txt` - see `desktop/README.md` for the same note in
context. Confirmed on real hardware, not simulated: `python3 tools/selftest.py`-style
before/after, the binary (`build/sommet`, 3.1 MB) exists and links after the fix, didn't
before.

**Follow-up, same session: a second real bug, found by actually running the binary.**
Launched it for the first time (backend bridge running, real display) and every page was a
storm of `Unable to assign [undefined] to QColor/double/int/QString/bool` - Theme and Icons
(and every other QML singleton: FeatureFlags, DeviceCapabilities, MapService, and all four
ViewModels) had every property come back undefined. Root cause, found in the generated
`build/SommetUi/qmldir`: entries read `Theme 1.0 qml/Theme.qml` instead of `singleton Theme
1.0 qml/Theme.qml` - the `singleton` keyword was missing for every one of those 9 types.
`CMakeLists.txt` had `set_source_files_properties(qml/Theme.qml PROPERTIES
QT_QML_SINGLETON_TYPE true)` *after* `qt_add_qml_module()`, but `qt_add_qml_module` reads
that property while generating `qmldir`, at the time it processes the file list - setting it
afterward is too late, every file got registered as an ordinary type instead. Fixed by
moving that whole block above `qt_add_qml_module()`. Rebuilt, relaunched: **zero QML
warnings, zero errors**, confirmed directly in the generated `qmldir` (`singleton Theme 1.0
...` now present) and in the running app's own log (empty, where it used to be a wall of
errors).

**Still not yet done**: the app has been launched and starts clean, but nobody has looked at
the actual rendered screen yet, or exercised it against the real watch through the GUI.

## 2026-08-07: shared-core investigation - a real finding on both the write mechanism and this project's own GPL boundary

Started as "step 1" of merging `csrc/`'s navigation code and the Android app's vendored
`libambit` into one shared library. Turned up two things worth recording precisely before any
more of that work happens.

**openambit already has a real sport-mode write implementation - just disabled for Ambit3.**
`assets/openambit-master.zip`'s `src/libambit/sport_mode_serialize.c/h` (Emil Ljungdahl, 2014,
with its own unit test) is a complete encoder for exactly what this project needed to build:
settings, displays, rows, sport-mode groups, and app data - the earlier "nobody has built
build_settings()/build_display()/build_mode()/build_sport_modes_table()" framing was wrong.
It's real, it's vendored (unused) in `oss/opensportsync-main`'s Android build too. Confirmed
why it's never fired for this watch: `device_driver_ambit3.c`'s driver table has `NULL, //
sport_mode_write` and `NULL, // app_data_write` - Ambit3 support was deliberately never wired
up, only Ambit1/2 (`device_driver_ambit.c`) got it. Traced the actual transport
(`pmem20.c`): `sport_mode_write`/`app_data_write` call the bare chunked writer
(`libambit_pmem20_data_write`) with **no finishing step**, unlike the sibling `gps_orbit_write`
(enabled for Ambit3, and already proven working on real hardware via `sgee.py`), which does
the same chunked write **plus a tail command with an optional SHA-256 hash**. A concrete,
testable hypothesis for the `workout_install.py` "app error" bug: the missing tail/commit
write, not the wrapper bytes originally suspected. `PMEM20_SPORT_MODE_START` (`0x2000`) and
`PMEM20_APP_START` (`0x927c0`) match this project's own independently-discovered region
addresses exactly - strong cross-confirmation this is the right mechanism.

**This project deliberately keeps GPL code out of `sommet`, on purpose - almost missed
that and copied `libambit` straight in.** `csrc/test/crypto.c`'s own header says it plainly:
CRC16/SHA-256 are reimplemented there specifically "so the serializer can be built without
copying GPL code into this repository." `device_driver_ambit3_navigation.c` was written as a
clean-room module meant to be *dropped into* an openambit-derived tree, not to have
openambit's tree pulled into this one - confirmed already happening in practice: it's
byte-identical in `oss/opensportsync-main`'s vendored `libambit/`. Corrected course before
writing anything: no openambit source was copied into this repo.

**Built instead**: `tools/custom_modes_write.py` - a clean-room Python encoder (not derived
from `sport_mode_serialize.c`'s text, built from this project's own already-documented,
byte-verified format spec in `custom_modes_andre.md`) for the BXml tag tree: settings,
displays, display fields/shortcuts, rules, app-meta, and the `SPORT_MODES` table including
multisport combos. `--selftest` round-trips real, byte-verified example values (Openwater
swim's ActivityID/CustomModeID/UseHw, the exact `EXERCISE_MODES_TYPE` header bytes
`custom_modes_andre.md` transcribed from the real dump, Triathlon's confirmed 5-leg/104-byte
encoding) through `build_*` then `custom_modes.py`'s own trusted `decode_*` functions and
checks for exact equality - passes. `tools/selftest.py` stays 25/25, additive only.

**Scope, stated precisely - this is not write-ready yet**: `custom_modes_write.py` covers the
BXml body only (confirmed ~10240 of the region's 12288 bytes). The remaining tail - presumed
header/checksum by analogy with Routes/Waypoints, per `custom_modes_andre.md`'s own
"Traced further" section - was never confirmed and isn't built here. Also still open: a C
port (mirroring how `device_driver_ambit3_navigation.c` was built and cross-verified against
its own Python reference via `c_reference.py`), and testing the tail/commit hypothesis above
against real hardware. Parked for now alongside the sport-mode write-path scoping from the
entries below - same underlying feature, converging investigations.

**Follow-up, same day: real hardware confirms the write mechanism, and a real decode gap was
caught and fixed by testing against live data before writing.** Round-tripping the encoder
against a live-read `CustomModes` dump (decode -> rebuild -> compare) turned up two BXml tags
this project's decoder had been silently dropping since 2026-08-05: `SPORT_MODE_ORDER`
(`0x2fe`, a persistent per-slot ID that survives deletion - values 1-10 skip 8, the deleted
Alpine skiing slot) and `SPORT_MODE_APP_META` (`0x2ff`, present only on the 3 app-carrying
slots, a timestamp a few seconds after that mode's own `EXERCISE_MODES_APP_META`). Both now
decoded and encoded; the encoder round-trips **byte-for-byte identical** to the real watch's
current `CustomModes` region. Separately, found the region also has ~222 bytes of genuinely
undecoded structure past the BXml body (offsets 7416-7637 on this watch) that even openambit's
own code never figured out (hardcoded as a verbatim constant, `UNKNOWN_DISPLAYES`) - flagged,
not touched, not written over. Real next step, tracked separately.

With the encoder verified against live data, tested the write mechanism itself: read
`CustomModes` fresh, wrote the *exact same bytes* back (zero content change) using
`write_nav.py`'s existing generic writer (`send_plan`) with `ambit_format.py`'s own
pre-existing `HASH_PADDED` classification for this region (recorded 2026-08-05, by analogy
with Routes/Waypoints, never empirically confirmed until now) - 12 chunked `CMD_DATA_WRITE`s,
one padded-region-SHA256 `CMD_DATA_TAIL`, one `CMD_NAV_COMMIT`. **Confirmed on real
hardware: the watch accepted it, and a fresh read back afterward is byte-for-byte identical.**
This is the actual missing piece from the "app error" bug - not the GpsSGEE-style tail
hypothesized earlier in this document, but the full Routes/Waypoints-style closing sequence
(chunk writes + padded hash + commit), now confirmed empirically rather than guessed. Real
next step: retry the app-install path (`workout_install.py`) with this now-confirmed
sequence instead of its previous, incomplete one.

**Follow-up, same day: the ~222-byte trailing block solved - stale flash residue, not a new
format.** The gap between the BXml body (7416 bytes) and the full 12288-byte region wasn't
blank as assumed - 222 non-`0xff` bytes there turned out to be a literal leftover copy of
Triathlon's own `SPORT_MODE` entry from before `SPORT_MODE_ORDER` existed on this watch
(104 bytes, the pre-discovery length, byte-for-byte matching Triathlon's real current name/
ActivityID/leg sequence), plus a scrap of Trekking's data - ordinary flash write-history
residue, most likely from around the Alpine-skiing deletion, not a third on-device format.
Full derivation, including the offset-realignment that made it parse cleanly, in
`custom_modes_andre.md`. Confirms the encoder's current `0xff`-padding of everything past
the BXml body is fine going forward - nothing there needs reproducing.

**Follow-up, same day: C port built and cross-verified, dropped into both apps.**
`csrc/device_driver_ambit3_sport_modes.c/h` - a clean-room C port of
`custom_modes_write.py`, same convention `device_driver_ambit3_navigation.c` already
established (bounds-checked writer, every computed offset checked against the region's real
size before touching memory, per this project's own standing rule about flash writes).
Cross-verified the way routes already are: `csrc/build/sport_modes_harness` builds the exact
same synthetic mode + two sport-mode slots as the Python selftest, and
`tools/sport_modes_c_reference.py` demands the resulting 12288-byte region be byte-for-byte
identical between C and Python - passes (434-byte body, confirmed identical). Wired into
`make -C csrc test` and `tools/selftest.py` (now 26/26). Dropped into
`oss/opensportsync-main`'s vendored `libambit/` alongside the navigation module - its
`CMakeLists.txt` globs `libambit/*.c`, so it's picked up automatically, no build-file edit
needed. **Not wired to anything yet, on either side** - no JNI bridge call on Android, no
caller in `desktop/`'s backend - deliberately, since nothing here has touched a real
watch. That's the next real step, alongside the still-open region-closing-structure question
and the tail/commit-write hypothesis from the entry above.

## 2026-08-07: found `opensportsync-main` is real, actively developed, and unversioned

Discovered while following up on André's "V3.1 added garmin etrex usb support" - the
`GARMIN_USB_IMPORT_SPEC.md` path he gave (`oss/opensportsync-main/`) turned out to be a
sibling folder on the same mounted drive as this repo (`/media/skinnie/.../oss/`), not a
subfolder of `sommet`. Confirmed it's a real, mature, currently-developed React Native
Android app - v0.2.1 shipped per its own `CHANGELOG.md`, v0.3.0 (BLE) in progress, 14
completed architecture phases including real Strava/Runalyze/Livelox OAuth2 (PKCE S256), IGN
map tiles, and a real Kotlin+NDK USB bridge to `libambit` - not a disposable "test base" as
earlier framing in this document assumed. `HANDOFF.md`'s "full pivot away from
opensportsync"/"superseded" language (written 2026-08-06, before this was found) was
premature and has been corrected - see its "Two real apps" note.

**Separate, more urgent finding**: `oss/opensportsync-main` has **no git repository at all**
(`sommet/.git` exists, `oss/opensportsync-main/.git` does not, confirmed with `find`
across the whole mount). Real, versioned-by-changelog, substantially-featured software with
zero version control is a real backup/history risk independent of any decision about how the
two apps relate - worth fixing on its own.

## 2026-08-07: serial number + hardware version on Home, firmware backup UI

Both requested after the entries below, now built:

- **Home** shows serial number and hardware version now (a second stat row, next to
  battery/firmware/GPS orbit) - `HomeViewModel.serialText`/`hardwareText`, reading properties
  `DeviceService` already had from the device-info work.
- **Backup page** gets a real "Firmware" section: checks for the latest firmware
  (`BackupService.checkFirmware()` -> `GET /api/firmware`) and can save it locally
  (`downloadFirmware()` -> `POST /api/firmware/download`, backend saves straight to
  `~/SommetBackups/firmware/`, no base64-through-JSON detour for a 2 MB file). **Carries an
  explicit, bold, always-visible warning, exactly as asked**: this is for backup only, there
  is no known way to flash the watch over this protocol, and the only supported firmware
  update path is Suunto's own official app.

Both new backend endpoints (`GET /api/firmware`, `POST /api/firmware/download`) tested live
against the connected reference watch before being wired into the UI - confirmed the same
2,161,424-byte file, saved to `~/SommetBackups/firmware/Emu-fw_2.4.17-70.2.17414.bin`.
`selftest.py` still 25/25. Not compiled (same standing caveat as all of Sommet (desktop) - no Qt6
dev headers in this sandbox), but every backend call behind it is real and verified.

## 2026-08-07: real firmware-update check + download link, verified live

**New**: `tools/firmware_check.py` - given a watch's model codename and hardware version
(read live via `device_info.py`, or passed explicitly), asks Suunto's own real device-info
service what the latest firmware is and gets back a real, working download URL. Not
this project's own discovery - the exact recipe is a public gist by marguslt
(`gist.github.com/marguslt/8cffaa78152503b29b91920de845e536`,
"suuntolink-firmware-download-links.ipynb"), the same contributor already cited elsewhere in
this project (`HANDOFF.md` Finding 11, `training_program_andre.md`).

**Confirmed live, both the gist's own example and this project's actual watch** (same host
as the already-confirmed-unauthenticated AGPS endpoint, `devices.suunto-operations.com`,
but this one does need the app key the gist itself embeds):

```
GET https://devices.suunto-operations.com/devices/Emu/70.2.17414?appkey=<gist's key>
-> {"DeviceName":"emu","Version":"70.2.17414","LatestFirmwareVersion":"2.4.17",
    "LatestFirmwareURI":"https://devices.suunto-operations.com/firmwares/Emu-fw_2.4.17-70.2.17414.zip",
    "FirmwareUploadDate":"2022-03-09T20:32:42ZZZ","ReleaseType":"production", ...}
```

That URL is real and downloads a genuine 2,161,424-byte file - matches the connected
reference watch's own currently-installed firmware version (2.4.17) exactly.

**Real, worth recording precisely: despite the `.zip` name, it is not a standard zip
archive.** Downloaded and checked directly - starts with an `"SFI2STmp"` magic (not `PK\x03\x04`),
and `unzip -l` fails outright ("End-of-central-directory signature not found"). Looks like a
proprietary, likely encrypted Suunto firmware container - genuinely unopened, not decoded by
this tool or anywhere else in this project yet. Real next step if this gets picked up again:
figure out the `SFI2` container format before assuming anything about what's inside it.

## 2026-08-07: real device identity + live battery, verified on real hardware

**New**: `tools/device_info.py` - model, serial, firmware/hardware version, and live battery
charge percentage, read straight off the watch. Wired into `desktop/backend/server.py`
(`GET /api/device`), `DeviceService` (C++), and Home's device-hero card - battery and
firmware no longer say "Not available yet."

**Not new reverse-engineering - both underlying commands were already known to this
project, just never used this way:**

- `write_nav.py` already sends `CMD_DEVICE_INFO` (`0x0000`) on every reset/route run, but
  discarded the reply completely. It's just being parsed now, nothing new sent to the watch.
- `ambit_pcap.py`'s own `CMD_NAMES` table already named `0x0306` as `"status"` from real
  captures - confirming it's a real command this project had already seen - but nothing had
  ever sent it before `device_info.py`.

**Where the actual reply layout came from**: openambit's own real, working implementation
(`assets/openambit-master.zip`) - `libambit.c`'s `device_info_get()` for the `0x0000` reply
(16 bytes model + 16 bytes serial + 4 bytes fw_version + 4 bytes hw_version) and
`device_driver_common.c`'s `libambit_device_driver_status_get()` for `0x0306` (charge
percentage at reply byte offset 1). Confirmed Ambit3's own driver
(`device_driver_ambit3.c`) wires `status_get` to that exact shared implementation, not a
different one - so this isn't an Ambit1/2-only path.

**Verified against real hardware in this same session** (a real Ambit3 Peak was connected
throughout):

```
model     Emu
serial    8A153C5111000900
firmware  2.4.17
hardware  70.2.17414
battery   99%
```

Caught and fixed a real bug along the way: the first version parsed `hw_version` as
`70.2.6`, not matching `HANDOFF.md`'s already-documented `70.2.17414`. openambit's own
`version_string()` helper showed why - the third version component is 16-bit little-endian
(`version[2] | (version[3] << 8)`), not a single byte. Fixed, re-verified, now matches
`HANDOFF.md` exactly - a real independent cross-check, not just "it ran without crashing."

`python3 tools/selftest.py` still 25/25 after this - `device_info.py` is additive, nothing
existing was touched.

**What this does *not* cover yet**: GPS orbit validity (Home's third stat, still "Not
available yet" - a separate query, `0x0b15`, documented in `sgee_andre.md`, not part of this
change) and the Ambit3-specific "compact serial" (`0x0b1e`,
`ambit_command_ambit3_get_compact_serial`) - openambit's own request payload for that one
has an uninitialized-looking stack buffer in its real C source, so it wasn't reused without
a cleaner reference; the primary `serial` field above already comes from a real, working
command instead.

---

## 2026-08-06/07: Sommet (desktop) - all 11 spec steps built

Full Qt 6 / QML desktop app per `docs/reference/sommet-spec.md` - a second real app alongside
`opensportsync`/React Native (`oss/opensportsync-main`), not a replacement of it; see
`HANDOFF.md`'s "Two real apps" note, corrected 2026-08-07 after finding that fork is real and
actively developed on this machine. Real, hardware-tested Python tooling (`tools/*.py`) stays
the actual backend for the desktop app,
reached through a local HTTP bridge (`desktop/backend/server.py`) rather than ported to
C++ - see `desktop/README.md`'s "Architecture decision" section for why.

All 11 steps built: Theme, Card, navigation shell, Home (device hero + Connections),
Weather (Open-Meteo), Maps (real MapLibre Qt bindings over OpenStreetMap), Activities (real
GPX parsing into map + stats + detail view), Routes (on-watch summary + Import/Upload),
POIs (raw dump + live coordinate-preview Add form), Backup (create/list/rehearse/restore,
built on `write_nav.py`'s own already-proven `nav --save`/`restore`), and Settings.

Full detail, including every honestly-stated gap (battery/firmware were still "Not
available yet" at this point - closed by the entry above), lives in
`desktop/README.md` - not duplicated here. Written but never compiled in this
environment (no Qt6 dev headers in this sandbox) - real build/test still needed on a
machine with a proper Qt 6.5+ dev setup, except where individual pieces (like the entry
above) were separately verified against real hardware.

---

## 2026-08-07: v6 screenshot round - white screens, Activities speed, Weather requests

Three real bugs found from the v6 screenshot round (Activities/Routes/POIs all rendering as
blank white pages) plus two explicit feature requests, all fixed and verified against real
hardware/real build:

**`MapView.qml`'s `z` property collision (the actual cause of all three white screens).**
The rewritten plain-tile-renderer `MapView.qml` (see the Maps entry above) declared its
zoom-level property as `property int z`. `z` is `Item`'s own built-in FINAL stacking-order
property, so this is not a shadowing/scoping issue but an outright QML compile error -
`Cannot override FINAL property`. Every page that embeds `MapView` (Activities, Routes,
POIs) failed to load *that whole component* as a result, and QML's own error cascades one
failure into "Type MapView unavailable" for every consumer - exactly matching the v6
screenshots (three unrelated-looking pages, one shared root cause). Found by reading the
real running app's own stdout log, not guessed. Fixed by renaming `z` to `tileZ` everywhere
it's used inside the file.

**`SettingsPage.qml`'s `oauthDialogService` scope bug.** A property meant to drive the
Strava/Runalyze "not connected" dialog was declared inside the nested `Column { id: column
... }`, not on the `Flickable`'s own `id: root`. QML property scope isn't lexical the way a
variable would be - `root.oauthDialogService` genuinely did not exist from outside that
Column, producing `Cannot assign to non-existent property`. This silently broke the
dialog and was the likely reason CycloSM's radio button appeared to do nothing too (both
symptoms traced to the same file). Fixed by moving the declaration to directly under
`id: root`.

**Activities' real slowness vs. the Android app ("blazing fast" there, minutes here).**
`tools/exercise_log.py` was unconditionally reading the full preallocated `ExerciseLog`
flash region (5,526,464 bytes) on every call, regardless of how much of it is actually real
data. The region's own master header (offset 0, `<IIII` LE: `last_entry, first_entry,
entries, next_free_address`) already tells you exactly how much is real - reading it first
(1024-byte probe) showed only 46,364 bytes were actually used on this watch, a **119x**
unnecessary read. Fixed with a probe-then-sized-read: read the header, compute `needed =
next_free_address - EXERCISE_LOG_BASE + 8192` (safety margin), clamp to
`[1024, EXERCISE_LOG_SIZE]`, and read only that. Added a `try/except (IndexError,
struct.error)` fallback to a full-region re-read, since `logical_read()`'s wraparound
handling (for when the circular log has filled and wrapped once) assumes the buffer it's
given spans the full declared region - a real correctness risk for watches with much more
history than this one, worth keeping even though it doesn't trigger here.
Verified against the real connected watch: `time python3 exercise_log.py --gpx-out ...
--fit-out ...` went from 2-3 minutes to **1.77 seconds**, all 7 entries (including a new 7th
"Trekking" entry dated 2026-08-07, i.e. genuinely live watch state) decoding identically to
the prior slow-path output. `tools/selftest.py` still 26/26 after this change.

**Weather: 10-minute background auto-refresh + offline message, both explicitly requested.**
`WeatherService` now owns a `QTimer` (10 min interval) started in its constructor that calls
`refresh()` on its own, independent of whichever page triggered the first load. The old
spec rule ("if weather retrieval fails: hide the card, no popup, no error") was explicitly
superseded by the real request - `WeatherCard.qml` now shows "You're offline, go outside to
check the weather!" in place of the weather content on failure, rather than collapsing to
nothing. New `hasFetchedOnce` property keeps the card hidden until the very first refresh()
attempt has actually completed (success or failure), so there's no flash of the offline
message on a cold launch before any request has even gone out. Implementation note: `Card`
sizes itself off `contentItem.childrenRect`, which includes invisible children - so the
offline/weather-content swap uses a `Loader` (only one Component ever instantiated) rather
than two children with one `visible: false`, to avoid silently reserving the full weather
layout's height behind a one-line message.

All three page-breaking bugs (MapView, SettingsPage) and the exercise_log.py change went
through a real incremental rebuild (`cmake --build .`) after this round of fixes to confirm
they actually compile - not just edited and assumed correct.

---

## 2026-08-07/08: real OAuth2, real GPS orbit update, real GPX export, offline cache, map polish

A long round of rapid-fire real feature requests and bug reports, all landed the same
session, verified against real hardware and a real (later rebuilt) build throughout.

**OpenStreetMap standard tiles: root-caused, not just reported.** A fresh app launch
defaulted correctly to `"osm"`, but `tile.openstreetmap.org` was returning its own "Access
blocked" HTTP 418 image instead of tiles - confirmed by reading the actual pixels off a real
screenshot (a "volunteer-run servers... osm.wiki/Blocked" tile), not guessed. Root cause:
`MapView.qml`'s plain `Image` requests went through Qt's default `QNetworkAccessManager`,
which sends no `User-Agent` at all - a real violation of OSMF's tile usage policy
(operations.osmfoundation.org/policies/tiles/), which explicitly requires one. Fixed with a
`TileNetworkAccessManagerFactory` in `main.cpp` (a `QQmlNetworkAccessManagerFactory`
subclass) that stamps `Sommet/2.0` on every QML network request. Since OSMF's block is
typically IP-based and time-limited (may not clear immediately even with the fix),
`MapService.qml`'s default provider was switched to `"cyclosm"` (confirmed working
throughout this same session) until it lapses - `"osm"` is still one click away in Settings.
Separately found and fixed the real cause of "clicks for CyclOSM don't do anything" from
earlier in this session: the two provider `RadioButton`s' declarative `checked` bindings
were fighting with QQC2's `autoExclusive` default, which explicitly overwrites `checked` on
the losing button and silently destroys its binding - fixed with `autoExclusive: false`
(exclusivity is already fully guaranteed by the shared `MapService.provider` string) and
`onClicked` instead of `onCheckedChanged` (which also fires from binding evaluation, not
just real clicks).

**GPS orbit: real update, not a placeholder.** Home's "GPS orbit" stat was hardcoded "Not
available yet." The real mechanism (0x0b15 `gps_orbit_head`, a live unauthenticated data
source, byte-exact write verification) was already fully built and hardware-tested back in
`sgee_andre.md` - only the UI and a `--status` mode were missing. Added `sgee.py --status
--json` (reads 0x0b15 read-only, decodes `[valid][year][month][day][seconds]`, no file
argument needed). Rewrote `backend/server.py`'s `/api/agps/update` to the real requested
flow: check the watch's own current orbit date first (no network needed for this part); if
under a day old, report "No update needed" and stop; otherwise try the live download - if
that fails (no internet), fall back to honestly reporting the watch's already-known date
instead of erroring; only then run `sgee.py --write`. New `/api/agps/status` GET mirrors the
read-only half for passive display. `DeviceService` gained `checkGpsOrbitStatus()` (called
on every Home load, like the other stats) and `updateGpsOrbit()` (explicit tap only - this
app's established rule that only a real user action writes to the watch, matching Routes/
Backup, not auto-fired from a page load). Verified live against the real watch: correctly
reported "2026-08-07 - tap to update" from a genuine 0x0b15 read.

**Real bug during this: the backend server process was stale.** `backend/server.py` had
been edited extensively this session, but the running `python3 server.py` process (started
hours earlier) never reloaded it - Python doesn't hot-reload source files. Every new
endpoint (`/api/agps/status`, the rewritten `/api/agps/update`, `/api/routes/export`) was
silently unavailable until the process was restarted. Found by a real symptom that didn't
add up: the GPS orbit UI showed "Updated" (a string only the write-success path produces) on
what should have been a read-only passive check - impossible unless a stale process was
serving old routing. Restarted the backend; re-verified correct behavior immediately after.

**Route export: real GPX, not a placeholder.** `RouteService.downloadAvailable` was
hardcoded `false` with a comment explaining the watch's on-watch route points couldn't be
reconstructed from `nav`'s text summary alone. Added `write_nav.py`'s `route_to_gpx()`:
decodes one route's full point list and turns each point's watch-relative `(x, y)` back into
absolute lat/lon via `ambit_format.inverse_xy()` - already-existing, already-tested code,
the exact inverse of what `build_routes()`/`serialize()` do when writing a route, not new
math. New `nav --route-gpx INDEX --route-gpx-out PATH` CLI flags and a
`/api/routes/export` backend endpoint. **Verified directly against a real capture**
(`assets/ambit3 pcap/route12km`) before ever touching the UI: 336/336 points decoded, first
point matched the known-correct reference GPX (`Gare-du-Nord-to-...gpx`) to within about a
metre - real, independent validation, not just "it ran." `RoutesPage.qml` gained a real
per-route "Export" button opening a real save dialog (`FileDialog`, `SaveFile` mode)
defaulting to the Downloads folder, matching the real Android app's own save-to-Downloads
behavior as closely as a desktop file picker can.

**Activities: real GPX/FIT export, plus a local offline cache.** `ActivityService` already
received full `gpx`/`fit_base64` per activity from the backend but discarded the raw GPX
text after parsing it into fields - kept now (`gpxText`) alongside the base64 FIT. Added a
real Export tab to `ActivityDetail.qml` ("Export as GPX"/"Export as FIT", same save-dialog
pattern as Routes). Separately, real request: "activities... saved in the computer... loads
when the watch isn't plugged in." Every successful live `refresh()` now also writes each
activity's GPX/FIT to `QStandardPaths::AppDataLocation + "/activities_cache/"`
(`moveN.gpx`/`.fit`); a failed live read falls back to loading from that cache instead of
just showing an error, with a `showingCachedData` flag surfaced honestly in both
`ActivitiesPage.qml` (a banner) and Home's Last Activity card ("(cached)"). A plain per-file
cache, not a database - this app has no database anywhere else either (`QSettings` for
Connections), and activities are already real, self-contained files once read; a SQL layer
would solve a problem that doesn't exist here.

**Strava: real OAuth2, not a placeholder dialog.** Checked the real Android app's
implementation first (`ApiStrava.ts`): real client ID/secret from a self-registered app,
authorize/token/refresh against Strava's own endpoints, `opensportsync://oauth/strava` as
the redirect via a custom URL scheme. The desktop equivalent doesn't need OS-level URL
scheme registration: `ConnectionsService::connectStrava()` opens a local loopback
`QTcpServer` on an ephemeral port, points the system browser (`QDesktopServices::openUrl`)
at Strava's authorize page with `redirect_uri=http://127.0.0.1:<port>/callback` (Strava's own
docs list `localhost` as a valid Authorization Callback Domain), and completes the token
exchange once the one-shot local server catches the callback. Same credential-storage
pattern as Intervals.icu/Runalyze (`QSettings`, entered directly in a real Settings dialog,
not compiled into the binary the way the Android app's gitignored `secrets.ts` does - this
is actually a small improvement on that pattern, not a lesser version of it: credentials can
change without a rebuild). Scope matches the other two connections exactly (Connect + status
only, no sync/upload feature exists for any of the three yet).

**MapView: track visibility, POI marker visibility, real fit-to-bounds zoom.** Three related
real requests. The track polyline was `Theme.primary` (a teal) with no contrast handling -
found to visually blend into OSM/CyclOSM's own parks-and-water palette. Fixed with a real
cartography technique: the same path is stroked twice (a wide white halo, then a narrower
vivid magenta `#E6007A` on top), staying visible over roads, parks and water alike. The POI
marker got the same halo treatment (a white circle behind the pin) since a plain red glyph
had the identical problem sitting on OSM's own red/orange road cartography. Zoom: every
`MapView` now computes a real fit-to-bounds zoom from the track's actual bounding box
(`_trackBounds`/`_refitZoom()`, a standard slippy-map "highest zoom where the box still fits
with ~20% padding" search) whenever real track points exist, instead of relying on each
caller's own averaged center + a fixed guessed `zoomLevel` - every activity/route thumbnail
and the detail view all get a real, correctly-tight view automatically, not just Home.
Optional `showZoomControls` (a real +/- overlay, opt-in since a small card thumbnail
shouldn't get two more tap targets) was turned on for Activities' large detail map. Routes'
own import-preview map, previously hidden entirely (or centered on `(0, 0)`, the Gulf of
Guinea) until a GPX was loaded, now always shows a real map centered on
`WeatherService`'s own IP-detected location - matching what POIs' "Add" form map already
did, and fixing a real "no map while nothing's imported" report. POIs' own preview map
default zoom went from 10 (city level) to 15 (street level) for the same "make it usable to
actually place a point" reason.

**Backup: "Open backup folder" replacing "Rehearse restore".** Real request - the per-backup
"Rehearse restore" button was replaced with "Open backup folder"
(`LocalFileService::openFolder()`, `QDesktopServices::openUrl` on `~/SommetBackups`,
mirroring `backend/server.py`'s own `BACKUP_DIR` constant client-side rather than adding a
network round trip just to ask for a fixed, already-known path). "Restore" itself already
reports its own result text, which was Rehearse's whole purpose here.

**New shared service: `LocalFileService`.** Every "export a real file, let the user pick
where" feature above (Routes' export, Activities' GPX/FIT export, Backup's folder button)
goes through one small QML singleton (`saveText()`/`saveBase64()`/`openFolder()`/
`downloadsLocation`/`backupsLocation`) instead of duplicating `QFile` I/O per Service - the
same reasoning `Card.qml`/`Theme.qml` already established for UI.

**Smaller real fixes and cleanups the same round:** Home's placeholder "Last Activity" card
made real (wired to `ActivityViewModel.mostRecent()`); the redundant "New Activities" card
and Home's own "Connections" card removed (Settings already owns Connections for real);
Weather now defaults to IP-based location automatically on startup instead of a hardcoded
central-Europe coordinate, with a 10-minute background auto-refresh `QTimer` and a friendly
"You're offline, go outside to check the weather!" message replacing the old "hide the card
on any failure" rule; several now-stale UI strings removed (Settings' "Qt OSM plugin"/"Maps:
Qt Location's own osm plugin" credits, "no background timer built yet" - contradicted by the
timer just added -, the disabled "Automatic (watch GPS) - future" radio the user confirmed
"will never be possible," the "Esri/IGN were considered" dev-log-style paragraph, "(no API
key)" from the Weather provider line).

Every change in this entry went through a real incremental rebuild and a real relaunch
against the actual connected watch before being reported done - several (the stale-backend
bug, the RadioButton `autoExclusive` bug, the 418-blocked-tiles root cause) were only found
because of that, not from reading the code alone.

**Follow-up, same session: track/marker color changed to `Theme.primary`.** The vivid
magenta chosen above for contrast was a real, reasoned choice, but the real request that
followed it was more specific: match the nav rail's own selected-item green
(`NavItem.qml`'s `color: selected ? Theme.primary : ...`) for brand consistency, not an
unrelated accent color. Both the track polyline and the POI marker's border/icon were
switched from the hardcoded `#E6007A` to `Theme.primary` - the white halo underneath both
(the actual contrast mechanism) is unchanged, so visibility against the map tiles is still
real, just recolored. Verified live: both render in the app's own green, confirmed against
a real screenshot after rebuild. Also incidentally confirmed the offline activities cache
end to end during this check - the watch was unplugged between builds, and Home's Last
Activity card correctly showed "(cached)" instead of erroring.

**Follow-up, same session: Home auto-refresh, and real thumbnails for Routes/POIs.**

*Device connection auto-refresh - 5s, not the requested 2s.* Real request: "refresh is not
automatic to the watch." Explicitly flagged back before implementing literally:
`DeviceService.refresh()` isn't a cheap poll - every call is a real Python subprocess spawn
plus a real USB open/command/close round trip against physical hardware, serialized behind
`WATCH_LOCK` with every other watch action (Activities, Routes, POIs, GPS orbit). Polling
that every 2s indefinitely would mean continuous, real CPU/process churn and could make an
unrelated tap feel stalled if it landed mid-poll - the opposite of what auto-retry's own
existing back-off logic (3s between attempts, capped at 6 tries) was written to avoid.
Implemented at 5s instead (`DeviceService::m_autoRefreshTimer`, same pattern as
WeatherService's own background timer), explained to the user, verified live (the Refresh
button visibly flips to "Checking..." on its own every ~5s).

*Routes/POIs "On the watch": real loading text, real thumbnail maps, no extra USB reads.*
Both sections used to just sit blank while `refresh()` was in flight - "add a loading text
... instead of white" fixed with a plain `Text { visible: ...loading }`, matching
Activities' own existing pattern. The bigger piece: "add a map for each gpx" /
"thumbnail on map for each poi". For Routes, this needed real per-route point data the
summary view never had - rather than adding N extra USB round trips (one per route,
reusing the `/api/routes/export` endpoint built earlier), `write_nav.py`'s `nav` command
gained a `--json` flag (`nav_summary_json()`) that decodes every route's full track from
the *same* flash data `show_navigation()`'s text summary already reads - one JSON line
appended after the existing human-readable output, the same "find the last JSON line"
convention `sgee.py --status --json` already established (backend's `_parse_sgee_status_
output` renamed to `_parse_last_json_line`, now shared by both). `/api/nav` was updated to
request `--json` and return the parsed `routes` array (with `track`) alongside the
unchanged `raw_output`; `RouteService::parseOnWatchRoutesJson()` consumes it directly,
falling back to the old regex parser only if the JSON array comes back empty (an older
backend, or a genuinely empty watch - the regex fallback correctly finds nothing there
too). Verified against the real capture used earlier (`route12km`): `nav_summary_json()`
decoded the same 336/336 points as `route_to_gpx()` did. For POIs, no backend change was
needed at all - `/api/pois`' existing raw text output already carries real
`Location.Latitude=`/`Location.Longitude=` fields per record (confirmed directly against
live hardware output this session, superseding the schema-uncertainty caveat this section's
own header comment used to carry); `PoiService::parseOnWatchPois()` just needed a real
regex over data that was already being fetched. Both pages now show a real, small `MapView`
per route/POI at zero extra USB cost - the coordinates were already in the same response
either way.

*POI export, matching Routes.* "1 POI => name => export (choose location, default downloads
folder)" - `PoiService::buildWaypointGpx()` builds a single-`<wpt>` GPX locally (no backend
round trip needed for one point that's already fully known client-side), fed into the same
`LocalFileService`/`FileDialog` save pattern Routes and Activities already use.

Backend server restarted again after these changes (see the earlier stale-process lesson in
this same entry) before any of the above was verified live.

---

## 2026-08-08: v2.3.0 tagged, connection auto-refresh redesigned, Garmin eTrex support built

**v2.3.0, tagged and committed for the first time.** This whole `desktop/` tree (and the
supporting `tools/*.py` changes underneath it) had never actually been committed to this
repo before - a huge amount of real, hardware-verified work sitting only in the working
tree. Committed the real source (Qt app, backend, the `tools/*.py` files it depends on,
`docs/reference/sommet-spec.md`/`CREDITS.md`/`LICENSE`) - deliberately not the many scratch/binary
artifacts sitting alongside it in this same working tree (test flash-region dumps, `dist/`,
`obsolete/`, build logs, a couple of personal-route GPX files left out on privacy grounds
given the remote is a real public GitHub repo) - and tagged `v2.3.0` as stable. `CMakeLists.
txt`'s own `project(... VERSION ...)` and Settings' About text both bumped to match.

**Connection auto-refresh, redesigned again.** The 5s-always-polling design from earlier
this session is gone - real request: "if watch is connected don't refresh, if not connected
refresh with a 1 second interval... remove the refresh button." This is a genuine
improvement on the earlier design, not a reversion to the 2s ask that was flagged as too
heavy: `DeviceService` now polls at 1s *only* while genuinely searching for the watch
(uncapped, unlike the old 6-try retry logic it replaces) and stops entirely, at zero
ongoing cost, the instant `deviceInfoOk` is true. The manual "Refresh" button was removed
from Home - nothing left for it to do that isn't already happening automatically.

**Garmin eTrex support, built from a real spec.** Checked the real Android app
(opensportsync-main) first, as asked, before writing anything: a fully-built feature set
(`GarminModule.kt/.ts`, `GarminActivityService.ts`, `GarminGpxExportService.ts`, two
screens) backed by `GARMIN_USB_IMPORT_SPEC.md`, confirmed against real hardware (the
author's own eTrex 30). Garmin devices are nothing like the Ambit3 - plain USB Mass Storage
(FAT filesystem), not the NSP flash protocol - so this is a genuinely separate feature set,
not an extension of the existing Services, matching that spec's own explicit stance.

The one real architectural win over the Android implementation: Android needed `libaums` (a
userspace USB/SCSI/FAT driver) because BlissOS didn't reliably auto-mount MSC devices. The
same spec doc already confirmed a real eTrex 30 auto-mounts cleanly on desktop Linux via
udisks2, zero special handling - so the new `GarminService` needs no native USB code at
all: `QStorageInfo` finds the already-mounted volume, `QDir`/`QFile`/`QXmlStreamReader` do
everything else.

- **Discovery**: scans every mounted volume for `Garmin/GarminDevice.xml` (real, confirmed
  file) and parses `<Model>` (Description/SoftwareVersion/PartNumber - firmware formatted
  with Garmin's own "implied decimal point two digits from the right" convention, 501 ->
  5.01) plus the `GPSData` `DataType`'s two `<File>` entries, told apart by
  `TransferDirection` (`OutputFromUnit` = real activities live here; `InputToUnit` = where
  to write, always `Garmin/GPX`) - no hardcoded paths.
- **SD card detection**: real-hardware-unverified (this session had no SD card to test
  against) - Android identifies it via real USB topology (`libaums` sees both volumes are
  the same physical device); a desktop mounted filesystem doesn't expose that through
  `QStorageInfo` directly, so this instead treats another volume under the same parent
  removable-media directory without its own `GarminDevice.xml` as the SD card. Flagged
  honestly in the code as a heuristic, not claimed as confirmed the way the rest of this
  class's discovery logic is.
- **Activities, Routes, POI - real GPX parsing, real derived stats.** Real eTrex GPX carries
  none of `exercise_log.py`'s own `<extensions>` block (that's this project's own
  Ambit3-specific convention) - so distance/duration/ascent for a Garmin activity or route
  are computed from the track's own points: a real haversine great-circle formula for
  distance (a known formula, not derived custom math, matching this project's own stated
  preference), elevation-gain summation for ascent, first-to-last `<time>` for duration.
  POI files are recognized by BaseCamp's own real "Waypoints*.gpx" naming convention
  (confirmed against real files already on the reference eTrex).
- **SAFETY RULE, enforced in code, not just the UI**: `writeGpxToDevice()` refuses outright
  if no SD card volume is present - internal memory is never written to, no exceptions,
  matching the real Android app's own non-negotiable rule (confirmed with that app's
  author). Every "send to device" button in the UI (Routes, POI - both add-form and
  imported-list rows) is also disabled and shows an explicit warning box when this applies,
  per that same spec's own instruction that this has to be visible to the user, not just
  silently enforced.
- **UI, device-aware rather than duplicated**: Home's hero card shows either the Ambit3 or
  the new `EtrexIcon.qml` (a plain-shapes silhouette - a body, the eTrex's own distinctive
  antenna bump, a screen, two buttons - drawn rather than added as a font glyph, since no
  icon in this app's Material Symbols subset represents a handheld GPS unit) plus real
  firmware/part-number/SD-card fields, matching `GARMIN_USB_IMPORT_SPEC.md`'s own
  "Implementation-ready: device identification" section layout exactly. Activities/Routes/
  POIs are the *same* pages/UI as the Ambit3 versions, sourced from `GarminService` instead
  of `ActivityService`/`RouteService`/`PoiService` when a Garmin is the connected device
  (`HomeViewModel.isGarmin`) - matching the real request to reuse the existing feature
  rather than duplicate it. New Garmin backup Card (Backup page, Garmin-only, real file
  copy - not a database export or a parsed re-serialization) copies every real file from
  `Garmin/GPX` on every mounted volume into a user-chosen folder (default Downloads) - no
  separate `Garmin\POI` folder exists on real hardware per the same spec, POI files already
  live inside that same `Garmin/GPX` folder, so backing that one up covers both.

**Real bug caught and fixed during this same pass**: two spots (`RoutesPage.qml`'s new
device-aware Card) initially used `parent.parent.<property>` to reach a `Card`'s own custom
properties from a descendant - broken, because `Card.qml`'s `default property alias
content: contentItem.data` reparents a `Card`'s children into an internal `contentItem`,
not the `Card` itself, so `parent.parent` actually resolved to `contentItem`, not the
`Card`. The exact same class of bug as the earlier `SettingsPage.qml` `oauthDialogService`
scope issue this session, caught this time before ever compiling rather than after - fixed
by giving the `Card` an explicit `id` and referencing it directly (ids resolve by name
across the whole file regardless of the visual parent-child tree, unlike `parent`).

**Honesty note on verification**: everything above compiled cleanly and was verified live
against the real, connected Ambit3 to confirm zero regression to the existing path (device
hero, GPS orbit, cached Last Activity, Routes/POIs/Backup/Settings all navigated with no
QML errors in the app's own log). **No real Garmin/eTrex hardware was available this
session to verify the Garmin-specific code paths against** - the discovery/parsing/write
logic is built directly from `GARMIN_USB_IMPORT_SPEC.md`'s own real-hardware findings, not
guessed, but "matches a real spec" and "verified against real hardware" are different
claims, and only the former is true for this entry. A real eTrex test is still owed before
trusting this with an actual SD-card write.

**Follow-up, same day: Backup/Settings polish, v2.5.0 tagged.** Three small real requests
after reviewing the Garmin work above:
- Backup's "Backup & Restore," "Existing backups," and "Firmware" Cards are all Suunto-
  specific (the last one's own text even says "Suunto's own official app") - all three now
  hidden (`visible: !HomeViewModel.isGarmin`) while a Garmin is connected, since none of
  them have anything to do while one is.
- The Garmin backup button was "Choose folder and back up"; renamed to "Create backup now"
  to match Suunto's own wording exactly - still opens the folder-choose dialog first (a
  real difference from Suunto's fixed `~/SommetBackups`), just worded the same way.
- Settings' "General" Card reports the Python backend bridge's own status, which Garmin
  support has nothing to do with (`GarminService` talks directly to a mounted filesystem,
  no backend involved). Swapped for a "Supported devices" Card while a Garmin is connected,
  rather than just hidden outright.

Version bumped to **v2.5.0** (`CMakeLists.txt`, Settings' About text) and tagged as stable,
superseding v2.3.0 as the current baseline (that tag is left in place, not deleted - a real
earlier milestone, not a mistake). Committed with the same scoping discipline as the
v2.3.0 commit (real source only, no build artifacts/logs). Neither tag has been pushed to
origin - that needs separate, explicit confirmation.

---

## 2026-08-08: Garmin support confirmed on real eTrex 30 hardware - v2.5.9, then a real bug fix

**Real hardware test, first one for the Garmin side of this app**: André's own eTrex 30,
the exact reference unit `GARMIN_USB_IMPORT_SPEC.md` was written against - confirmed via
Home showing the real firmware (5.01) and part number (006-B1305-00), matching that spec's
own worked example exactly. `screenshots/v8/` and `v9_home_real.png` are real captures from
this session, not staged.

**v2.5.9**: real feedback from that first test - the SD-card-only warning box on Routes/POI
had a loud tinted-orange background; restyled to a plain white (`Theme.card`) background
with grey (`Theme.mutedText`) text. Wording changed: "Garmin devices never accept writes to
internal memory" -> "writing to internal memory can break your device." Version bumped to
v2.5.9 and tagged stable (v2.3.0/v2.5.0 left in place, not moved).

**Follow-up, same session - two more real requests, then a real bug found from the live
data itself:**
- The warning box lost its frame entirely per a second round of feedback - now plain text
  matching each page's own muted description text one level down, no `Rectangle` wrapper at
  all.
- `MapView`'s auto-fit zoom margin loosened from 0.8 to 0.65 (35% padding instead of 20%)
  after a real track still looked slightly cropped by default.
- **Real bug, found directly from the live eTrex still connected to this session**: opening
  the real device's own "Current Track" activity showed **"Duration: 997h 21m"** for a
  35 km move - obviously wrong, caught by inspection, not a test failure. Root cause: a
  Garmin `Current.gpx` file can hold multiple disjoint `<trkseg>` recording sessions (real
  device behavior - nothing guarantees the file gets cleared between separate recordings),
  and `GarminService::parseActivityGpx()` was summing distance/duration across the *whole*
  file as if it were one continuous move - bridging a real multi-day gap between two
  sessions into one bogus number. Fixed: track points and timestamps are now grouped by
  segment (indexed by segment number, not a raw pointer into the growing `QList` - `QList::
  append()` can reallocate and invalidate that), and both distance and duration are summed
  *within* each segment only, never across a segment boundary. **Verified live against the
  same real file, same real session**: 997h 21m -> a correct **3h 38m**; 35.0 km -> **33.2
  km** (the bogus cross-segment "teleport" distance excluded). This is the first Garmin-side
  bug this project found from real data rather than from reading the spec - a genuine
  confirmation the earlier "not yet verified on real hardware" caveat was honest, not just
  cautious phrasing.

All four changes committed together (not yet re-tagged - a bugfix follow-up on v2.5.9, not
a new version number on its own).

## 2026-08-08: the "opensportsync-main has no git repository at all" risk (flagged above,
## 2026-08-07 entry) is resolved

Real `git subtree` import (not squashed) of `guiguoz/opensportsync`'s own upstream history
(29 commits) at prefix `android/` (commit `bc35f15`), then the real diverged state (Garmin
support, BLE, everything built on top since) landed as a follow-up commit (`a4d2680`) - see
that commit's own message for the file-by-file summary. `oss/opensportsync-main` on the
external drive is now a stale, no-longer-updated snapshot (last real edit 2026-08-07,
`2.3.4-beta`); checked directly, every difference between it and this repo's `android/` is
`android/` being ahead - nothing unique was left behind on the external copy. `HANDOFF.md`'s
"Two real apps" note and `CREDITS.md` updated to stop pointing anyone at the external
folder. One real, still-open item from the import itself, not resolved by this entry:
`a4d2680`'s own message flags `src/services/UpdateService.ts` as present in the real
upstream project but not carried into this fork's checkout - unconfirmed whether that's
because it was added upstream after this fork's snapshot was taken, or dropped locally on
purpose. Flagged for André/Vincent to decide.

Separately, real Android feature work landed the same day on top of this import - Kailash
support (settings read/write, including a writable Home Location field found from real BLE
captures and confirmed against the watch's own schema descriptor) and Ambit3 CustomModes
sport-mode editing (rename, autolap, HR limits, sensor pods, per-display field type) - not
detailed here to avoid duplicating the full write-up; see `custom_modes_andre.md`'s own
dated entries for the technical derivation.
