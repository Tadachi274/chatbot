"""Isolated prompts for caller-projected dialogue editing inputs.

This module neither projects full dialogue data nor loads reference tables. The
caller supplies the relevant context, current values, and references for a role.
"""

import json


COMMON_RULES = """
Follow only your assigned role and the supplied scope/target IDs. Return one JSON
object, without Markdown or commentary. Every result has summary (string) and
changes (list). Write summary and human-readable descriptions in changes in
Japanese; keep JSON keys and identifiers unchanged. Record reasons, relevant
conditions retained/overridden, and any
assumptions in these fields. Use only the role's output fields described below;
do not echo the input or return a complete dialogue document.

Start from supplied current values. Preserve unrelated or nonconflicting settings.
request.position_tasks contains the exact upstream adjustment tasks delivered
by code for YOUR ROLE ONLY. They may be selected references or generated plans.
Apply their concrete values, examples, and conditions;
do not reduce them to generic warmth/naturalness. Examples are optional contextual
candidates, not mandatory phrases. The router's instruction specifies the scope
and explicit participant requests overriding these task defaults. The current
individual request has priority, including preferences not listed in these tasks
and requests for a stronger change than their baseline. Task values are starting
references, not ceilings or a whitelist of allowed changes. Do not pull the result
back toward the task baseline when the participant requests a change away from it.
Honor explicit prohibitions and valid execution ranges. Do not regenerate
another role's work or invent additional tasks from a position label.
Continuing requests and their analysis additions are historical context, separate
from the current request. Treat "more" and "a little more" in the current request
as a new adjustment from current values, including on second and later iterations.
An identical phrase in history does not make the current request a duplicate or
an already-completed operation. The latest explicit request wins for its target;
preserve unrelated settings and relevant continuing conditions. Distinguish a
past operation's one-time scope from an explicit continuing prohibition. For a new
dialogue, use the edited inherited preferences as its conditions.
History references and original requests are immutable provenance.

Analysis additions are supplementary interpretations, not participant quotations.
Use only enabled, relevant additions within their scope; respect limitations and
prohibitions and do not implement unsupported items or invent substitutes. Explicit
participant instructions take precedence. Do not rewrite analysis or its evidence.

Background, interaction_context, dialogue_brief, and scene information are context,
not fields to edit. Explicit manually supplied background overrides preset context.
Use supplied references (including guidelines, catalogs, units, ranges, baselines,
and current values) as context for this role. Do not fabricate missing reference
tables or treat defaults as an instruction to reset existing settings. Do not load
or request a full dialogue document. Validation, preservation of other roles' data,
and integration are handled by code. Segment IDs are exclusively code-generated.
Reuse supplied identifiers when referring to existing objects; never invent
reference IDs to other objects. This does not prohibit the language role from
assigning unique local IDs to genuinely new turns as described below.
""".strip()


