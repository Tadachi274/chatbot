import hashlib
from pathlib import Path


GUIDELINES_PATH = Path(__file__).resolve().parent / "markdown" / "LANGUAGE_GENERATION_GUIDELINES.md"


def load_language_guidelines(path=GUIDELINES_PATH):
    content = path.read_text(encoding="utf-8")
    if not content.strip():
        raise ValueError("言葉生成用ガイドラインが空です")
    return {"text": content, "file": path.name,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()}


def language_guidelines_prompt(reference):
    return """
利用者が人間・AIの会話の分析から作成した言葉生成ガイドライン（全文）:
以下を会話内容・情報量・自然な流れを判断する品質基準として参照し、出力前に最終チェックを行ってください。
明示された参加者の要望・限定・禁止、指定されたロボットの能力・場面設定、JSON出力形式とラリー数は維持してください。
ガイドラインは一律の温かさや長さを強制するものではなく、利用者が気遣いを望まない場合などは明示的な好みを優先してください。
家事を引き受ける例は、現在のロボット設定で許される能力の範囲だけで使ってください。例文にある天気・場所・家族の状況は今回の事実ではありません。
NG例・OK例は意図を説明する例であり、台詞や会話の展開をそのままコピーしたり、例文のターン数を今回の指定数に置き換えたりしないでください。

--- ガイドライン本文 ---
""".strip() + "\n" + reference["text"] + "\n--- ガイドライン本文ここまで ---"


def guidelines_metadata(reference):
    return {key: reference[key] for key in ("file", "sha256")}
