"""Bedrock Runtime `converse` API 呼び出し(design §2 / §3.3 / §3.4, spec §4 / §4.1)。

``make_bedrock_invoker`` が boto3 クライアントを生成し、要約コアに注入する
``ModelInvoker``(``(bytes, str) -> str``、spec §2)を返す。

boto3 の例外は ``BedrockInvocationError`` に変換する。アプリケーション層では
再試行せず、boto3 既定の再試行にのみ委ねる(spec §4.1, AC-11)。
"""

from __future__ import annotations

from typing import Callable

import boto3

from .config import Config
from .errors import BedrockInvocationError

ModelInvoker = Callable[[bytes, str], str]
"""(画像バイト列, media_type) -> モデルの生テキスト(design §3.1, spec §2)"""

# media_type → Converse API の画像 format(design §3.4)
MEDIA_TYPE_TO_FORMAT: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpeg",
}

SUMMARY_PROMPT: str = (
    "この画像を解析し、JSON オブジェクトのみを出力してください。"
    "JSON の前後に説明文を付けないでください。\n"
    "JSON は次の 3 つのフィールドを持つこと:\n"
    '- "summary": 画像の内容の要約。日本語で 2〜4 文とする\n'
    '- "text": 画像内から読み取れた文字列。読み取れる文字がなければ空文字 "" とする\n'
    '- "tags": 画像を表す日本語の短いキーワード。3〜7 個の配列とする'
)


def make_bedrock_invoker(config: Config) -> ModelInvoker:
    """Bedrock Runtime クライアントを生成し、``ModelInvoker`` を返す(design §3.4)。

    返されるクロージャは Converse API を呼び、レスポンスの
    ``output.message.content[0].text``(モデルの生テキスト)を返す。
    クライアント生成時(E-9)・呼び出し時(E-8)の例外は、型を問わずすべて
    ``BedrockInvocationError`` に変換する。
    レスポンスが構造不一致(キー欠落・空リスト・テキストブロック非先頭)で
    先頭のテキストブロックを取り出せない場合も ``BedrockInvocationError``
    とする(spec §4)。
    """
    try:
        client = boto3.client("bedrock-runtime", region_name=config.region)
    except Exception as exc:
        raise BedrockInvocationError(
            f"Bedrock クライアントの生成に失敗しました: {exc}"
        ) from exc

    def invoke(data: bytes, media_type: str) -> str:
        fmt = MEDIA_TYPE_TO_FORMAT[media_type]
        try:
            response = client.converse(
                modelId=config.model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"image": {"format": fmt, "source": {"bytes": data}}},
                            {"text": SUMMARY_PROMPT},
                        ],
                    }
                ],
            )
        except Exception as exc:
            raise BedrockInvocationError(
                f"Bedrock の呼び出しに失敗しました: {exc}"
            ) from exc
        try:
            return response["output"]["message"]["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise BedrockInvocationError(
                "Bedrock のレスポンスから先頭のテキストブロックを取り出せません: "
                f"{exc!r}"
            ) from exc

    return invoke
