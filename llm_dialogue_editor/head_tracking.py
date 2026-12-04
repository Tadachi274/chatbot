import math
import threading

from .config import HEAD_HOLD_AXES, HEAD_HOLD_INTERVAL_SEC, HEAD_HOLD_DURATION_SEC, HEAD_HOLD_PRIORITY


def head_tracking_reference():
    return {"modes": ["auto", "fixed"], "fixed_axes": dict(HEAD_HOLD_AXES),
            "interval_sec": HEAD_HOLD_INTERVAL_SEC, "hold_sec": HEAD_HOLD_DURATION_SEC,
            "priority": HEAD_HOLD_PRIORITY,
            "note": "意図のある首動作・うなづき・視線逸らし中は固定送信を中断し、終了後に再開する。実機での追従抑制効果は未確認。"}


def head_tracking_mode(value):
    if value not in ("auto", "fixed"):
        raise ValueError(f"未知の首追従モードです: {value}")
    return value


def restore_head_tracking(plot, previous):
    """Only the motion LLM owns this setting, including explicit auto overrides."""
    prior_turns = {turn.get("id"): turn for turn in previous.get("turns", [])}
    pairs = [(plot.get("runtime_defaults", {}), previous.get("runtime_defaults", {}))]
    pairs.extend((turn, prior_turns.get(turn.get("id"), {})) for turn in plot.get("turns", []))
    for new, old in pairs:
        if "head_tracking" in old:
            new["head_tracking"] = old["head_tracking"]
        else:
            new.pop("head_tracking", None)
    return plot


class HeadHoldSchedule:
    """State-only scheduling; robot I/O always happens outside this lock."""

    def __init__(self):
        self._lock = threading.Lock()
        self._next_due = 0.0
        self._suspended_until = 0.0
        self._face_updates = 0

    def begin_face_update(self):
        with self._lock:
            self._face_updates += 1

    def end_face_update(self, changed):
        with self._lock:
            self._face_updates -= 1
            if changed:
                self._next_due = 0.0

    def suspend(self, now, duration):
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("首固定の中断時間は0以上の有限数で指定してください")
        with self._lock:
            self._suspended_until = max(self._suspended_until, now + duration)
            self._next_due = self._suspended_until

    def claim(self, now):
        with self._lock:
            if self._face_updates or now < max(self._next_due, self._suspended_until):
                return False
            self._next_due = now + HEAD_HOLD_INTERVAL_SEC
            return True

    def suspended(self, now):
        with self._lock:
            return bool(self._face_updates) or now < self._suspended_until
