import copy

from ..conversation_tool.config import FACE_AXIS_PRIORITY, FACE_AXIS_VELOCITY
from .config import (
    DEFAULT_MIC_VOLUME_THRESHOLD,
    DEFAULT_ROBOT_RESPONSE_SILENCE_HOLD_SEC,
    DEFAULT_ROBOT_RESPONSE_DELAY_SEC,
    POST_ROBOT_SPEECH_LISTENING_DELAY_SEC,
    DEFAULT_TTS_SEGMENT_GAP_SEC,
    USER_SENTENCE_GAP_MIN_SEC,
    USER_SENTENCE_GAP_MAX_SEC,
)
from .face_adjustment import head_actuator_semantics
from .plot_defaults import create_initial_plot
from .discourse import discourse_boundaries
from .head_tracking import head_tracking_reference


def face_reference_context(axis_adjustment=False):
    initial_face = create_initial_plot("reference")["runtime_defaults"]["default_face"]
    reference = {
        "initial_default_face": initial_face,
        "smile_overlay": {"level_range": [1, 3], "default_level": initial_face["smile_overlay"]["level"]},
        "smile_expression_reference": {
            "source": "利用者による実機の表出強度の説明",
            "subtle_expression": "AffiliativeSmile1は無表情からほんの微かに柔らかくなる程度であり、明確な笑顔としては扱わない。",
            "required_overlay": "AffiliativeSmile・RewardSmile・WarmSmile・WaitSmileなど名前にSmileを含む全笑顔系emotionは、単体で使わず必ずsmile_overlay.enabled=true、level=1を併用する。基本顔・復帰途中・軸差分付きも同じ。非笑顔emotionへ自動追加しない。",
            "open_mouth_smile_sequence": "発話中の口を開ける笑顔（RewardSmile3、WarmSmile2）は短くし、その後はAffiliativeSmile3＋smile1など口を開けない落ち着いた笑顔にする。感情が大きく動く場合のみ、強い笑顔を約1秒持続させてから落ち着いた笑顔にする。通常の挨拶・承諾で毎回1秒に固定しない。表情担当が両表情を選び、タイミング担当が強い笑顔→落ち着いた笑顔の順に配置する。",
            "clear_smile": "明確に笑顔を表出したい場合は、利用可能なAffiliativeSmileのlevel 2以上、またはsmile_overlay.enabled=trueによる追加笑顔を選ぶ。微かな変化が目的ならlevel 1も使用できる。",
            "acceptance_expression": "利用者指定: ロボットが『任せて』など相手の依頼を引き受ける承諾を表すときは、RewardSmile系ではなく大きめのWarmSmile（対応表のWarmSmile level 2）を使う。明示的な表情禁止・限定は優先する。この指針のためだけに台詞を追加しない。",
        },
    }
    if axis_adjustment:
        reference.update(axis_delta_baseline=0, axis_value_range=[0, 255],
                         axis_velocity_reference=FACE_AXIS_VELOCITY, axis_priority_reference=FACE_AXIS_PRIORITY)
    return reference


def head_reference_context():
    return {
        "head_tracking_control": head_tracking_reference(),
        "neutral_axes": {"33": 128, "34": 128, "35": 128},
        "axis_value_range": [0, 255],
        "axes_meaning": head_actuator_semantics(),
        "velocity_reference": FACE_AXIS_VELOCITY,
        "velocity_meaning": "movemulti5へ渡すロボット固有の値。物理単位・値と実速度の対応は未確認。秒数や角度ではない。",
        "priority_reference": FACE_AXIS_PRIORITY,
        "priority_meaning": "コマンドの優先度。継続時間ではない。neutralへの明示的なリセットには5を使うが、通常の首動作の参考値は3。",
        "tracking_note": "128は軸の中央の参考値であり、相手への視線維持のための正面戻しは不要。指示なしなら音声方向への自動追従が動く。",
        "bow_note": "お辞儀はnodで表出し、head_motionやAU34の直接操作では作らない。方向や姿勢の変更はhead_motionを使う。",
        "direction_gesture_note": "方向を示すジェスチャーはAU33〜35を必要に応じて組み合わせる。目線は首に追随するためgazeは併送しない。視線は固定できず、gazeは明確な意図をもって視線を外す場合に使う。",
        "right_turn_hardware_note": "利用者の実機観察では、同じパラメータ変化量でもニコラ自身から見て右を向く動きは左より遅く、向いたことが伝わりにくい。右へ向く動作では、同程度の左向きの動作よりAU35の変化量を少し大きめにする。右向きはAU35を小さくする方向（128が正面、0側が右）。現在の向きからの変化量を考慮し、値は0〜255を守る。固定の補正倍率や物理速度との換算は未測定であり推測しない。",
        "negative_head_shake": "利用者指定: ロボットが否定・打ち消しの意味で『ううん』と言う場合、意味を伝える必要があればAU35で左右に首を振る。複数のhead_motionとして往復と元の向きへの復帰を表し、肯定の『うん』や相づちと区別する。nodは縦のうなづきなので代用しない。発話との同期はTTS長を基にタイミング担当が調整する。明示的な動作禁止は優先する。",
    }


