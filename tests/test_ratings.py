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


if __name__ == "__main__":
    unittest.main()
