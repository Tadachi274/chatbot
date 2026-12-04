"""Check OpenAI access without starting the editor or connecting to the robot."""

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .config import OPENAI_MODEL_DEFAULT, OPENAI_MODEL_ENV
from .openai_http import CHAT_COMPLETIONS_URL, describe_connection_error, describe_http_error


def main(argv=None):
    parser = argparse.ArgumentParser(description="OpenAI API の疎通を確認します。既定では文章生成しません。")
    parser.add_argument("--model", default=os.environ.get(OPENAI_MODEL_ENV, OPENAI_MODEL_DEFAULT))
    parser.add_argument("--generate", action="store_true", help="同じ Chat Completions に短い生成を1回送る（課金対象）")
    args = parser.parse_args(argv)
    key = os.environ.get("OPENAI_API_KEY")
    if not key or not key.strip():
        print("OPENAI_API_KEY がこのプロセスに設定されていません。", file=sys.stderr)
        return 1
    if any(char.isspace() for char in key):
        print("OPENAI_API_KEY に空白や改行が含まれています。", file=sys.stderr)
        return 1

    headers = {"Authorization": f"Bearer {key}"}
    if args.generate:
        headers["Content-Type"] = "application/json"
        data = json.dumps({
            "model": args.model, "messages": [{"role": "user", "content": 'Return only {"ok":true}.'}],
            "response_format": {"type": "json_object"}, "max_completion_tokens": 64,
        }).encode("utf-8")
        request = Request(CHAT_COMPLETIONS_URL, headers=headers, data=data, method="POST")
    else:
        request = Request("https://api.openai.com/v1/models/" + quote(args.model, safe=""), headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            status = response.status
            print(f"HTTP {status} OK", file=sys.stderr)
    except HTTPError as exc:
        with exc:
            print(f"HTTP {exc.code} {exc.reason}", file=sys.stderr)
            print(describe_http_error(exc), file=sys.stderr)
        return 1
    except (URLError, TimeoutError, OSError) as exc:
        print(f"接続エラー: {exc}", file=sys.stderr)
        print(describe_connection_error(exc), file=sys.stderr)
        return 1
    if args.generate:
        print(f"生成リクエスト成功: HTTP {status}（アプリの長い入力や応答の解析までは未確認）")
    else:
        print(f"モデル情報の取得成功: HTTP {status}（生成・残高は未確認）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
