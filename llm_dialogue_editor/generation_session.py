"""One cancellable generation, independent of the next generation's state."""

import queue
import threading
from uuid import uuid4


class GenerationCancelled(RuntimeError):
    pass


class GenerationSession:
    def __init__(self, previous=None, pipeline=None):
        self.id = uuid4().hex
        self.previous = previous or {}
        self.pipeline = pipeline
        self.expected_history = None
        self._lock = threading.Lock()
        self._state = "generating"

    @property
    def state(self):
        with self._lock:
            return self._state

    def check(self):
        if self.state == "cancelled":
            raise GenerationCancelled("生成はキャンセルされました")

    def cancel(self):
        with self._lock:
            if self._state != "generating":
                return False
            self._state = "cancelled"
            return True

    def begin_commit(self):
        with self._lock:
            if self._state != "generating":
                return False
            self._state = "saving"
            return True

    def while_generating(self, action):
        """Serialize the short initial-request claim against cancellation."""
        with self._lock:
            if self._state != "generating":
                raise GenerationCancelled("生成はキャンセルされました")
            return action()

    def finish(self, success):
        with self._lock:
            self._state = "completed" if success else "failed"

    def wait_for_reply(self, reply):
        while True:
            self.check()
            try:
                answer = reply.get(timeout=0.1)
            except queue.Empty:
                continue
            self.check()
            return answer
