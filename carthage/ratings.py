"""Personal game ratings (0.0–5.0 in 0.5 steps), replayability tags, and append-only
activity history (ratings, replayability changes, and play sessions).

Stored beside playtime.json in ~/.config/carthage/:
  - ratings.json:   {gameId: {"rating": float|None, "replayability": str, "updated_at": int}}
  - activity.jsonl: one JSON object per line, append-only (for a future Activity/Verlauf view)
"""

import json
import math
import os
import time

from .chrome import CONFIG_HOME

REPLAYABILITY_VALUES = ("low", "normal", "high")
MIN_LOGGED_PLAY_SECONDS = 30  # ignore immediate failed launches


def normalize_rating(value):
    """Normalize a numeric rating to {0.0, 0.5, ..., 5.0}, or None if invalid/unrated."""
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v < 0.0:
        return None
    return round(min(5.0, max(0.0, v)) * 2.0) / 2.0


class RatingLog:
    def __init__(self, enabled=True, config_dir=None):
        self._enabled = enabled and not os.environ.get("GC_DEMO")
        base = config_dir if config_dir is not None else (CONFIG_HOME / "carthage")
        self._path = base / "ratings.json"
        self._activity_path = base / "activity.jsonl"
        self._data = {}
        self._mem_activity = []
        if self._enabled:
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for gid, entry in raw.items():
                        if not isinstance(entry, dict):
                            continue
                        r = normalize_rating(entry.get("rating"))
                        rep = entry.get("replayability", "")
                        if rep not in REPLAYABILITY_VALUES:
                            rep = ""
                        if r is not None or rep:
                            try:
                                updated_at = int(entry.get("updated_at") or 0)
                            except (TypeError, ValueError):
                                updated_at = 0
                            self._data[gid] = {
                                "rating": r,
                                "replayability": rep,
                                "updated_at": updated_at,
                            }
            except (OSError, ValueError):
                self._data = {}

    def rating_of(self, game_id):
        """Float 0.0–5.0 (in 0.5 steps), or None if unrated."""
        e = self._data.get(game_id)
        return e["rating"] if e is not None else None

    def replayability_of(self, game_id):
        """'low' | 'normal' | 'high' | ''."""
        e = self._data.get(game_id)
        return e["replayability"] if e is not None else ""

    def set_rating(self, game_id, value, title=""):
        """Set a game's 0.0–5.0 half-star rating and append a history event if it changed."""
        new_r = normalize_rating(value)
        if not game_id or new_r is None:
            return False
        cur = self._data.get(game_id)
        old_r = cur["rating"] if cur is not None else None
        if old_r == new_r:
            return False
        now = int(time.time())
        rep = cur["replayability"] if cur is not None else ""
        self._data[game_id] = {"rating": new_r, "replayability": rep, "updated_at": now}
        self._save()
        self._append_activity({
            "t": now, "type": "rating", "game_id": game_id, "title": title,
            "from": old_r, "to": new_r,
        })
        return True

    def clear_rating(self, game_id, title=""):
        """Reset a game's rating back to unrated (None) while keeping activity history."""
        cur = self._data.get(game_id)
        if not game_id or cur is None or cur["rating"] is None:
            return False
        old_r = cur["rating"]
        now = int(time.time())
        if cur["replayability"]:
            self._data[game_id] = {"rating": None, "replayability": cur["replayability"], "updated_at": now}
        else:
            del self._data[game_id]
        self._save()
        self._append_activity({
            "t": now, "type": "rating", "game_id": game_id, "title": title,
            "from": old_r, "to": None,
        })
        return True

    def set_replayability(self, game_id, value, title=""):
        """Set a game's replayability ('low' | 'normal' | 'high') and append a history event if changed."""
        if not game_id or value not in REPLAYABILITY_VALUES:
            return False
        cur = self._data.get(game_id)
        old_rep = cur["replayability"] if cur is not None else ""
        if old_rep == value:
            return False
        now = int(time.time())
        r = cur["rating"] if cur is not None else None
        self._data[game_id] = {"rating": r, "replayability": value, "updated_at": now}
        self._save()
        self._append_activity({
            "t": now, "type": "replayability", "game_id": game_id, "title": title,
            "from": old_rep, "to": value,
        })
        return True

    def clear_replayability(self, game_id, title=""):
        """Reset a game's replayability back to unset ('') while keeping activity history."""
        cur = self._data.get(game_id)
        if not game_id or cur is None or not cur["replayability"]:
            return False
        old_rep = cur["replayability"]
        now = int(time.time())
        if cur["rating"] is not None:
            self._data[game_id] = {"rating": cur["rating"], "replayability": "", "updated_at": now}
        else:
            del self._data[game_id]
        self._save()
        self._append_activity({
            "t": now, "type": "replayability", "game_id": game_id, "title": title,
            "from": old_rep, "to": "",
        })
        return True

    def record_play(self, game_id, seconds, title=""):
        """Append a completed play session to activity.jsonl (foundation for future Verlauf view)."""
        if not game_id or isinstance(seconds, bool):
            return False
        try:
            s = float(seconds)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(s) or s < MIN_LOGGED_PLAY_SECONDS:
            return False
        secs = int(round(s))
        self._append_activity({
            "t": int(time.time()), "type": "play", "game_id": game_id, "title": title,
            "seconds": secs,
        })
        return True

    def recent_activity(self, limit=200, types=None):
        """Read the newest activity entries (most recent first) for the Activity UI / tests."""
        if limit <= 0:
            return []
        allowed = set(types) if types is not None else None
        if not self._enabled:
            if allowed is None:
                return list(reversed(self._mem_activity[-limit:]))
            out = []
            for item in reversed(self._mem_activity):
                if item.get("type") in allowed:
                    out.append(item)
                    if len(out) >= limit:
                        break
            return out
        try:
            lines = self._activity_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        out = []
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            if allowed is not None and item.get("type") not in allowed:
                continue
            out.append(item)
            if len(out) >= limit:
                break
        return out

    def _save(self):
        if not self._enabled:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=1), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError as e:
            print(f"[ratings] couldn't save: {e}", flush=True)

    def _append_activity(self, event):
        if not self._enabled:
            self._mem_activity.append(dict(event))
            return
        try:
            self._activity_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._activity_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError as e:
            print(f"[ratings] couldn't append activity: {e}", flush=True)
