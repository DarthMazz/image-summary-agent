"""Bedrock クライアント抽象化のテスト。

根拠: docs/spec.md のみ(§2, §4, §4.1, E-8, E-9, AC-11, AC-12, AC-14)。

- §2: 注入されるモデル呼び出し関数のシグネチャは ``(bytes, str) -> str``。
  第 1 引数は画像バイト列、第 2 引数は media_type、戻り値はモデルの生テキスト。
- §4 / E-8 / AC-11: boto3 が例外を送出した場合は ``BEDROCK_ERROR``
  (``BedrockInvocationError``)。アプリケーション層では再試行しない(§4.1)。
- §4: レスポンスから先頭のテキストブロックを取り出せない場合も ``BEDROCK_ERROR``。
- AC-12: AWS 認証情報なしで実行できる。boto3 の実呼び出しはすべてモックする。
  (converse のレスポンス構造・例外クラス参照のための botocore import は可)
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from boto3.exceptions import Boto3Error
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    MissingDependencyException,
    ProfileNotFound,
)
from botocore.parsers import ResponseParserError

from image_summary_agent.bedrock import make_bedrock_invoker
from image_summary_agent.config import Config
from image_summary_agent.errors import BedrockInvocationError


@pytest.fixture(autouse=True)
def _no_aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-12: すべてのテストが AWS 認証情報なしで実行できることを保証する。"""
    for var in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
        "AWS_SHARED_CREDENTIALS_FILE",
    ):
        monkeypatch.delenv(var, raising=False)


CONFIG = Config(region="ap-northeast-1", model_id="jp.amazon.nova-2-lite-v1:0")


def _success_response(text: str) -> dict[str, Any]:
    """Converse API の成功レスポンス構造(先頭がテキストブロック)。"""
    return {"output": {"message": {"content": [{"text": text}]}}}


def _make_invoker(client: MagicMock):
    """boto3.client をモックした状態で ModelInvoker を作る(AC-12)。"""
    with patch("image_summary_agent.bedrock.boto3.client", return_value=client):
        return make_bedrock_invoker(CONFIG)


def _client_error() -> ClientError:
    return ClientError(
        {
            "Error": {
                "Code": "ThrottlingException",
                "Message": "Rate exceeded",
            }
        },
        "Converse",
    )


# ---------------------------------------------------------------------------
# §2: シグネチャ (bytes, str) -> str / 正常系
# ---------------------------------------------------------------------------


class TestModelInvokerSignature:
    def test_returns_raw_text_on_success(self) -> None:
        """§2: (bytes, str) を受け取り、モデルの生テキスト(str)を返す。"""
        client = MagicMock()
        raw_text = '{"summary": "テスト", "text": "", "tags": ["a", "b", "c"]}'
        client.converse.return_value = _success_response(raw_text)
        invoke = _make_invoker(client)

        result = invoke(b"\x89PNG-bytes", "image/png")

        assert isinstance(result, str)
        assert result == raw_text

    def test_returns_raw_text_for_jpeg_media_type(self) -> None:
        """§2 / §3.2: media_type=image/jpeg でも呼び出せて生テキストが返る。"""
        client = MagicMock()
        client.converse.return_value = _success_response("生テキスト")
        invoke = _make_invoker(client)

        result = invoke(b"\xff\xd8jpeg-bytes", "image/jpeg")

        assert result == "生テキスト"


# ---------------------------------------------------------------------------
# §4 / E-8 / AC-11: boto3 例外 → BEDROCK_ERROR、再試行なし
# ---------------------------------------------------------------------------


class TestBedrockInvocationFailure:
    def test_client_error_raises_bedrock_error(self) -> None:
        """E-8 / AC-11: ClientError は BEDROCK_ERROR になる。"""
        client = MagicMock()
        client.converse.side_effect = _client_error()
        invoke = _make_invoker(client)

        with pytest.raises(BedrockInvocationError) as excinfo:
            invoke(b"data", "image/png")
        assert excinfo.value.code == "BEDROCK_ERROR"

    def test_botocore_error_raises_bedrock_error(self) -> None:
        """E-8 / AC-11: BotoCoreError(接続失敗等)も BEDROCK_ERROR になる。"""
        client = MagicMock()
        client.converse.side_effect = BotoCoreError()
        invoke = _make_invoker(client)

        with pytest.raises(BedrockInvocationError) as excinfo:
            invoke(b"data", "image/png")
        assert excinfo.value.code == "BEDROCK_ERROR"

    def test_no_application_level_retry_on_failure(self) -> None:
        """§4.1 / AC-11: アプリケーション層では再試行しない。

        boto3 が例外を送出したとき、converse はちょうど 1 回しか呼ばれない
        (boto3 既定の再試行にのみ委ねる)。
        """
        client = MagicMock()
        client.converse.side_effect = _client_error()
        invoke = _make_invoker(client)

        with pytest.raises(BedrockInvocationError):
            invoke(b"data", "image/png")
        assert client.converse.call_count == 1

    def test_no_retry_on_success_either(self) -> None:
        """§4.1: 成功時も converse の呼び出しは 1 回だけ。"""
        client = MagicMock()
        client.converse.return_value = _success_response("ok")
        invoke = _make_invoker(client)

        invoke(b"data", "image/png")
        assert client.converse.call_count == 1


