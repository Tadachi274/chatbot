"""Bounded audio transport and nod decisions for one robot run."""

import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

from .config import NOD_PRESETS
from .maai_nod_worker import FRAME_BYTES


PROBABILITY_THRESHOLD = 0.5
AUDIO_BYTES_PER_SECOND = 16000 * 4
MAX_CANDIDATE_AGE_SEC = 0.35
COOLDOWN_SEC = 1.5
STARTUP_TIMEOUT_SEC = 180
INFERENCE_TIMEOUT_SEC = 2
PRESET_BY_KIND = {"short": "small", "long": "normal", "long_p": "large"}


class ListeningNodSession:
    def __init__(self, send_nod):
        self.send_nod = send_nod
        self.turn_lock = threading.Lock()
        self.turn = None
        self.speaking_turn = None
        self.vad_receiver = None
        self.ready = threading.Event()
        self.finished = threading.Event()
        self.stopped = threading.Event()
        self.audio = queue.Queue(maxsize=4)
        self.sequence = 0
        self.motion_until = 0.0

    def start(self):
        threading.Thread(target=self.run, name="maai-nod-session").start()

    def stop(self):
        self.close_turn()
        self.stopped.set()

    def open_turn(self, turn):
        with self.turn_lock:
            self.speaking_turn = None
            self.turn = turn

    def set_vad_receiver(self, turn, receiver):
        with self.turn_lock:
            if self.turn == turn:
                self.vad_receiver = receiver

    def close_turn(self, turn=None):
        with self.turn_lock:
            if turn is None or self.turn == turn:
                self.turn = None
                self.speaking_turn = None
                self.vad_receiver = None

    def capture(self, turn, samples, captured_at, speaking):
        with self.turn_lock:
            if self.turn != turn or self.stopped.is_set():
                return
            self.speaking_turn = turn if speaking else None
        if not self.ready.is_set():
            return
        self.sequence += 1
        block = (turn, self.sequence, captured_at, samples.astype("<f4", copy=False).tobytes())
        try:
            self.audio.put_nowait(block)
        except queue.Full:
            # One producer. Drop an older block and mark the gap via sequence IDs.
            try:
                self.audio.get_nowait()
            except queue.Empty:
                pass
            self.audio.put_nowait(block)

    def can_send(self, turn, captured_at, now):
        return (
            self.turn == turn == self.speaking_turn
            and not self.stopped.is_set()
            and 0 <= now - captured_at <= MAX_CANDIDATE_AGE_SEC
        )

    def reserve_nod(self, turn, captured_at, now, duration):
        with self.turn_lock:
            if now < self.motion_until or not self.can_send(turn, captured_at, now):
                return False
            self.motion_until = now + duration
            return True

    def run(self):
        process = None
        reader = None
        try:
            if self.stopped.is_set():
                return
            worker = Path(__file__).with_name("maai_nod_worker.py")
            process = subprocess.Popen(
                [os.environ.get("MAAI_PYTHON") or sys.executable, "-u", str(worker)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                env={**os.environ, "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"},
            )
            replies = queue.Queue()

            def read_replies():
                try:
                    for line in process.stdout:
                        replies.put(json.loads(line))
                except (OSError, ValueError):
                    pass
                finally:
                    replies.put({"error": "MaAI子プロセスとの通信が終了しました"})

            reader = threading.Thread(target=read_replies, name="maai-nod-replies", daemon=True)
            reader.start()
            if not (self.receive(replies, STARTUP_TIMEOUT_SEC) or {}).get("ready"):
                return
            self.ready.set()
            self.stream(process, replies)
        except (OSError, RuntimeError, ValueError) as exc:
            if not self.stopped.is_set():
                print(f"[MaAI] 傾聴うなづきを停止: {exc}", flush=True)
        finally:
            self.ready.clear()
            self.finished.set()
            if process is not None:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                process.stdin.close()
                if reader is not None:
                    reader.join(timeout=1)
                process.stdout.close()

    def receive(self, replies, timeout):
        deadline = time.monotonic() + timeout
        while not self.stopped.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("MaAIの応答がタイムアウトしました")
            try:
                reply = replies.get(timeout=min(0.05, remaining))
            except queue.Empty:
                continue
            if "error" in reply:
                raise RuntimeError(reply["error"])
            return reply
        return None

    def stream(self, process, replies):
        pending = bytearray()
        last_turn = last_sequence = None
        reset = True
        above_threshold = False
        next_nod_at = 0.0
        while not self.stopped.is_set():
            if process.poll() is not None:
                raise RuntimeError(f"MaAI子プロセスが終了しました ({process.returncode})")
            try:
                turn, sequence, captured_at, samples = self.audio.get(timeout=0.05)
            except queue.Empty:
                continue
            if turn != self.turn or time.monotonic() - captured_at > MAX_CANDIDATE_AGE_SEC:
                continue
            if last_sequence is None or turn != last_turn or sequence != last_sequence + 1:
                pending.clear()
                reset = True
                above_threshold = False
            last_turn, last_sequence = turn, sequence
            pending.extend(samples)
            while len(pending) >= FRAME_BYTES and turn == self.turn and not self.stopped.is_set():
                frame_end = captured_at - (len(pending) - FRAME_BYTES) / AUDIO_BYTES_PER_SECOND
                discontinuity = reset
                process.stdin.write((b"1" if reset else b"0") + pending[:FRAME_BYTES])
                process.stdin.flush()
                del pending[:FRAME_BYTES]
                reset = False
                reply = self.receive(replies, INFERENCE_TIMEOUT_SEC)
                with self.turn_lock:
                    receiver = self.vad_receiver if turn == self.turn else None
                if receiver is not None and reply and reply.get("vad_windows"):
                    windows = [(frame_end - samples_ago / 16000, active)
                               for samples_ago, active in reply["vad_windows"]]
                    receiver(windows, discontinuity)
                prediction = reply and reply.get("prediction")
                if prediction is None:
                    continue
                probability = prediction.get("probability", 0)
                high = (reply.get("recent_speech") is True
                        and math.isfinite(probability) and probability >= PROBABILITY_THRESHOLD)
                now = time.monotonic()
                if high and not above_threshold and now >= next_nod_at and self.can_send(turn, captured_at, now):
                    kind = prediction.get("kind")
                    count = prediction.get("repetitions")
                    if kind in PRESET_BY_KIND and count in (1, 2, 3):
                        params = {**NOD_PRESETS[PRESET_BY_KIND[kind]], "times": count}
                        if self.send_nod(self, turn, captured_at, params):
                            next_nod_at = now + COOLDOWN_SEC
                            print(f"[MaAI] nod={kind} p={probability:.2f} times={count} "
                                  f"speed={prediction.get('speed')} rms={reply.get('rms')}", flush=True)
                above_threshold = high
