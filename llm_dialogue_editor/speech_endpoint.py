import math
import re

from .config import USER_SENTENCE_GAP_MIN_SEC, USER_SENTENCE_GAP_MAX_SEC


def planned_sentence_count(text):
    parts = re.split(r"[。！？!?]+|\.(?=\s|$)|[\r\n]+", text or "")
    return sum(bool(part.strip(" \t\r\n「」『』（）()[]\"'")) for part in parts)


class SentenceGapEndPolicy:
    """Pure state updates; no callbacks, UI or I/O may run inside observe()."""

    def __init__(self, sentence_count, normal_silence_sec,
                 gap_min_sec=USER_SENTENCE_GAP_MIN_SEC, gap_max_sec=USER_SENTENCE_GAP_MAX_SEC):
        if not math.isfinite(normal_silence_sec) or normal_silence_sec <= 0:
            raise ValueError("通常の発話終了判定は0より大きい秒数を指定してください")
        if not all(math.isfinite(value) for value in (gap_min_sec, gap_max_sec)) or not 0 < gap_min_sec <= gap_max_sec:
            raise ValueError("文間の秒数の範囲が不正です")
        self.expected_gaps = max(0, sentence_count - 1)
        self.normal_silence_sec = normal_silence_sec
        self.gap_min_sec = gap_min_sec
        self.gap_max_sec = gap_max_sec
        self.reset()

    def reset(self):
        self.completed_gaps = 0
        self._silence_started_at = None

    def observe(self, active, now, last_active_at):
        if active:
            if self._silence_started_at is not None:
                gap = now - self._silence_started_at
                if self._is_finished(gap):
                    return True
                if self.completed_gaps < self.expected_gaps and self.gap_min_sec - 1e-9 <= gap <= self.gap_max_sec + 1e-9:
                    self.completed_gaps += 1
            self._silence_started_at = None
            return False
        if self._silence_started_at is None:
            self._silence_started_at = last_active_at
        return self._is_finished(now - self._silence_started_at)

    def _is_finished(self, silence_sec):
        if self.completed_gaps < self.expected_gaps:
            return silence_sec > self.gap_max_sec + 1e-9
        return silence_sec + 1e-9 >= self.normal_silence_sec