# ---------------------------------------------------------------------------
# §4: 先頭のテキストブロックを取り出せないレスポンス → BEDROCK_ERROR
# ---------------------------------------------------------------------------


class TestMalformedResponse:
    @pytest.mark.parametrize(
        ("response", "case"),
        [
            ({}, "output キー欠落"),
            ({"output": {}}, "message キー欠落"),
            ({"output": {"message": {}}}, "content キー欠落"),
            ({"output": {"message": {"content": []}}}, "content が空リスト"),
            (
                {
                    "output": {
                        "message": {
                            "content": [
                                {"image": {"format": "png"}},
                                {"text": "後続にテキスト"},
                            ]
                        }
                    }
                },
                "先頭ブロックがテキストでない",
            ),
        ],
        ids=[
            "missing_output",
            "missing_message",
            "missing_content",
            "empty_content",
            "text_block_not_first",
        ],
    )
    def test_unextractable_text_block_raises_bedrock_error(
        self, response: dict[str, Any], case: str
    ) -> None:
        """§4: 先頭のテキストブロックを取り出せない場合は BEDROCK_ERROR。"""
        client = MagicMock()
        client.converse.return_value = response
        invoke = _make_invoker(client)

        with pytest.raises(BedrockInvocationError) as excinfo:
            invoke(b"data", "image/png")
        assert excinfo.value.code == "BEDROCK_ERROR", case


# ---------------------------------------------------------------------------
# §4 / E-9 / AC-14: クライアント生成時の例外 → BEDROCK_ERROR
# (境界層の出力は test_cli.py / test_app.py で確認する)
# ---------------------------------------------------------------------------


class TestClientCreationFailure:
    @pytest.mark.parametrize(
        "exc",
        [
            MissingDependencyException(msg="botocore[crt] が必要"),
            ProfileNotFound(profile="no-such-profile"),
            Boto3Error("boto3 失敗"),
            ValueError("Invalid endpoint"),
            RuntimeError("想定外の失敗"),
        ],
        ids=lambda exc: type(exc).__name__,
    )
    def test_client_creation_error_raises_bedrock_error(self, exc: Exception) -> None:
        """§4 / E-9: 生成時の例外は型によらず BedrockInvocationError になる。"""
        with patch("image_summary_agent.bedrock.boto3.client", side_effect=exc):
            with pytest.raises(BedrockInvocationError) as excinfo:
                # 失敗を生成時・呼び出し時のどちらで通知するかは仕様の対象外
                make_bedrock_invoker(CONFIG)(b"data", "image/png")
        assert excinfo.value.code == "BEDROCK_ERROR"


# ---------------------------------------------------------------------------
# §4 / E-8 / AC-11: 呼び出し時の例外は型を限定せず BEDROCK_ERROR、再試行なし
# ---------------------------------------------------------------------------


class TestInvocationFailureOfOtherTypes:
    @pytest.mark.parametrize(
        "exc",
        [
            ResponseParserError("応答を解析できない"),
            json.JSONDecodeError("Expecting value", "", 0),
            TypeError("想定外の型"),
        ],
        ids=lambda exc: type(exc).__name__,
    )
    def test_e8_ac11_other_exception_is_bedrock_error_without_retry(
        self, exc: Exception
    ) -> None:
        """E-8 / AC-11: BotoCoreError / ClientError 以外も BEDROCK_ERROR、呼び出しは 1 回。"""
        assert not isinstance(exc, (BotoCoreError, ClientError))
        client = MagicMock()
        client.converse.side_effect = exc
        invoke = _make_invoker(client)

        with pytest.raises(BedrockInvocationError) as excinfo:
            invoke(b"data", "image/png")
        assert excinfo.value.code == "BEDROCK_ERROR"
        assert client.converse.call_count == 1
