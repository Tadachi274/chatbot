"""Recent speech detection for the listening nod worker."""

import numpy as np


SAMPLE_RATE = 16000
WINDOW_SAMPLES = 512
SPEECH_THRESHOLD = 0.5
HOLD_SAMPLES = int(0.24 * SAMPLE_RATE)


class SileroSpeech:
    def __init__(self):
        import torch
        from silero_vad import load_silero_vad

        self.to_tensor = torch.from_numpy
        self.model = load_silero_vad(onnx=True)
        self.reset()

    def reset(self):
        self.model.reset_states()
        self.pending = np.empty(0, dtype=np.float32)
        self.processed_samples = 0
        self.last_speech_end = None

    def observe(self, samples):
        rms = float(np.sqrt(np.mean(np.square(samples))))
        self.pending = np.concatenate((self.pending, samples))
        offset = 0
        windows = []
        while offset + WINDOW_SAMPLES <= len(self.pending):
            window = self.pending[offset:offset + WINDOW_SAMPLES]
            probability = self.model(self.to_tensor(window), SAMPLE_RATE).item()
            offset += WINDOW_SAMPLES
            self.processed_samples += WINDOW_SAMPLES
            active = probability >= SPEECH_THRESHOLD
            windows.append((len(self.pending) - offset, active))
            if active:
                self.last_speech_end = self.processed_samples
        self.pending = self.pending[offset:]
        recent_speech = (
            self.last_speech_end is not None
            and self.processed_samples + len(self.pending) - self.last_speech_end <= HOLD_SAMPLES
        )
        return recent_speech, rms, windows