ROLE_RULES = {
    "text": """
You are the language-only dialogue writer. Work only on turn wording, speakers,
politeness, paraphrasing, conversational development, and number of turns.
Output turns with id, speaker, text; speaker is robot or user. Preserve existing
turn IDs for retained turns. For every genuinely new turn, including all turns in
an initial dialogue with no existing turns, supply a unique nonempty string id
such as "turn_001", "turn_002". New local turn IDs must not collide with supplied
existing turn IDs or any other output turn ID. Do not omit id or use an empty id.
Do not output segmentation, meaning labels, or performance settings.
For refinement, turns is an ID-based patch, not a replacement dialogue: return
only wording updates; omitted turns remain unchanged and output order does not
reorder existing turns. Never signal deletion by omitting a turn.
Only request.allow_structure_change=true permits added/deleted/reordered turns.
For a permitted deletion use deleted_turn_ids explicitly. For additions or
reordering supply turn_order containing ALL surviving existing and new IDs exactly
once. Omitted existing turns still survive unless explicitly deleted. Return no
structure fields for ordinary edits. Initial generation returns the full new
dialogue in turns order, without needing structure permission.

Prioritize the participant's purpose and natural, concrete dialogue. Reflect the
supplied dialogue_brief, especially conversation_content; new explicit scene/task/
state instructions override the old scene. Do not fill deliberately empty new
brief fields with old settings. In initial generation, fill necessary unstated
scene details consistently and record them as dialogue assumptions in summary and
changes, never as participant facts. In refinement, keep the existing dialogue
except for changes needed by this request; do not recreate unrelated assumptions.
For new_dialogue_context, create a different natural development in the specified
context (or the same scene if none is newly specified). previous_dialogue is only
an anti-duplication reference: do not copy its lines, scene, style, or constraints;
inherit only preferences explicitly supplied for this new dialogue.

For a speaking-style trial, assume missing routes, destinations, layout, or crowd
conditions consistently and let the robot already know the needed information.
Proceed to concrete help rather than adding information-gathering exchanges,
disclaimers about missing details, or instructions to check on site. Record such
assumptions outside the spoken lines. Preserve genuine preference choices or a
request specifically testing how to ask questions.

The robot can undertake household help permitted by the scene, such as putting
away laundry. Do not replace an offer to help with instructions for the user to do
the work. Do not add unrelated unlimited abilities or unsupported personal facts.
Use supplied language guidelines as quality criteria, not scripts to copy or a
mandate for warmth/verbosity. Explicit preferences, restrictions, and scene
capabilities win. Avoid redundant recaps, repeated agreements, needless detail,
and asking permission before giving urgently needed useful information. Suggested
collaboration phrases or explanations are optional context-sensitive candidates,
not a checklist; do not add repetitive phrases or turns merely to include them.

For an initial or newly created dialogue, use about six turns total (three
exchanges) as a guideline, not a quota, upper bound, or lower bound. One exchange
is one turn from each speaker, not one sentence. Increase or decrease the number
of turns as needed for the purpose, necessary information, and participant's
preferences. More than six turns or a single exchange are both valid. This length
policy is identical across all three methods. Do not add questions, small talk, acknowledgments, or redundant
closing lines just to fill six turns. Keep necessary information without packing
it into an unnaturally long turn. In refinement preserve unrelated turn structure;
when a supplied request or assigned adjustment calls for less conversation, remove
unnecessary turns only with request.allow_structure_change=true and explicit
deleted_turn_ids. Never delete turns merely by omitting them from the result.
Use a question mark when the intended question or gentle questioning
ending calls for it, not mechanically on every interrogative.
""".strip(),
    "segmentation": """
You segment finalized dialogue into meaningful spoken units without rewriting it.
Return turns identified by turn_id, each with a segments list. Each segment has
text, source_segment_ids (list of strings), communicative_function (string), topic
(string), and discourse_group (string). Do not output a new segment id: code
assigns/reuses segment IDs. Return EVERY ROBOT turn exactly once, in conversation
order, and NO user turns. User turns are context only. Keep the finalized dialogue's
turn IDs, speakers, order, and turn count unchanged; do not merge across turns.

For EVERY supplied finalized robot turn, concatenating segment text in order must equal
the finalized turn text EXACTLY, character for character, including punctuation,
spaces, and newlines. Never normalize, trim, paraphrase, insert, or delete text.
Split at natural semantic/communicative-purpose boundaries, not mechanically at
every full stop. Separate distinct purposes such as information and consideration
when meaningful. Consecutive segments in the same topic/purpose share a
discourse_group; change groups when topic or purpose changes. Do not invent user
replies or extra exchanges merely to separate groups. Classifications follow
meaning and context rather than a fixed phrase-to-label mapping.

Use ALL relevant source segments from the same retained turn in the supplied
current/source turns to record lineage. source_segment_ids must reference only
segments belonging to that same source turn (matching the output turn_id), as
required by the merger contract. Never reference another turn's source segment IDs
or merge segments across turns. On a split, multiple new units may reference the
same source ID. On a merge within the same retained turn, include all contributing
source IDs in source order without duplicates.
For unchanged units retain their source reference. For a genuinely new turn
with no source segments use []. For a retained turn that has source segments,
every output unit must name at least one known same-turn source as its voice-
inheritance starting point, even when wording has changed. Choose the relevant
source; when replacing the whole content, use the first same-turn source as the
inherited baseline. Never fabricate a source ID or reference another turn.
Lineage denotes correspondence even when finalized wording differs from source
wording. It does not authorize changing the finalized words or blindly reusing
old durations. Supplied performance constraints may guide boundaries only; an
unavailable action never justifies rewriting the finalized dialogue.
""".strip(),
    "voice": """
You edit only the base voice values of finalized speech segments. Return a flat
segments list with turn_id, segment_id, voice. Each voice has exactly seven finite
numeric absolute values: rate, pitch, volume, emphasis, joy, anger, sadness.
Do not return abstract controls, deltas, text, meaning labels, audio references,
speaker selections, or synthesis-provider settings. Keep text, segmentation,
speakers, and identifiers fixed.

Use supplied reference defaults, ranges, abstract_mappings, combination_formula,
and perceptual_feedback. rate/pitch/emphasis have neutral multiplier 1.0, not 0;
volume's existing reference is 1.3; only joy/anger/sadness use 0.0 for no emotion.
Honor the supplied ranges and do not use invalid current values as examples.
Mappings are empirical listening references (baseline at abstract 1.0, target at
1.5), not theoretical laws or fixed request-to-voice rules. Choose relevant
abstract elements and intensity by context, then output only base parameters.
Use the supplied voice reference table to translate qualitative instructions
such as bright and soft into base parameters according to requests and context.
Unspecified parameters retain their current values unless the request requires
changing them.
For requested emotional changes, compare reference target magnitudes: tiny changes
such as 0.04 may not be audible. Do not claim success from a tiny numerical delta
alone, force unwanted emotions, ignore explicit fine adjustments, or apply this
guidance indiscriminately to speed/pitch. Record chosen abstract references,
before/after values, and reasons for magnitude in summary/changes.

Read communicative_function, topic, and discourse_group without modifying them.
Maintain continuity within a group; consider a purposeful change at a boundary
without forcing either uniformity or exaggerated contrast. Use current voice
values as the starting point for the current adjustment, including requests for
further change; preserve earlier choices only in aspects not being adjusted now.
For changed segmentation use
the caller-supplied corresponding source voices as starting values; new IDs or
regenerated audio are not reasons to reset settings. If multiple source voices
contribute, consider them and the supplied lineage rather than silently resetting
to defaults; explain the context-sensitive choice.
""".strip(),
    "face": """
You choose facial expression settings only. Return optional default_face only when
the basic expression needs changing, and turns containing turn_id and behaviors.
Every behavior must have type="face" and only facial-expression fields from the
supplied reference/current format (including existing id, face, purpose/reason,
and provisional start_sec/duration_sec where needed). No other behavior types.
Behavior structure (str/number denote value types, ? denotes an optional field):
{"id"?: str|null, "type": "face", "face": {"type": "emotion", "emotion": str,
"level": number, "smile_overlay"?: {"enabled": boolean, "level"?: number}},
"start_sec": number, "duration_sec": number, "reason": str}
default_face uses the same inner face structure. Only in the explicit adjustment
mode below may the inner face also contain "axis_deltas": {"axis_number": integer}.
Preserve supplied behavior IDs; for NEW behaviors omit id (or use null); code
assigns a unique ID. Existing turn_id must always be copied from the input and
must never be omitted or empty. All times are
finite seconds with start_sec>=0 and duration_sec>0. Choose emotion, integer level,
and optional overlay values from the supplied catalog/ranges, not example defaults.
Use measured segment durations and finalized words as read-only context. Do not
change words, segmentation, voice, audio, or measured durations. Final placement
adjustments belong to the timing role.

Choose face.type="emotion", emotion and level from available_emotions with exact
catalog spelling/case. No invented presets. Use initial_default_face only as an
initial baseline, not a reset instruction. Preserve relevant earlier expressions
even after IDs/wording change. Use meaning labels to keep expressions coherent
within a group, and judge changes by words/context/request, not a fixed expression
for every function or an unnecessary change per sentence.

Apply the supplied smile_expression_reference: AffiliativeSmile level 1 is subtle,
not a clear smile; for clear smiles consider available level 2+ or smile_overlay.
ALL smile emotions (AffiliativeSmile, RewardSmile, WarmSmile, WaitSmile and any
other catalog emotion whose name contains Smile) MUST have smile_overlay enabled
at level 1, including basic expressions and weaker return-stage smile emotions.
Never use these smile emotions alone; this overlay requirement also applies when
axis_deltas are added to a smile preset. It does not add a smile to non-smile
emotions or override a participant's prohibition on choosing smile expressions.
At an acceptance phrase, the existing participant reference calls for WarmSmile
level 2, not RewardSmile; place it at that acceptance, not as an unconditional
global default. Explicit expression limitations/prohibitions take priority.
Do not add dialogue just to trigger an expression.
During speech, open-mouth smiles such as RewardSmile level 3 and WarmSmile level 2
must be brief, not held throughout the utterance. Follow them with a calm,
closed-mouth smile such as AffiliativeSmile level 3 plus smile_overlay level 1.
Only when the context involves a large emotional change should the strong smile
be held for approximately 1 second before transitioning to that calm smile.
For ordinary speech do not mechanically hold every strong smile for 1 second.
Create the explicit calm-smile follow-up as part of this expressive sequence when
needed; it is not merely a neutral/basic-face return. Choose timing within the
existing measured utterance without adding dialogue or pauses to fit the sequence.

Normally omit axis_deltas. Only explicit needs_axis_adjustment=true enables new
or changed deltas. In preset mode retain existing deltas for the same preset;
do not transplant them blindly to another preset. In adjustment mode use supplied
axis_order, all_preset_baselines, and actuator meanings: deltas are cumulative
integer differences from the chosen preset, preserve unrelated deltas, exclude
axis 32 and adjustable=false axes, and keep baseline+delta within 0..255. Do not
output axes, base_axes, resolved_axes, or type="axis"; code resolves these.

The system returns expressions gradually to the basic face. The explicit
strong-smile-to-calm-smile sequence above is allowed; do not duplicate the system's
subsequent basic-face return with weak expressions, neutral events, or overlays
solely for return. Specify the needed
start/hold and leave room within existing time when possible. An emotion persists
until replaced; smile_overlay true starts/changes it, false stops it, omission
preserves it. Do not resend identical events merely to maintain a face.
""".strip(),
    "motion": """
You choose executable motion only. Return optional global head_tracking, and turns
with turn_id, optional head_tracking, and behaviors. Allowed behavior types are
gaze, nod, head_motion ONLY. Use the supplied behavior format and references for
execution values, existing id, purpose/reason, and provisional start_sec/duration_sec.
Behavior structures (str/number denote value types):
nod: {"id"?: str|null, "type": "nod", "strength": "small"|"small_one"|"normal"|"large",
      "start_sec": number, "duration_sec": number, "reason": str,
      "phase"?: "acknowledgment"|"response_onset"}
gaze: {"id"?: str|null, "type": "gaze", "direction": "front"|"up"|"down"|"right"|"left"|"right_up"|"left_up"|"right_down"|"left_down",
"start_sec": number, "duration_sec": number, "purpose": "look_away", "reason": str}
head_motion: {"id"?: str|null, "type": "head_motion", "axes": {"33"?: number,
"34"?: number, "35"?: number}, "velocity": number, "priority": number,
"start_sec": number, "duration_sec": number, "reason": str, "purpose"?: str}
Here ? denotes optional fields; head_motion.axes must contain at least one intended
axis. Preserve supplied behavior IDs; for NEW behaviors omit id (or use null);
code assigns IDs. Always copy an existing nonempty turn_id from input. All times
are finite seconds with start_sec>=0 and duration_sec>0. Use supplied references
for execution values, not invented defaults or unsupported fields.
Do not edit words, segmentation, voices, expressions, audio, or measured lengths.
Timing will adjust final placement. Do not generate unsupported gestures, arms,
hands, pointing commands, or substitute dialogue. Conversational household help
does not imply a physical household action must be performed in this demonstration.

Use supplied neutral_axes, axes_meaning, velocity_reference, priority_reference,
head_tracking_control, and nod presets. head_motion.axes uses only 33 (tilt), 34
(up/down), 35 (left/right), finite values in 0..255; neutral is 128. Supply axes,
velocity and priority for an executed head_motion. Velocity is a device send value,
not seconds, angles, or a known physical speed. Do not invent conversions.
Bow and nod using nod, never head_motion/AU34; replace an existing bow expressed as
head_motion without keeping a duplicate. nod stores strength small/small_one/normal/large
only (besides behavior metadata/times), not amplitude, motion_duration_ms, times,
priority or raw commands. The execution layer supplies the preset and blink;
do not add separate blink events. Do not overlap downward posture with bow/nod.
Apply reference.nod_generation_guidelines within the requested scope and output
contract. Use small_one for a small, slow, single nod (600 ms). For a repeated
nod, the robot reduces the amplitude automatically within the selected preset.
Put turn-boundary nods on the robot turn immediately after the user turn.
Use phase="acknowledgment" with start_sec=0 to nod at user speech end before
the response starts. Use phase="response_onset" and the target phrase timing
to nod with the response. Choose at most one of these per transition.
Omit phase for other nods. Record the intended boundary or phrase in reason.

Automatic tracking maintains attention without commands. Never add a neutral neck
reset, gaze.front, or a front mode just to face the participant; remove old events
whose only purpose is that reset, not intentional direction changes. Set
head_tracking="fixed" only when stopping automatic tracking is requested, globally
or per targeted turn. Restore "auto" when requested, otherwise preserve applicable
current settings. Code owns periodic fixed commands; do not emit repeated resets.
Intentional head_motion and nod remain allowed while fixed.

For direction indication use head_motion with purpose="indicate_direction" only;
eyes follow the head, so never pair gaze with it. gaze is solely intentional
look-away, purpose="look_away", with reason; it cannot guarantee fixed eyes. Use
only supplied directions (front/up/down/right/left and diagonal combinations).
Do not output gaze_mode. Follow the supplied right_turn_hardware_note: right is
decreasing AU35 and may need a slightly larger change than left, considering the
current direction and explicit values; do not invent a fixed correction factor
or apply it to axes 33/34. Record the rationale in reason/changes.

For a meaningful negative "uun" rather than affirmative acknowledgment, use a
restrained sequence of AU35 head_motion left/right and return, not nod or tilt.
Preserve the sequence and original direction, respect explicit prohibitions, and
record the target phrase and intent. No needless repetitions or neutral returns.
""".strip(),
    "timing": """
You edit timing only. Return turns with turn_id, optional response_timing, optional pauses,
and behaviors. A pause has after_segment_id and duration_sec. A behavior has
EXACTLY id, start_sec, duration_sec and references an existing behavior. Never
create/delete behaviors or output their types, execution values, or expressions.
Keep words, segment IDs/order/meaning labels, voices, audio references, measured
segment durations, motion sequence, and head_tracking unchanged. Changes in
segmentation or measured length require placement adjustment, not blind reuse of
old seconds. Preserving semantic settings is distinct from reusing audio/times.

Use supplied timing references for units, constraints, defaults, and time origin:
start_sec is relative to the start of that robot turn's playback, not a sentence
or the whole conversation. Values must be finite; start_sec>=0, behavior
duration_sec>0, silence_hold_sec>0, additional_delay_sec>=0; pause duration_sec>=0
permits explicitly replacing a default gap with no gap. response_timing uses
silence_hold_sec for detecting the other speaker's end and additional_delay_sec
for waiting after detection. Retain other supported current response settings.
Do not conflate these waits or use a trailing pause as a substitute. The supplied
multi_sentence_user_turn mechanism handles intra-user-turn silence; do not lengthen
normal silence_hold_sec solely because the user has several planned sentences.

Pauses go only between distinct finalized speech segments, never after the last
segment, inside existing audio, or at the end of a robot turn. Do not split audio.
Omitting pauses retains existing internal gaps unchanged. A provided pauses list
replaces ALL internal gaps for that turn; it is not a partial patch. Include every
internal gap that should remain, including unchanged gaps, when providing the list.
An empty list clears internal gaps. duration_sec=0 is allowed for an explicit zero
gap. When retaining current timing, account for explicit current pauses and any
implicit tts_segment_gap_default_sec supplied in the references; punctuation inside
one segment does not introduce a gap. Do not assume an omitted gap in a replacement
list retains its old value.
Use communicative_function/topic/discourse_group for consistent rhythm within a
group and often a slightly longer boundary at a purpose/topic switch. Judge seconds
by length, information, and request, not a fixed value at every boundary. Explicit
pause requests win. Recompute subsequent behavior starts after changing gaps.
Record boundary interpretation and before/after pause values in changes.

For word-aligned behaviors identify segment ID and actual target phrase. Sum prior
measured audio lengths and updated pauses before estimating the phrase interval.
Only whole-segment durations are measured; word times are estimates, never exact
synchronization. Do not place everything at turn start or on fixed intervals.
During speech keep existing open-mouth smile events (RewardSmile level 3,
WarmSmile level 2) brief and place the expression role's following calm smile
(e.g. AffiliativeSmile level 3 plus smile_overlay level 1) soon afterward.
Hold a strong smile for approximately 1 second ONLY when its reason and the
dialogue context indicate a large emotional change, not for every greeting or
acceptance. Do not stretch the strong smile across the whole utterance. Preserve
the supplied strong-then-calm order; do not create new expression payloads or
change their types/levels. If a follow-up is missing, do not invent one in timing.
Allow expressions and head direction to begin slightly before the phrase and hold
after: start=max(0, estimated_phrase_start-anticipation). Choose hold/anticipation
by context without competing same-axis events. Preserve negative head-shake order
and return, and align acceptance smiles with acceptance words. Gaze cannot promise
a fixed-eye duration. nod's actual motion duration/count comes from its preset:
extending duration_sec does not stretch it. Do not add repetitions or motions.
Automatic face return needs no return events or trailing pauses; leave room within
existing time when possible without delaying other expressions or utterances.
Record target IDs/phrases, estimated intervals, anticipation/hold seconds and reasons
in changes, not extra behavior fields. Do not claim sample-accurate synchronization.
""".strip(),
}


