# chatbot/robot_style_editor/voice_activity_source.py

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import sounddevice as sd


@dataclass
class VoiceActivityState:
    volume: float = 0.0
    speaking: bool = False
    started_at: float | None = None
    ended_at: float | None = None


class BaseVoiceActivitySource:
    def start(self):
        raise NotImplementedError

    def stop(self):
        raise NotImplementedError

    def get_state(self) -> VoiceActivityState:
        raise NotImplementedError


class MacMicVolumeActivitySource(BaseVoiceActivitySource):
    """
    Macのマイク入力音量から話している/話していないを判定する。
    開始閾値と終了閾値を分けて、長い発話中の音量変動に強くする。
    """

    def __init__(
        self,
        start_threshold: float = 0.006,
        end_threshold: float = 0.003,
        start_hold_sec: float = 0.08,
        silence_hold_sec: float = 0.45,
        samplerate: int = 16000,
        blocksize: int = 1024,
        on_start=None,
        on_end=None,
        end_policy=None,
    ):
        self.start_threshold = start_threshold
        self.end_threshold = end_threshold
        self.start_hold_sec = start_hold_sec
        self.silence_hold_sec = silence_hold_sec
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.on_start = on_start
        self.on_end = on_end
        self.end_policy = end_policy
        self.on_waveform = None
        self.vad_end_policy = None
        self.vad_max_age_sec = 0.35
        self.vad_frame_sec = 0.032
        self._vad_observed_at = None
        self._vad_last_active_at = None

        self._state = VoiceActivityState()
        self._lock = threading.Lock()
        self._stream = None
        self._running = False

        self._above_start_since = None
        self._last_above_end_t = time.monotonic()

    def start(self):
        if self._running:
            return

        self._running = True
        self._above_start_since = None
        self._last_above_end_t = time.monotonic()

        if self.end_policy is not None:
            self.end_policy.reset()
        self._vad_observed_at = None
        if self.vad_end_policy is not None:
            self._state.ended_at = None
        self._stream = sd.InputStream(
            channels=1,
            samplerate=self.samplerate,
            blocksize=self.blocksize,
            callback=self._audio_callback,
        )
        self._stream.start()

    def stop(self):
        self._running = False

        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

        with self._lock:
            self._state.speaking = False

    def get_state(self) -> VoiceActivityState:
        with self._lock:
            return VoiceActivityState(
                volume=self._state.volume,
                speaking=self._state.speaking,
                started_at=self._state.started_at,
                ended_at=self._state.ended_at,
            )

    def _audio_callback(self, indata, frames, time_info, status):
        if not self._running:
            return

        volume = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))
        now = time.monotonic()
        callback = None
        callback_t = None

        with self._lock:
            was_speaking = self._state.speaking
            self._state.volume = volume

            # -------------------------
            # まだ発話中ではない場合
            # -------------------------
            if self.vad_end_policy is None and not was_speaking:
                if volume >= self.start_threshold:
                    if self._above_start_since is None:
                        self._above_start_since = now

                    if now - self._above_start_since >= self.start_hold_sec:
                        self._state.speaking = True
                        self._state.started_at = now
                        self._state.ended_at = None
                        self._last_above_end_t = now
                        self._above_start_since = None
                        if self.end_policy is not None:
                            self.end_policy.reset()

                        callback = self.on_start
                        callback_t = now
                else:
                    self._above_start_since = None

            elif self.vad_end_policy is None:
                # -------------------------
                # 発話中の場合
                # -------------------------
                active = volume >= self.end_threshold
                should_end = (
                    self.end_policy.observe(active, now, self._last_above_end_t)
                    if self.end_policy is not None
                    else not active and now - self._last_above_end_t >= self.silence_hold_sec
                )
                if active:
                    self._last_above_end_t = now
                if should_end:
                    self._state.speaking = False
                    self._state.ended_at = now

                    callback = self.on_end
                    callback_t = now

        if self.on_waveform is not None:
            try:
                self.on_waveform(indata, now, self._state.speaking)
            except Exception as e:
                print(f"[MIC_SOURCE] waveform callback error: {e}", flush=True)

        if callback is not None:
            try:
                callback(callback_t)
            except Exception as e:
                print(f"[MIC_SOURCE] callback error: {e}", flush=True)

    def observe_vad(self, windows, discontinuity=False):
        """Apply timestamped VAD frames from the inference thread."""
        now = time.monotonic()
        newest_at = windows[-1][0]
        if not 0 <= now - newest_at <= self.vad_max_age_sec:
            return

        started_at = ended_at = None
        with self._lock:
            if not self._running or self.vad_end_policy is None:
                return
            previous_at = self._vad_observed_at
            if previous_at is not None and newest_at <= previous_at:
                return
            self._vad_observed_at = newest_at
            if self._state.ended_at is not None:
                return
            if (discontinuity or previous_at is None
                    or newest_at - previous_at > self.vad_max_age_sec):
                self._above_start_since = None
                self.vad_end_policy.reset()
                # Only count silence covered by the resumed stream.
                self._vad_last_active_at = windows[0][0]
            for at, active in windows:
                if previous_at is not None and at <= previous_at:
                    continue
                if not self._state.speaking:
                    if not active:
                        self._above_start_since = None
                        continue
                    if self._above_start_since is None:
                        self._above_start_since = at - self.vad_frame_sec
                    if at - self._above_start_since + 1e-9 >= self.start_hold_sec:
                        self._state.speaking = True
                        self._state.started_at = started_at = at
                        self._vad_last_active_at = at
                        self.vad_end_policy.reset()
                    continue
                if self.vad_end_policy.observe(active, at, self._vad_last_active_at):
                    self._state.speaking = False
                    self._state.ended_at = ended_at = at
                    break
                if active:
                    self._vad_last_active_at = at

        if started_at is not None and self.on_start is not None:
            self.on_start(started_at)
        if ended_at is not None and self.on_end is not None:
            self.on_end(ended_at)


