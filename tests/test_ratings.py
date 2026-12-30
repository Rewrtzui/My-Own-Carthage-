import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from carthage.library import Game, GameModel, TrayModel
from carthage.ratings import RatingLog, normalize_rating


class RatingsAndActivityTests(unittest.TestCase):
    def test_normalize_rating_half_steps_and_zero(self):
        self.assertIsNone(normalize_rating(None))
        self.assertIsNone(normalize_rating(-1))
        self.assertIsNone(normalize_rating(-0.5))
        self.assertIsNone(normalize_rating(True))
        self.assertIsNone(normalize_rating("bad"))
        self.assertEqual(normalize_rating(0), 0.0)
        self.assertEqual(normalize_rating(0.0), 0.0)
        self.assertEqual(normalize_rating(0.4), 0.5)
        self.assertEqual(normalize_rating(3.5), 3.5)
        self.assertEqual(normalize_rating(4.74), 4.5)
        self.assertEqual(normalize_rating(4.76), 5.0)
        self.assertEqual(normalize_rating(9.0), 5.0)

    def test_persistence_zero_rating_replayability_and_append_only_activity(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)
            log = RatingLog(enabled=True, config_dir=cfg)
            self.assertIsNone(log.rating_of("steam_620"))
            self.assertEqual(log.replayability_of("steam_620"), "")

            # Rate 0.0 / 5 (distinct from unrated!)
            self.assertTrue(log.set_rating("steam_620", 0.0, title="Portal 2"))
            self.assertEqual(log.rating_of("steam_620"), 0.0)
            # Duplicate same rating is a no-op (no duplicate activity event, no clearing!)
            self.assertFalse(log.set_rating("steam_620", 0.0, title="Portal 2"))

            # Update rating 0.0 -> 4.5 and set replayability low -> high
            self.assertTrue(log.set_rating("steam_620", 4.5, title="Portal 2"))
            self.assertTrue(log.set_replayability("steam_620", "low", title="Portal 2"))
            self.assertFalse(log.set_replayability("steam_620", "low", title="Portal 2"))
            self.assertFalse(log.set_replayability("steam_620", "invalid", title="Portal 2"))
            self.assertTrue(log.set_replayability("steam_620", "high", title="Portal 2"))

            # Record play session (>= 30s logged, < 30s ignored)
            self.assertFalse(log.record_play("steam_620", 12, title="Portal 2"))
            self.assertTrue(log.record_play("steam_620", 1800, title="Portal 2"))

            # Reload from disk and confirm state + full immutable activity log survived
            reloaded = RatingLog(enabled=True, config_dir=cfg)
            self.assertEqual(reloaded.rating_of("steam_620"), 4.5)
            self.assertEqual(reloaded.replayability_of("steam_620"), "high")

            events = reloaded.recent_activity()
            # Most recent first: play, replayability(low->high), replayability(''->low),
            # rating(0.0->4.5), rating(None->0.0)
            self.assertEqual(len(events), 5)
            self.assertEqual(events[0]["type"], "play")
            self.assertEqual(events[0]["seconds"], 1800)
            self.assertEqual((events[1]["type"], events[1]["from"], events[1]["to"]), ("replayability", "low", "high"))
            self.assertEqual((events[2]["type"], events[2]["from"], events[2]["to"]), ("replayability", "", "low"))
            self.assertEqual((events[3]["type"], events[3]["from"], events[3]["to"]), ("rating", 0.0, 4.5))
            self.assertEqual((events[4]["type"], events[4]["from"], events[4]["to"]), ("rating", None, 0.0))

    def test_zero_rating_survives_disk_reload(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)
            log = RatingLog(enabled=True, config_dir=cfg)
            log.set_rating("g_zero", 0.0, title="Terrible Game")
            reloaded = RatingLog(enabled=True, config_dir=cfg)
            self.assertEqual(reloaded.rating_of("g_zero"), 0.0)
            self.assertIsNotNone(reloaded.rating_of("g_zero"))

    def test_gc_demo_does_not_read_or_write_disk(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)
            (cfg / "ratings.json").write_text(
                json.dumps({"g1": {"rating": 5.0, "replayability": "high", "updated_at": 1}}),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"GC_DEMO": "1"}, clear=False):
                log = RatingLog(enabled=True, config_dir=cfg)
                self.assertIsNone(log.rating_of("g1"))
                self.assertTrue(log.set_rating("g2", 3.5, title="Demo"))
            self.assertFalse((cfg / "activity.jsonl").exists())
            saved = json.loads((cfg / "ratings.json").read_text(encoding="utf-8"))
            self.assertNotIn("g2", saved)

    def test_tray_sorting_highest_and_lowest_keeps_unrated_last(self):
        QCoreApplication.instance() or QCoreApplication([])
        games = [
            Game("g_unrated_b", "Zeta Unrated", "steam", "1"),
            Game("g_zero", "Zero Star", "steam", "2"),
            Game("g_mid_b", "Bravo Mid", "steam", "3"),
            Game("g_top", "Top Game", "steam", "4"),
            Game("g_unrated_a", "Alpha Unrated", "steam", "5"),
            Game("g_mid_a", "Alpha Mid", "steam", "6"),
            Game("g_half", "Half Star", "steam", "7"),
        ]
        model = GameModel(games)
        with tempfile.TemporaryDirectory() as td:
            rlog = RatingLog(enabled=True, config_dir=Path(td))
            rlog.set_rating("g_zero", 0.0)
            rlog.set_rating("g_half", 0.5)
            rlog.set_rating("g_mid_b", 3.5)
            rlog.set_rating("g_mid_a", 3.5)
            rlog.set_rating("g_top", 5.0)
            model.rating_log = rlog

            tray = TrayModel(model)
            tray.sortMode = "rating_desc"
            desc_ids = [tray.idAt(i) for i in range(tray.rowCount())]
            self.assertEqual(
                desc_ids,
                ["g_top", "g_mid_a", "g_mid_b", "g_half", "g_zero", "g_unrated_a", "g_unrated_b"],
            )

            tray.sortMode = "rating_asc"
            asc_ids = [tray.idAt(i) for i in range(tray.rowCount())]
            self.assertEqual(
                asc_ids,
                ["g_zero", "g_half", "g_mid_a", "g_mid_b", "g_top", "g_unrated_a", "g_unrated_b"],
            )

            # Confirm role data exposes -1.0 for unrated and 0.0 for zero-rated
            role = GameModel.ROLE_IDS[b"rating"]
            self.assertEqual(model.data(model.index(model.row_of("g_unrated_a")), role), -1.0)
            self.assertEqual(model.data(model.index(model.row_of("g_zero")), role), 0.0)
            self.assertEqual(model.data(model.index(model.row_of("g_top")), role), 5.0)

    def test_redteam_non_finite_corruption_and_deferred_sort(self):
        # Task 3: NaN / ±Inf must return None, never 0.0 or 5.0.
        self.assertIsNone(normalize_rating(float("nan")))
        self.assertIsNone(normalize_rating(float("inf")))
        self.assertIsNone(normalize_rating(float("-inf")))

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)
            # Task 2: One corrupt updated_at must not wipe valid games.
            (cfg / "ratings.json").write_text(
                json.dumps({
                    "good": {"rating": 4.5, "replayability": "high", "updated_at": 123},
                    "bad_ts": {"rating": 2.0, "replayability": "low", "updated_at": "not-an-int"},
                }),
                encoding="utf-8",
            )
            rl = RatingLog(enabled=True, config_dir=cfg)
            self.assertEqual(rl.rating_of("good"), 4.5)
            self.assertEqual(rl.rating_of("bad_ts"), 2.0)

            # Task 4: Non-finite play seconds & corrupt UTF-8 / non-dict lines in activity.jsonl.
            self.assertFalse(rl.record_play("good", float("inf"), title="Good"))
            self.assertFalse(rl.record_play("good", float("nan"), title="Good"))
            self.assertFalse(rl.record_play("good", True, title="Good"))
            self.assertFalse(rl.record_play("good", "bad", title="Good"))
            (cfg / "activity.jsonl").write_bytes(
                b'{"t":1,"type":"rating","game_id":"good","to":4.5}\n[1,2,3]\n\xff\xfe\n'
            )
            ev = rl.recent_activity()
            self.assertEqual(len(ev), 1)
            self.assertEqual(ev[0]["game_id"], "good")

        # Task 6: Backend deferred rating sort holds tray order until commitRatingSort().
        from carthage.backend import Backend

        QCoreApplication.instance() or QCoreApplication([])
        games = [
            Game("g_a", "Alpha", "steam", "1"),
            Game("g_b", "Bravo", "steam", "2"),
            Game("g_c", "Charlie", "steam", "3"),
        ]
        backend = Backend(games=games)
        backend.games.sortMode = "rating_desc"
        self.assertEqual([backend.games.idAt(i) for i in range(3)], ["g_a", "g_b", "g_c"])

        backend.deferRatingSort = True
        backend.setRating("g_c", 5.0)
        # Order stays stable while Inspect is open
        self.assertEqual([backend.games.idAt(i) for i in range(3)], ["g_a", "g_b", "g_c"])
        backend.commitRatingSort()
        # Re-sorts cleanly once Inspect closes
        self.assertEqual([backend.games.idAt(i) for i in range(3)], ["g_c", "g_a", "g_b"])

    def test_reset_rating_and_replayability_preserves_activity_history(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)
            rl = RatingLog(enabled=True, config_dir=cfg)
            self.assertFalse(rl.clear_rating("g1", title="Game 1"))
            self.assertFalse(rl.clear_replayability("g1", title="Game 1"))

            rl.set_rating("g1", 0.0, title="Game 1")
            rl.set_replayability("g1", "high", title="Game 1")
            # Clear rating (0.0 -> None): replayability stays intact
            self.assertTrue(rl.clear_rating("g1", title="Game 1"))
            self.assertFalse(rl.clear_rating("g1", title="Game 1"))  # no-op once unrated
            self.assertIsNone(rl.rating_of("g1"))
            self.assertEqual(rl.replayability_of("g1"), "high")

            # Clear replayability (high -> ""): entry cleaned up from ratings.json
            self.assertTrue(rl.clear_replayability("g1", title="Game 1"))
            self.assertFalse(rl.clear_replayability("g1", title="Game 1"))
            self.assertEqual(rl.replayability_of("g1"), "")

            reloaded = RatingLog(enabled=True, config_dir=cfg)
            self.assertIsNone(reloaded.rating_of("g1"))
            self.assertEqual(reloaded.replayability_of("g1"), "")
            saved = json.loads((cfg / "ratings.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, {})

            # Activity log preserved all 4 transitions immutably
            ev = reloaded.recent_activity()
            self.assertEqual(len(ev), 4)
            self.assertEqual((ev[0]["type"], ev[0]["from"], ev[0]["to"]), ("replayability", "high", ""))
            self.assertEqual((ev[1]["type"], ev[1]["from"], ev[1]["to"]), ("rating", 0.0, None))
            self.assertEqual((ev[2]["type"], ev[2]["from"], ev[2]["to"]), ("replayability", "", "high"))
            self.assertEqual((ev[3]["type"], ev[3]["from"], ev[3]["to"]), ("rating", None, 0.0))

    def test_hidden_games_recovery_and_unhide_all(self):
        from carthage.backend import Backend

        QCoreApplication.instance() or QCoreApplication([])
        games = [
            Game("g_z", "Zelda", "steam", "1"),
            Game("g_a", "Asteroids", "lutris", "2"),
            Game("g_m", "Metroid", "heroic", "3"),
        ]
        backend = Backend(games=games)
        signals = []
        backend.hiddenGamesChanged.connect(lambda: signals.append(len(backend.hiddenGames)))

        self.assertEqual(backend.hiddenGames, [])
        backend.setHidden("g_z", True)
        backend.setHidden("g_a", True)
        self.assertEqual([g["id"] for g in backend.hiddenGames], ["g_a", "g_z"])
        self.assertEqual(backend.hiddenGames[0]["title"], "Asteroids")
        self.assertEqual(backend.hiddenGames[0]["source"], "LUTRIS")
        self.assertEqual(backend.games.count, 1)

        backend.setHidden("g_a", False)
        self.assertEqual([g["id"] for g in backend.hiddenGames], ["g_z"])
        self.assertEqual(backend.games.count, 2)

        backend.unhideAll()
        self.assertEqual(backend.hiddenGames, [])
        self.assertEqual(backend.games.count, 3)
        self.assertEqual(signals, [1, 2, 1, 0])

    def test_backend_recent_activity_filtering_and_signals(self):
        from carthage.backend import Backend

        QCoreApplication.instance() or QCoreApplication([])
        games = [
            Game("g_1", "Hollow Knight", "steam", "1"),
            Game("g_2", "Hades", "steam", "2"),
        ]
        backend = Backend(games=games)
        revs = []
        backend.activityChanged.connect(lambda: revs.append(backend.activityRev))

        self.assertEqual(backend.recentActivity("all", 50), [])
        backend.setRating("g_1", 4.5)
        backend.setReplayability("g_1", "high")
        backend.clearRating("g_1")
        backend._record_play_activity("g_2", 1800)
        # Sub-30s sessions are ignored and do not emit activityChanged
        before_short = backend.activityRev
        backend._record_play_activity("g_2", 10)
        self.assertEqual(backend.activityRev, before_short)

        all_ev = backend.recentActivity("all", 50)
        self.assertEqual([e["type"] for e in all_ev], ["play", "rating", "replayability", "rating"])
        self.assertEqual(all_ev[0]["title"], "Hades")
        self.assertTrue(all_ev[0]["inLibrary"])

        play_ev = backend.recentActivity("play", 50)
        self.assertEqual(len(play_ev), 1)
        self.assertEqual(play_ev[0]["seconds"], 1800)

        rating_ev = backend.recentActivity("rating", 50)
        self.assertEqual([e["type"] for e in rating_ev], ["rating", "replayability", "rating"])
        self.assertIsNone(rating_ev[0]["to"])

        # Hiding a game marks its activity rows as not inLibrary; removed games fall back to stored title
        backend.setHidden("g_2", True)
        self.assertFalse(backend.recentActivity("play", 50)[0]["inLibrary"])
        backend._rating_log.record_play("removed_99", 900, title="Old Game")
        newest = backend.recentActivity("play", 50)[0]
        self.assertEqual(newest["title"], "Old Game")
        self.assertFalse(newest["inLibrary"])
        self.assertGreaterEqual(len(revs), 5)

    def test_activity_type_filter_scans_past_1000_events(self):
        # Disk-backed RatingLog: 1 rating buried under 1,200 play sessions must still be found
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)
            lines = [json.dumps({"t": 100, "type": "rating", "game_id": "g_old", "title": "Old", "from": None, "to": 5.0})]
            for i in range(1200):
                lines.append(json.dumps({"t": 200 + i, "type": "play", "game_id": "g_play", "title": "Play", "seconds": 600}))
            (cfg / "activity.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

            rl = RatingLog(enabled=True, config_dir=cfg)
            ratings_only = rl.recent_activity(limit=200, types=("rating", "replayability"))
            self.assertEqual(len(ratings_only), 1)
            self.assertEqual(ratings_only[0]["game_id"], "g_old")
            self.assertEqual(ratings_only[0]["to"], 5.0)

        # In-memory Backend: 1 play session buried under 1,200 rating events must still be found
        from carthage.backend import Backend

        QCoreApplication.instance() or QCoreApplication([])
        backend = Backend(games=[Game("g_1", "Alpha", "steam", "1")])
        backend._record_play_activity("g_1", 900)
        for i in range(1200):
            backend._rating_log._append_activity({
                "t": 1000 + i, "type": "rating", "game_id": "g_1", "title": "Alpha", "from": None, "to": 4.0
            })
        plays = backend.recentActivity("play", 200)
        self.assertEqual(len(plays), 1)
        self.assertEqual(plays[0]["seconds"], 900)

    def test_activity_refreshes_on_rename_reset_and_removal(self):
        from carthage.backend import Backend

        QCoreApplication.instance() or QCoreApplication([])
        games = [
            Game("g_1", "Hollow Knight", "steam", "1"),
            Game("manual_1", "Custom Game", "custom", "1"),
        ]
        backend = Backend(games=games)
        backend.setRating("g_1", 5.0)
        backend._record_play_activity("manual_1", 1200)

        # 1. Rename updates activityRev and resolved title immediately
        rev_before = backend.activityRev
        backend.rename("g_1", "Hollow Knight: Voidheart")
        self.assertGreater(backend.activityRev, rev_before)
        rating_ev = backend.recentActivity("rating", 10)[0]
        self.assertEqual(rating_ev["title"], "Hollow Knight: Voidheart")

        # 2. resetSettings() unhides games and bumps activityRev so inLibrary returns to True
        backend.setHidden("manual_1", True)
        self.assertFalse(backend.recentActivity("play", 10)[0]["inLibrary"])
        rev_before = backend.activityRev
        backend.resetSettings()
        self.assertGreater(backend.activityRev, rev_before)
        self.assertTrue(backend.recentActivity("play", 10)[0]["inLibrary"])
        self.assertEqual(backend.recentActivity("rating", 10)[0]["title"], "Hollow Knight")

        # 3. Library reload removing a custom game bumps activityRev and sets inLibrary=False
        rev_before = backend.activityRev
        backend._library.reset([Game("g_1", "Hollow Knight", "steam", "1")])
        self.assertGreater(backend.activityRev, rev_before)
        self.assertFalse(backend.recentActivity("play", 10)[0]["inLibrary"])

    def test_wheel_accel_touchpad_and_star_rating_left_click(self):
        import os
        import subprocess
        import sys

        script = r"""
import time
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QHoverEvent, QMouseEvent, QPointingDevice, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtQuick import QQuickItem
from carthage.backend import Backend

app = QGuiApplication(["test"])
backend = Backend(games=[])
qmlRegisterSingletonInstance(Backend, "Carthage", 1, 0, "Backend", backend)

engine = QQmlApplicationEngine()
engine.addImportPath("carthage/qml")
qml = '''
import QtQuick
import Carthage
Window {
    width: 400; height: 400; visible: true
    Flickable {
        id: flick
        objectName: "flick"
        anchors.fill: parent
        contentWidth: 400; contentHeight: 2000
        boundsBehavior: Flickable.StopAtBounds
        WheelAccel { id: wa; objectName: "wa"; flickable: flick; step: 110 }
        Rectangle { width: 400; height: 2000; color: "navy" }
    }
    StarRating {
        id: sr
        objectName: "sr"
        x: 20; y: 20
        value: 2.0
        property var emitted: []
        onRated: (v) => { emitted = emitted.concat([v]); value = v }
    }
}
'''
engine.loadData(qml.encode(), QUrl.fromLocalFile("carthage/qml/test_input.qml"))
win = engine.rootObjects()[0]
flick = win.findChild(QQuickItem, "flick")
sr = win.findChild(QQuickItem, "sr")
stars = sr.findChild(QQuickItem, "starsTrack")
assert flick is not None and sr is not None and stars is not None

def pump(ms=240):
    t0 = time.monotonic()
    while (time.monotonic() - t0) * 1000 < ms:
        app.processEvents()
        time.sleep(0.01)

pump(60)

touchpad = QPointingDevice(
    "touchpad", 1, QPointingDevice.DeviceType.TouchPad, QPointingDevice.PointerType.Finger,
    QPointingDevice.Capability.Position | QPointingDevice.Capability.Scroll, 2, 0,
)
mouse = QPointingDevice(
    "mouse", 2, QPointingDevice.DeviceType.Mouse, QPointingDevice.PointerType.Generic,
    QPointingDevice.Capability.Position | QPointingDevice.Capability.Scroll, 1, 3,
)

def send_wheel(pixel_delta, angle_delta, phase, dev):
    pos = QPointF(200, 200)
    ev = QWheelEvent(
        pos, pos, pixel_delta, angle_delta,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        phase, False, Qt.MouseEventSource.MouseEventNotSynthesized, dev,
    )
    app.sendEvent(win, ev)
    app.processEvents()

# 1a. Touchpad two-finger scroll (ScrollBegin + ScrollUpdate, pixelDelta + angleDelta): exact 1:1, no double scroll
send_wheel(QPoint(0, -40), QPoint(0, -40), Qt.ScrollPhase.ScrollBegin, touchpad)
send_wheel(QPoint(0, -35), QPoint(0, -35), Qt.ScrollPhase.ScrollUpdate, touchpad)
send_wheel(QPoint(0, 0), QPoint(0, 0), Qt.ScrollPhase.ScrollEnd, touchpad)
assert abs(flick.property("contentY") - 75.0) < 0.5, f"expected 75, got {flick.property('contentY')}"

def wait_glide(max_ms=1500):
    t0 = time.monotonic()
    while (time.monotonic() - t0) * 1000 < max_ms:
        app.processEvents()
        if not wa.property("gliding"):
            return
        time.sleep(0.01)

# 1b. High-res sub-notch angleDelta without pixelDelta scrolls smoothly without runaway boost
wa = win.findChild(object, "wa")
flick.setProperty("contentY", 0)
send_wheel(QPoint(0, 0), QPoint(0, -24), Qt.ScrollPhase.NoScrollPhase, touchpad)
send_wheel(QPoint(0, 0), QPoint(0, -24), Qt.ScrollPhase.NoScrollPhase, touchpad)
assert wa.property("boost") == 1.0, f"sub-notch should not ramp boost: {wa.property('boost')}"
wait_glide()
assert flick.property("contentY") > 20.0, f"expected sub-notch scroll > 20, got {flick.property('contentY')}"

# 1c. Mouse discrete wheel notch still glides smoothly without jumping ahead
flick.setProperty("contentY", 0)
send_wheel(QPoint(0, 0), QPoint(0, -120), Qt.ScrollPhase.NoScrollPhase, mouse)
wait_glide()
assert abs(flick.property("contentY") - 110.0) < 1.0, f"expected 110, got {flick.property('contentY')}"

# 2a. Hovering across StarRating and 0 chip must NOT change shown value or emit rated()
zero_btn = sr.findChild(QQuickItem, "ratingZeroBtn")
assert zero_btn is not None
p_zero = zero_btn.mapToScene(QPointF(zero_btn.width() / 2, zero_btn.height() / 2))
p_star5 = stars.mapToScene(QPointF(stars.width() - 4, stars.height() / 2))
p_star1 = stars.mapToScene(QPointF(4, stars.height() / 2))
app.sendEvent(win, QHoverEvent(QEvent.Type.HoverMove, p_zero, p_zero, p_star1))
app.sendEvent(win, QHoverEvent(QEvent.Type.HoverMove, p_star5, p_star5, p_zero))
app.processEvents()
assert sr.property("shown") == 2.0, f"hover changed shown: {sr.property('shown')}"
assert sr.property("emitted").toVariant() == [], f"hover emitted rated: {sr.property('emitted').toVariant()}"

# 2b. Right-click must NOT change rating
for etype, btns in (
    (QEvent.Type.MouseButtonPress, Qt.MouseButton.RightButton),
    (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
):
    app.sendEvent(win, QMouseEvent(etype, p_star5, p_star5, Qt.MouseButton.RightButton, btns, Qt.KeyboardModifier.NoModifier))
    app.processEvents()
assert sr.property("value") == 2.0 and sr.property("shown") == 2.0
assert sr.property("emitted").toVariant() == []

# 2c. Left-click + drag previews while pressed and commits on release
app.sendEvent(win, QMouseEvent(QEvent.Type.MouseButtonPress, p_star1, p_star1, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
app.processEvents()
assert sr.property("shown") == 0.5, f"press preview expected 0.5, got {sr.property('shown')}"
app.sendEvent(win, QMouseEvent(QEvent.Type.MouseMove, p_star5, p_star5, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
app.processEvents()
assert sr.property("shown") == 5.0, f"drag preview expected 5.0, got {sr.property('shown')}"
app.sendEvent(win, QMouseEvent(QEvent.Type.MouseButtonRelease, p_star5, p_star5, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
app.processEvents()
assert sr.property("value") == 5.0 and sr.property("emitted").toVariant() == [5.0]

# 2d. Left-click on 0 chip commits 0.0
app.sendEvent(win, QMouseEvent(QEvent.Type.MouseButtonPress, p_zero, p_zero, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
app.sendEvent(win, QMouseEvent(QEvent.Type.MouseButtonRelease, p_zero, p_zero, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
app.processEvents()
assert sr.property("value") == 0.0 and sr.property("emitted").toVariant() == [5.0, 0.0]
"""
        env = dict(os.environ)
        if sys.platform.startswith("linux"):
            env.setdefault("QT_QPA_PLATFORM", "offscreen")
        res = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"QML input test failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
