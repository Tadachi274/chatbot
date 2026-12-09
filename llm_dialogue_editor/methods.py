"""Experimental method identity shared by UI, generation and storage."""

METHODS = {"naive": "ナイーブ", "proposed": "提案手法", "free": "比較"}
METHOD_LABELS = {"naive": "ナイーブ手法", "proposed": "提案手法", "free": "比較手法"}


def validate_method(method):
    if method not in METHODS:
        raise ValueError(f"未知の方式です: {method}")
    return method