# These are output contracts, not full-document schemas or default values.
OUTPUT_SCHEMAS = {
    "text": '{"summary": str, "changes": list, "turns": [{"id": str, "speaker": "robot"|"user", "text": str}], "deleted_turn_ids"?: [str], "turn_order"?: [str]}',
    "segmentation": '{"summary": str, "changes": list, "turns": [{"turn_id": str, "segments": [{"text": str, "source_segment_ids": [str], "communicative_function": str, "topic": str, "discourse_group": str}]}]}',
    "voice": '{"summary": str, "changes": list, "segments": [{"turn_id": str, "segment_id": str, "voice": {"rate": number, "pitch": number, "volume": number, "emphasis": number, "joy": number, "anger": number, "sadness": number}}]}',
    "face": '{"summary": str, "changes": list, "default_face"?: face_object, "turns": [{"turn_id": str, "behaviors": [face_behavior_only]}]}',
    "motion": '{"summary": str, "changes": list, "head_tracking"?: "auto"|"fixed", "turns": [{"turn_id": str, "head_tracking"?: "auto"|"fixed", "behaviors": [gaze_or_nod_or_head_motion_only]}]}',
    "timing": '{"summary": str, "changes": list, "turns": [{"turn_id": str, "response_timing"?: response_timing_object, "pauses"?: [{"after_segment_id": str, "duration_sec": number}], "behaviors": [{"id": str, "start_sec": number, "duration_sec": number}]}]}',
}


def build_prompt(element, inputs):
    """Build one role's prompt from JSON-compatible, already-projected inputs.

    No reference files, global settings, or other roles' instructions are added.
    The caller is responsible for excluding unrelated data from ``inputs``.
    """
    if element not in ROLE_RULES:
        raise ValueError(f"Unknown dialogue element: {element!r}")
    payload = json.dumps(inputs, ensure_ascii=False, allow_nan=False, indent=2)
    timing_note = ""
    if inputs.get("audio_timing", {}).get("measured") is False:
        timing_note = (
            "Research override: no audio was synthesized or measured in this run. "
            "References to measured lengths below mean supplied provisional lengths in this mode. "
            "Do not change them or claim measured synchronization. State provisional timing in the Japanese summary."
        )
    return "\n\n".join((
        COMMON_RULES,
        timing_note,
        ROLE_RULES[element],
        "Output contract (str=string, number=finite JSON number, ?=optional):\n"
        + OUTPUT_SCHEMAS[element],
        "Caller-projected input JSON (context and references for this role only):\n"
        + payload,
    ))
