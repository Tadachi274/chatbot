CONTEXT_FIELDS = (
    ("person", "Person（人物）"),
    ("state", "State（状態）"),
    ("situation", "Situation（状況）"),
    ("task", "Task（タスク）"),
    ("relationship", "Relationship（望む関係性）"),
)


def normalize_context(context):
    if context is None:
        context = {}
    if not isinstance(context, dict):
        raise ValueError("対話の背景情報はobjectで指定してください")
    result = {}
    for key, label in CONTEXT_FIELDS:
        value = context.get(key)
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise ValueError(f"{label}は文字列で指定してください")
        result[key] = value.strip()
    return result


def context_display(context):
    context = normalize_context(context)
    return "\n".join(f"{label}: {context[key] or '未指定'}" for key, label in CONTEXT_FIELDS)


class InteractionContextState:
    """Retain saved background without exposing participant-facing edit fields."""

    def __init__(self, context=None):
        self.set_context(context)

    def set_context(self, context):
        self.context = normalize_context(context)

    def get_context(self):
        return dict(self.context)
