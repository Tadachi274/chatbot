"""Run the MaAI models in a child process with one response per audio frame."""

import json
import os
import queue
import sys


FRAME_SAMPLES = 1280  # 16 kHz / 12.5 Hz (Japanese Mimi models)
FRAME_BYTES = FRAME_SAMPLES * 4


def predict(model, samples, silence):
    model.process(samples, silence)
    try:
        result = model.result_dict_queue.get_nowait()
    except queue.Empty:
        # The streaming encoder can skip its first frame after a reset.
        return None

    kinds = result["nod"]
    params = result["nod_para"]
    return {
        "probability": float(params["p_nod"]),
        "kind": max(("short", "long", "long_p"), key=lambda kind: kinds[f"p_nod_{kind}"]),
        # MaAI returns a zero-based class for 1, 2, or 3+ nods.
        "repetitions": int(params["nod_repetitions_pred"]) + 1,
        "speed": float(params["nod_speed"]),
    }


def main():
    # Keep MaAI startup messages away from the JSON protocol.
    output = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr

    def reply(message):
        print(json.dumps(message), file=output, flush=True)

    try:
        import numpy as np
        from maai import MaaiInput, MaaiMultiple
        from silero_speech import SileroSpeech

        speech = SileroSpeech()

        model = MaaiMultiple(
            configs=[{"mode": mode, "lang": "jp"} for mode in ("nod", "nod_para")],
            audio_ch1=MaaiInput.Chunk(),
            audio_ch2=MaaiInput.Zero(),
            frame_rate=12.5,
            model_type="normal-ver2",
            device="cpu",
            mimi_onnx_cpu_intra_threads=2,
            mimi_onnx_cpu_inter_threads=1,
        )
        silence = np.zeros(FRAME_SAMPLES, dtype=np.float32)
        reply({"ready": True})
        while reset := sys.stdin.buffer.read(1):
            frame = sys.stdin.buffer.read(FRAME_BYTES)
            if len(frame) != FRAME_BYTES:
                break
            if reset == b"1":
                model.reset_runtime_state()
                speech.reset()
            samples = np.frombuffer(frame, dtype="<f4")
            recent_speech, rms, windows = speech.observe(samples)
            result = predict(model, samples, silence)
            reply({"prediction": result, "recent_speech": recent_speech, "rms": rms, "vad_windows": windows})
    except Exception as exc:
        reply({"error": str(exc)})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
