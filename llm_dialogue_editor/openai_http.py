import json
import re
import socket
import ssl


CHAT_COMPLETIONS_URL = "https://api.openai.com/v1/chat/completions"


def describe_http_error(error):
    details = []
    try:
        data = json.loads(error.read(65536))
        fields = data.get("error", {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        fields = {}
    # Do not log the response message: authentication errors can echo credentials.
    for key in ("code", "type", "param"):
        value = fields.get(key) if isinstance(fields, dict) else None
        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.]{0,79}", value):
            details.append(f"{key}={value}")
    request_id = error.headers.get("x-request-id", "") if error.headers is not None else ""
    if re.fullmatch(r"req_[a-zA-Z0-9_-]{1,100}", request_id):
        details.append(f"request_id={request_id}")
    suffix = f" ({', '.join(details)})" if details else ""
    return f"OpenAI API が HTTP {error.code} を返しました{suffix}"


def describe_connection_error(error):
    reason = getattr(error, "reason", error)
    if isinstance(reason, TimeoutError):
        return "OpenAI API の通信がタイムアウトしました"
    if isinstance(reason, ssl.SSLError):
        return "OpenAI API の TLS 接続に失敗しました（証明書・プロキシを確認）"
    if isinstance(reason, socket.gaierror):
        return "OpenAI API の名前解決に失敗しました（DNS・ネットワークを確認）"
    return f"OpenAI API の通信に失敗しました（{type(reason).__name__}、ネットワーク・VPN・プロキシを確認）"
