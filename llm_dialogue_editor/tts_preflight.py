"""Check the Nikola gateway without generating or playing audio."""

import json
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen


TTS_CONNECTION_TIMEOUT_SEC = 3


def needs_nikola_connection(plot):
    settings = plot.get("runtime_defaults", {}).get("tts", {})
    return settings.get("engine", "aitalk") == "aitalk" or settings.get("playback_target", "robot") == "robot"


def nikola_health_url(play_url):
    parsed = urlsplit(play_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("ニコラ音声サーバーのURLが不正です")
    return urljoin(play_url, "health")


def check_nikola_connection(play_url):
    url = nikola_health_url(play_url)
    request = Request(url, headers={"Accept": "application/json"}, method="GET")
    with urlopen(request, timeout=TTS_CONNECTION_TIMEOUT_SEC) as response:
        body = response.read(65537)
    if len(body) > 65536:
        raise ValueError("接続確認の応答が大きすぎます")
    result = json.loads(body)
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ValueError("ニコラ音声サーバーから正常な応答を受信できませんでした")
    return url
