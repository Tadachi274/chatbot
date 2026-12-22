from ..robot_style_editor.panels.mic_activity_panel import MicActivityPanel
from ..robot_style_editor.audio.voice_activity_source import MacMicVolumeActivitySource
from .listening_nod import MAX_CANDIDATE_AGE_SEC
from .silero_speech import SAMPLE_RATE, WINDOW_SAMPLES
from .speech_endpoint import SentenceGapEndPolicy


class MultiSentenceMicPanel(MicActivityPanel):
    expected_sentence_count = 1
    listening_nods = None
    listening_nod_turn = None

    def create_activity_source(self):
        source = super().create_activity_source()
        source.end_policy = SentenceGapEndPolicy(self.expected_sentence_count, self.silence_hold_sec)
        session, turn = self.listening_nods, self.listening_nod_turn
        if session is not None and isinstance(source, MacMicVolumeActivitySource):
            on_end = source.on_end

            def end_speech(ended_at):
                session.close_turn(turn)
                on_end(ended_at)

            source.on_end = end_speech
            source.vad_end_policy = SentenceGapEndPolicy(self.expected_sentence_count, self.silence_hold_sec)
            source.vad_max_age_sec = MAX_CANDIDATE_AGE_SEC
            source.vad_frame_sec = WINDOW_SAMPLES / SAMPLE_RATE
            session.set_vad_receiver(turn, source.observe_vad)
            source.on_waveform = lambda samples, at, speaking: session.capture(turn, samples, at, speaking)
        return source