def timing_reference_context(plot):
    mic = (plot.get("runtime_defaults") or {}).get("mic") or {}
    return {
        "defaults": {
            "silence_hold_sec": DEFAULT_ROBOT_RESPONSE_SILENCE_HOLD_SEC,
            "additional_delay_sec": DEFAULT_ROBOT_RESPONSE_DELAY_SEC,
        },
        "current_mic": copy.deepcopy(mic),
        "mic_volume_threshold_reference": DEFAULT_MIC_VOLUME_THRESHOLD,
        "silence_hold_meaning": "マイク音量がしきい値を下回った状態が何秒続いたら相手の発話終了と判定するか。ロボ発話ごとに指定する。",
        "multi_sentence_user_turn": {
            "gap_range_sec": [USER_SENTENCE_GAP_MIN_SEC, USER_SENTENCE_GAP_MAX_SEC],
            "rule": "自分の予定セリフの文数-1回の文間を待つ。範囲内の沈黙後に発話が再開した時だけ文間を1回数える。予定回数を観測後はsilence_hold_secで終了判定。観測未完了でも上限を超える沈黙で終了する。",
            "normal_threshold_note": "silence_hold_secは文間を数え終えた後の通常の終了判定値。複数文であることだけを理由にこれを文間上限まで延ばさない。",
        },
        "additional_delay_meaning": "発話終了と判定された後、ロボの返答を開始するまでの追加待ち時間（秒）。0は追加待ちなし。",
        "behavior_time_origin": "各ロボ発話の再生処理開始を0秒とする。音声と動作は別スレッドで開始するため、厳密な音声サンプル同期ではない。文ごとの開始や会話全体の開始ではない。",
        "units": {"start_sec": "秒", "duration_sec": "秒", "silence_hold_sec": "秒", "additional_delay_sec": "秒"},
        "value_constraints": {"start_sec": ">=0", "duration_sec": ">0", "silence_hold_sec": ">0", "additional_delay_sec": ">=0"},
        "sentence_duration": {
            "source": "tts",
            "meaning": "言葉・声質の確定後にTTSを生成して計測済み。各sentenceのduration_secが再生する音声の実測長。変更しない。",
            "event_timing_note": "先行音声の実測長とpauseを合計して動作を配置する。単語ごとの時刻は取得しておらず、音声全体の長さだけから単語の正確な時刻が分かるとは扱わない。",
        },
        "pause_note": "文間のpauseは秒数で指定する。ロボ発話末尾のpauseは不要。返答前の待ちを末尾pauseで代用しない。",
        "tts_segment_gap_default_sec": DEFAULT_TTS_SEGMENT_GAP_SEC,
        "tts_segment_gap_note": "同じロボ発話内で隣り合うsentenceは別々のTTS音声。明示的なpauseがない場合、システムが音声間に既定のpauseを追加する。1つのsentence内の句点では分割・追加しない。別の間を指定したい場合は明示的なpauseで上書きする。",
        "discourse_pause_note": "communicative_function・topic・discourse_groupを使って意味のまとまりを把握する。同じまとまり内部の間は同じような長さにし、切り替わりでは少し長めの間をとる。既定の0.4秒は一律の指定ではない。TTS後は音声を分割せず、sentence間のpauseを変更して後続動作の時刻も調整する。",
        "discourse_boundaries": discourse_boundaries(plot),
        "post_robot_speech_listening_delay_sec": POST_ROBOT_SPEECH_LISTENING_DELAY_SEC,
        "post_robot_speech_listening_note": "ロボの音声再生完了後、システムがこの秒数だけ待ってから次の自分発話の認識へ進む。追加待ちとは別の誤検出防止用待機であり、末尾pauseとして生成しない。",
        "speech_motion_alignment": {
            "anchor": "対象sentenceのidと発話テキスト中の語句を特定し、その語句が発せられる区間に動作を合わせる。先行音声とpauseの時間も含める。",
            "anticipation_and_hold": "表情・首の向きは対象語句の少し前から開始し、語句の後にも保持する。前倒し・余韻の時間は要望と動作から判断し、開始は0秒より前にしない。視線は固定できず、視線逸らしの時刻はその明確な目的に合わせる。",
            "record": "behavior.reasonとchangesに対象segment・語句・推定区間・前倒し・余韻の秒数を残す。",
            "limitation": "音声全体の長さは実測済みだが、単語別時刻は未取得のため語句の位置は推定。nodの動作時間・回数は対応表が決める。",
        },
    }
