import copy
import hashlib
import json
import math
import os
from pathlib import Path
from uuid import uuid4

from ..robot_style_editor.audio.wav_silence import trim_silence_to_wav
from ..robot_style_editor.clients.tts_client import TTSClient
from .config import BASE_DIR
from .converter import plot_to_runtime_turns


AUDIO_CACHE_DIR = BASE_DIR / "audio_cache"


class AudioPreparationRequired(ValueError):
    pass


def audio_key(segment, settings):
    payload = {
        "text": segment["text"],
        "instructions": segment["voice"]["tts_instructions"],
        "engine": settings.get("engine", "aitalk"),
        "openai_model": os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def measured_duration(value):
    duration = float(value)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"TTS音声の長さが不正です: {value}")
    return duration


def sentence_map(plot):
    result = {}
    for turn in plot.get("turns", []):
        if turn.get("speaker") != "robot":
            continue
        for segment in turn.get("segments", []):
            if segment.get("type") != "sentence":
                continue
            identity = (turn.get("id"), segment.get("id"))
            if not all(identity) or identity in result:
                raise ValueError("TTS音声に対応する発話・segmentのidが未指定または重複しています")
            result[identity] = segment
    return result


def restore_measured_audio(plot, measured_plot):
    """Keep measured audio authoritative while later LLMs edit behaviors and pauses."""
    plot = copy.deepcopy(plot)
    source = sentence_map(measured_plot)
    destination = sentence_map(plot)
    if list(source) != list(destination):
        raise ValueError("TTS生成後に発話の構成が変更されました。表情・動作・タイミング担当は言葉と声質を変更できません")
    settings = plot["runtime_defaults"]["tts"]
    for turn in plot_to_runtime_turns(plot):
        for segment in turn.get("segments", []):
            if segment.get("type") != "sentence":
                continue
            identity = (turn["id"], segment["id"])
            audio = source[identity]["audio"]
            if audio["key"] != audio_key(segment, settings):
                raise ValueError(f"TTS生成後に言葉・声質が変更されました: {identity}")
            destination[identity]["audio"] = copy.deepcopy(audio)
            destination[identity]["duration_sec"] = measured_duration(audio["duration_sec"])
    return plot


class DialogueAudioPreparer:
    def __init__(self, client=None, cancellation_check=None):
        self.client = client
        self.cancellation_check = cancellation_check or (lambda: None)

    def prepare(self, plot, progress=None):
        self.cancellation_check()
        plot = copy.deepcopy(plot)
        settings = plot["runtime_defaults"]["tts"]
        client = self.client or TTSClient()
        client.set_tts_engine(settings.get("engine", "aitalk"))
        client.set_playback_target(settings.get("playback_target", "robot"))
        originals = sentence_map(plot)
        units = [
            (turn, segment)
            for turn in plot_to_runtime_turns(plot)
            for segment in turn.get("segments", [])
            if segment.get("type") == "sentence"
        ]
        if not units:
            raise ValueError("TTSを生成するロボ発話がありません")
        for index, (turn, segment) in enumerate(units, start=1):
            self.cancellation_check()
            if progress:
                progress(index - 1, len(units), "音声を生成・計測しています")
            key = audio_key(segment, settings)
            original = originals[(turn["id"], segment["id"])]
            existing = original.get("audio") or {}
            reusable = (existing.get("key") == key and existing.get("target") == client.playback_target
                        and existing.get("engine") == client.tts_engine)
            if reusable:
                if client.is_robot_playback():
                    reusable = bool(existing.get("remote_audio_id") and existing.get("remote_endpoint") == client.robot_play_audio_url)
                else:
                    reusable = bool(existing.get("wav_path") and (BASE_DIR / existing["wav_path"]).is_file())
            if reusable:
                original["duration_sec"] = measured_duration(existing["duration_sec"])
                if progress:
                    progress(index, len(units), f"生成済み音声を再利用: {original['duration_sec']:.2f}秒")
                continue
            audio = {"key": key, "engine": client.tts_engine, "target": client.playback_target}
            instructions = segment["voice"]["tts_instructions"]
            if client.is_robot_playback() and client.tts_engine == "aitalk":
                remote = client.prepare_remote_audio(text=segment["text"], instructions=instructions)
                self.cancellation_check()
            else:
                AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                target = AUDIO_CACHE_DIR / f"{key}.wav"
                if not target.exists():
                    raw = client.synthesize_to_wav(text=segment["text"], instructions=instructions, output_dir=AUDIO_CACHE_DIR)
                    self.cancellation_check()
                    if raw is None:
                        raise ValueError("TTSから音声が返りませんでした")
                    trimmed = AUDIO_CACHE_DIR / f"{key}_{uuid4().hex}.wav"
                    try:
                        trim_silence_to_wav(Path(raw), trimmed)
                        trimmed.replace(target)
                    finally:
                        trimmed.unlink(missing_ok=True)
                        if Path(raw) != target:
                            Path(raw).unlink(missing_ok=True)
                audio["wav_path"] = str(target.relative_to(BASE_DIR))
                if client.is_robot_playback():
                    self.cancellation_check()
                    remote = client.upload_remote_audio(target, segment["text"], instructions, instructions.get("tts_speaker_change"))
                    self.cancellation_check()
                else:
                    remote = None
                    audio["duration_sec"] = measured_duration(client.get_wav_duration_sec(target))
            if client.is_robot_playback():
                if not remote or not remote.get("audio_id"):
                    raise ValueError("ニコラから生成済み音声のIDが返りませんでした")
                audio.update(remote_audio_id=remote["audio_id"], remote_endpoint=client.robot_play_audio_url,
                             duration_sec=measured_duration(remote["duration"]))
            original = originals[(turn["id"], segment["id"])]
            original["duration_sec"] = audio["duration_sec"]
            original["audio"] = audio
            if progress:
                progress(index, len(units), f"音声の長さ: {audio['duration_sec']:.2f}秒")
        self.cancellation_check()
        if plot.get("research_audio"):
            plot["research_audio"]["skipped"] = False
        return plot


def prepared_runtime_turns(plot, client):
    if plot.get("research_audio", {}).get("skipped"):
        raise AudioPreparationRequired("研究者設定でTTS生成を省略しています。「音声を準備」を実行してください。動作の配置は仮のため、実測長で確認が必要です")
    turns = plot_to_runtime_turns(plot)
    settings = plot["runtime_defaults"]["tts"]
    for turn in turns:
        for segment in turn.get("segments", []):
            if segment.get("type") != "sentence":
                continue
            audio = segment.pop("audio", None)
            if not audio or audio.get("key") != audio_key(segment, settings):
                raise AudioPreparationRequired("生成済み音声がないか、言葉・声質・話者が変更されています。音声を準備してください")
            if audio["target"] != client.playback_target:
                raise AudioPreparationRequired("音声の再生先が生成時と異なります。選択中の再生先で音声を準備してください")
            segment["duration"] = measured_duration(audio["duration_sec"])
            if client.is_robot_playback():
                if audio.get("remote_endpoint") != client.robot_play_audio_url:
                    raise AudioPreparationRequired("ニコラの音声再生サーバーが生成時と異なります。音声を準備してください")
                segment["remote_audio_id"] = audio["remote_audio_id"]
            else:
                path = BASE_DIR / audio["wav_path"]
                if not path.is_file():
                    raise AudioPreparationRequired("保存済みTTS音声が見つかりません。音声を準備してください")
                segment["wav_path"] = str(path)
        if turn.get("role") == "staff":
            turn["duration"] = sum(segment["duration"] for segment in turn["segments"])
    return turns