class RobotActActivitySource(BaseVoiceActivitySource):
    """
    本番環境用の差し替え先。
    filler_controller.py の _get_act() と同じ考え方で、
    xyz.get_latest().act を使って話者の発話状態を読む。
    """

    def __init__(
        self,
        xyz_client,
        act_threshold: int = 1,
        silence_hold_sec: float = 0.45,
        poll_interval: float = 0.03,
        on_start: Optional[Callable[[float], None]] = None,
        on_end: Optional[Callable[[float], None]] = None,
        end_policy=None,
    ):
        self.xyz_client = xyz_client
        self.act_threshold = act_threshold
        self.silence_hold_sec = silence_hold_sec
        self.poll_interval = poll_interval
        self.on_start = on_start
        self.on_end = on_end
        self.end_policy = end_policy

        self._state = VoiceActivityState()
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._last_active_t = 0.0
        self._last_logged_active = None

    def start(self):
        if self._running:
            return

        self._running = True
        self._last_active_t = time.monotonic()
        self._last_logged_active = None
        if self.end_policy is not None:
            self.end_policy.reset()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

        with self._lock:
            self._state.speaking = False

    def get_state(self) -> VoiceActivityState:
        with self._lock:
            return VoiceActivityState(
                volume=self._state.volume,
                speaking=self._state.speaking,
                started_at=self._state.started_at,
                ended_at=self._state.ended_at,
            )

    def _get_act(self) -> int:
        s = self.xyz_client.get_latest()
        return int(getattr(s, "act", 0)) if s else 0

    def _poll_loop(self):
        while self._running:
            now = time.monotonic()
            try:
                act = self._get_act()
            except Exception as e:
                print(f"[ACT] get_act error: {e}", flush=True)
                time.sleep(self.poll_interval)
                continue
            active = act >= self.act_threshold
            if active != self._last_logged_active:
                print(f"[ACT] active={active} act={act}", flush=True)
                self._last_logged_active = active

            callback = None
            callback_t = None
            with self._lock:
                was_speaking = self._state.speaking
                self._state.volume = float(act)

                if was_speaking:
                    should_end = (
                        self.end_policy.observe(active, now, self._last_active_t)
                        if self.end_policy is not None
                        else not active and now - self._last_active_t >= self.silence_hold_sec
                    )
                    if active:
                        self._last_active_t = now
                    if should_end:
                        print(
                            f"[ACT] speech end detected silence={now - self._last_active_t:.3f}s",
                            flush=True,
                        )
                        self._state.speaking = False
                        self._state.ended_at = now

                        callback = self.on_end
                        callback_t = now
                elif active:
                    self._last_active_t = now
                    self._state.speaking = True
                    self._state.started_at = now
                    self._state.ended_at = None
                    if self.end_policy is not None:
                        self.end_policy.reset()
                    callback = self.on_start
                    callback_t = now

            if callback is not None:
                try:
                    print(
                        "[ACT] callback start"
                        if callback is self.on_start
                        else "[ACT] callback end",
                        flush=True,
                    )
                    callback(callback_t)
                except Exception as e:
                    print(f"[ACT] callback error: {e}", flush=True)

            time.sleep(self.poll_interval)
