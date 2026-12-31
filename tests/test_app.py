"""HTTP エントリポイントのテスト(spec §3.2 / §3.3 / §3.4 / §3.5,
S-2 / S-6 / E-3 / E-5 / E-8 / E-9 / §4.2, AC-6 / AC-10 / AC-14)。

根拠は docs/spec.md のみ。テスト対象は ``image_summary_agent.app`` の
``invoke(payload)``(payload dict を受け取り、成功時は結果 dict、失敗時は
エラー JSON dict を返す)。

モデル呼び出しは実 AWS を使わず、app が内部で使う invoker 生成部
(``image_summary_agent.app.make_bedrock_invoker``)を monkeypatch で
スタブに差し替える(AC-12: AWS 認証情報なしで実行可能)。app.py は
``from .bedrock import make_bedrock_invoker`` で名前を取り込むため、patch 先は
app モジュール名前空間側の参照。CLI の差し替え(test_cli.py)と同じ作法。

エラーの判別は ``code`` フィールドで行い、``message`` 文言には依存しない
(spec §4 補足)。

TestClientCreationFailure(E-9)と TestConverseFailure(E-8)は実際の生成部を通し、
boto3 のクライアント生成または converse だけを失敗させる。
"""

from __future__ import annotations

import base64
import json
import os
from unittest.mock import MagicMock

import boto3
import pytest
from boto3.exceptions import Boto3Error
from botocore.exceptions import (
    BotoCoreError,
    MissingDependencyException,
    ProfileNotFound,
)
from botocore.parsers import ResponseParserError

from image_summary_agent.app import invoke
from image_summary_agent.bedrock import make_bedrock_invoker
from image_summary_agent.cli import main as cli_main
from image_summary_agent.errors import BedrockInvocationError

# spec §3.3 の成功時出力に相当する、正常な 3 フィールド JSON(日本語含む)
VALID_MODEL_OUTPUT = json.dumps(
    {
        "summary": (
            "会議室のホワイトボードに、四半期の売上推移を示す棒グラフが"
            "描かれている。右上に「Q3 目標達成」と赤字で書かれている。"
        ),
        "text": "Q3 目標達成",
        "tags": ["ホワイトボード", "グラフ", "会議"],
    },
    ensure_ascii=False,
)

SIZE_LIMIT = 5_242_880  # spec §3.5


def _stub_invoker_factory(output: str):
    """make_bedrock_invoker の差し替え用ファクトリを作る。

    spec §2: 注入されるモデル呼び出し関数のシグネチャは (bytes, str) -> str。
    """

    def factory(*args, **kwargs):
        def invoker(image_bytes: bytes, media_type: str) -> str:
            return output

        return invoker

    return factory


def _raising_invoker_factory(exc: Exception):
    """呼び出し時に例外を送出する invoker を返すファクトリ(E-8 の Given 用)。"""

    def factory(*args, **kwargs):
        def invoker(image_bytes: bytes, media_type: str) -> str:
            raise exc

        return invoker

    return factory


@pytest.fixture(autouse=True)
def no_real_bedrock(monkeypatch):
    """全テストで実 Bedrock を呼ばない(AC-12)。

    既定では正常な 3 フィールド JSON を返すスタブに差し替える。
    個別テストで上書き可。
    """
    monkeypatch.setattr(
        "image_summary_agent.app.make_bedrock_invoker",
        _stub_invoker_factory(VALID_MODEL_OUTPUT),
    )


def _b64(data: bytes) -> str:
    """バイト列を Base64 文字列にする(spec §3.2 の image_base64)。"""
    return base64.b64encode(data).decode("ascii")


# spec §3.2 の JPEG payload。画像バイト列の中身は検証されない(要約はスタブ)。
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


@pytest.fixture
def jpeg_payload():
    """S-2 の Given: 有効な JPEG の payload。"""
    return {"image_base64": _b64(JPEG_BYTES), "media_type": "image/jpeg"}


# ---------------------------------------------------------------------------
# S-2 / AC-1: HTTP 経路の正常系
# ---------------------------------------------------------------------------


class TestSuccess:
    def test_s2_http_jpeg_returns_three_fields(self, jpeg_payload):
        """S-2: 有効な JPEG payload → summary / text / tags が揃った dict。"""
        result = invoke(jpeg_payload)

        assert set(result.keys()) == {"summary", "text", "tags"}

    def test_3_3_output_structure_types(self, jpeg_payload):
        """§3.3: summary は string、text は string、tags は string[]。"""
        result = invoke(jpeg_payload)

        assert isinstance(result["summary"], str)
        assert isinstance(result["text"], str)
        assert isinstance(result["tags"], list)
        assert all(isinstance(tag, str) for tag in result["tags"])

    def test_3_3_png_media_type_also_supported(self):
        """§3.2: media_type image/png も対応値として正常処理される。"""
        payload = {"image_base64": _b64(PNG_BYTES), "media_type": "image/png"}
        result = invoke(payload)

        assert set(result.keys()) == {"summary", "text", "tags"}


# ---------------------------------------------------------------------------
# S-6 / AC-10: CLI 経路と HTTP 経路が同一構造の JSON を返す
# ---------------------------------------------------------------------------


class TestCliHttpParity:
    def test_s6_ac10_same_image_same_structure(
        self, tmp_path, capsys, monkeypatch
    ):
        """S-6 / AC-10: 同一画像・同一のモデル呼び出し関数で、CLI 経路と
        HTTP 経路が同一構造の JSON を返す。

        同じスタブ invoker を CLI 側(image_summary_agent.cli)と HTTP 側
        (image_summary_agent.app)の双方に差し替える。CLI は stdout の JSON を
        capsys で捕捉して parse、HTTP は返り値 dict を直接比較する。
        """
        stub = _stub_invoker_factory(VALID_MODEL_OUTPUT)
        monkeypatch.setattr(
            "image_summary_agent.cli.make_bedrock_invoker", stub
        )
        monkeypatch.setattr(
            "image_summary_agent.app.make_bedrock_invoker", stub
        )

        # 同一画像: CLI はファイルパス、HTTP は同じバイト列の Base64。
        png_path = tmp_path / "sample.png"
        png_path.write_bytes(PNG_BYTES)
        payload = {"image_base64": _b64(PNG_BYTES), "media_type": "image/png"}

        cli_exit = cli_main([str(png_path)])
        cli_result = json.loads(capsys.readouterr().out)
        http_result = invoke(payload)

        assert cli_exit == 0
        # 同一構造(キー集合)であること
        assert set(cli_result.keys()) == set(http_result.keys())
        # 同一のモデル出力に対し内容も一致すること
        assert cli_result == http_result


# ---------------------------------------------------------------------------
# 異常系: エラー JSON(§3.4 構造)を返す
# ---------------------------------------------------------------------------


def _assert_error_shape(result: dict) -> dict:
    """§3.4 の {"error": {"code": ..., "message": ...}} 構造を検証し error 部を返す。"""
    assert set(result.keys()) == {"error"}
    assert set(result["error"].keys()) == {"code", "message"}
    assert isinstance(result["error"]["code"], str)
    assert isinstance(result["error"]["message"], str)
    return result["error"]


class TestValidationErrors:
    def test_e3_unsupported_media_type(self):
        """E-3: media_type image/gif → UNSUPPORTED_FORMAT のエラー JSON。"""
        payload = {"image_base64": _b64(PNG_BYTES), "media_type": "image/gif"}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "UNSUPPORTED_FORMAT"

    def test_e5_ac6_invalid_base64(self):
        """E-5 / AC-6: 不正な Base64 → INVALID_BASE64 のエラー JSON。"""
        payload = {"image_base64": "!!!not-base64!!!", "media_type": "image/png"}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "INVALID_BASE64"

    def test_4_media_type_missing_is_unsupported_format(self):
        """§4 補足: media_type 欠落は UNSUPPORTED_FORMAT の帰結として扱う。"""
        payload = {"image_base64": _b64(PNG_BYTES)}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "UNSUPPORTED_FORMAT"

    def test_4_image_base64_missing_is_invalid_base64(self):
        """§4 補足: image_base64 欠落は INVALID_BASE64 の帰結として扱う。"""
        payload = {"media_type": "image/png"}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "INVALID_BASE64"


# ---------------------------------------------------------------------------
# §3.5 / AC-3: 境界値(HTTP 経路、デコード後バイト長で判定)
# ---------------------------------------------------------------------------


class TestSizeBoundary:
    def test_3_5_exactly_limit_succeeds(self):
        """§3.5 / AC-3: デコード後ちょうど 5,242,880 bytes は成功。"""
        payload = {
            "image_base64": _b64(b"\x00" * SIZE_LIMIT),
            "media_type": "image/png",
        }
        result = invoke(payload)

        assert set(result.keys()) == {"summary", "text", "tags"}

    def test_3_5_one_over_limit_image_too_large(self):
        """§3.5 / AC-3: デコード後 5,242,881 bytes は IMAGE_TOO_LARGE。"""
        payload = {
            "image_base64": _b64(b"\x00" * (SIZE_LIMIT + 1)),
            "media_type": "image/png",
        }
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "IMAGE_TOO_LARGE"


# ---------------------------------------------------------------------------
# モデル出力異常 / 呼び出し失敗(HTTP 境界層, E-6 / E-7 / E-8, §4.2)
# ---------------------------------------------------------------------------


class TestModelErrors:
    def test_e6_non_json_model_output_invalid_model_output(self, monkeypatch):
        """E-6 / §4.2: 非 JSON のモデル出力 → INVALID_MODEL_OUTPUT。

        §4.2-4: message にモデルの生出力を含める。
        """
        raw = "これは JSON ではない"
        monkeypatch.setattr(
            "image_summary_agent.app.make_bedrock_invoker",
            _stub_invoker_factory(raw),
        )
        payload = {"image_base64": _b64(PNG_BYTES), "media_type": "image/png"}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "INVALID_MODEL_OUTPUT"
        assert raw in error["message"]

    def test_e7_missing_field_invalid_model_output(self, monkeypatch):
        """E-7: text 欠落のモデル出力 → INVALID_MODEL_OUTPUT。"""
        raw = json.dumps({"summary": "...", "tags": []}, ensure_ascii=False)
        monkeypatch.setattr(
            "image_summary_agent.app.make_bedrock_invoker",
            _stub_invoker_factory(raw),
        )
        payload = {"image_base64": _b64(PNG_BYTES), "media_type": "image/png"}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "INVALID_MODEL_OUTPUT"

    def test_e8_bedrock_invocation_error(self, monkeypatch):
        """E-8: モデル呼び出しが BedrockInvocationError を送出 → BEDROCK_ERROR。

        境界層(app.invoke)が ImageSummaryError を捕捉してエラー JSON に
        変換することを確認する。
        """
        monkeypatch.setattr(
            "image_summary_agent.app.make_bedrock_invoker",
            _raising_invoker_factory(BedrockInvocationError("boto3 失敗")),
        )
        payload = {"image_base64": _b64(PNG_BYTES), "media_type": "image/png"}
        error = _assert_error_shape(invoke(payload))

        assert error["code"] == "BEDROCK_ERROR"


# ---------------------------------------------------------------------------
# E-9 / AC-14: Bedrock クライアントの生成失敗
# ---------------------------------------------------------------------------


# E-9: クライアント生成時に送出される例外。仕様は型を限定していないため、
# BotoCoreError 系とそれ以外の双方を対象にする。
CLIENT_CREATION_ERRORS = [
    pytest.param(
        MissingDependencyException(msg="botocore[crt] が必要"),
        id="missing_dependency",
    ),
    pytest.param(ProfileNotFound(profile="no-such-profile"), id="profile_not_found"),
    pytest.param(Boto3Error("boto3 失敗"), id="boto3_error"),
    pytest.param(ValueError("Invalid endpoint"), id="value_error"),
    pytest.param(RuntimeError("想定外の失敗"), id="runtime_error"),
]

# E-9: 差し替えなしの boto3 に生成を失敗させる環境変数と、送出される例外の型。
REAL_CREATION_FAILURES = [
    pytest.param("AWS_PROFILE", "no-such-profile", BotoCoreError, id="unknown_profile"),
    pytest.param("AWS_ENDPOINT_URL", "not a url", ValueError, id="invalid_endpoint"),
]


@pytest.fixture
def isolated_aws(monkeypatch, tmp_path):
    """実行環境の AWS 設定(環境変数・~/.aws)から隔離する(AC-12)。

    空の設定ファイルのパスを返す。boto3 の既定セッションも作り直させる。
    """
    for name in list(os.environ):
        if name.startswith(("AWS_", "AGENT_")):
            monkeypatch.delenv(name)
    aws_dir = tmp_path / "aws"
    aws_dir.mkdir()
    config_file = aws_dir / "config"
    config_file.write_text("", encoding="utf-8")
    credentials_file = aws_dir / "credentials"
    credentials_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(credentials_file))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setattr(boto3, "DEFAULT_SESSION", None)
    return config_file


class TestClientCreationFailure:
    @pytest.fixture(autouse=True)
    def use_real_invoker_factory(self, no_real_bedrock, isolated_aws, monkeypatch):
        """no_real_bedrock の差し替えを戻し、実際の生成処理を通す。"""
        monkeypatch.setattr(
            "image_summary_agent.app.make_bedrock_invoker", make_bedrock_invoker
        )

    @pytest.mark.parametrize("exc", CLIENT_CREATION_ERRORS)
    def test_e9_ac14_client_creation_error_is_bedrock_error(
        self, exc, jpeg_payload, monkeypatch
    ):
        """E-9 / AC-14: boto3.client が例外を送出 → BEDROCK_ERROR のエラー JSON。"""
        client_factory = MagicMock(side_effect=exc)
        monkeypatch.setattr(boto3, "client", client_factory)

        error = _assert_error_shape(invoke(jpeg_payload))

        client_factory.assert_called_once()
        assert error["code"] == "BEDROCK_ERROR"


    @pytest.mark.parametrize(("env_name", "env_value", "exc_type"), REAL_CREATION_FAILURES)
    def test_e9_ac14_real_boto3_creation_failure_is_bedrock_error(
        self, env_name, env_value, exc_type, jpeg_payload, monkeypatch
    ):
        """E-9 / AC-14: 実際の boto3 がクライアント生成に失敗しても BEDROCK_ERROR。"""
        monkeypatch.setenv(env_name, env_value)
        # Given の確認: 呼び出し時ではなく生成時に失敗する(通信は発生しない)
        with pytest.raises(exc_type):
            boto3.client("bedrock-runtime", region_name="ap-northeast-1")

        error = _assert_error_shape(invoke(jpeg_payload))

        assert error["code"] == "BEDROCK_ERROR"


# ---------------------------------------------------------------------------
# E-8 / AC-11: 実際の生成部を通したモデル呼び出しの失敗
# ---------------------------------------------------------------------------


class TestConverseFailure:
    @pytest.mark.parametrize(
        "exc",
        [
            pytest.param(ResponseParserError("応答を解析できない"), id="parser_error"),
            pytest.param(TypeError("想定外の型"), id="type_error"),
        ],
    )
    def test_e8_ac11_converse_error_is_bedrock_error_without_retry(
        self, exc, jpeg_payload, isolated_aws, monkeypatch
    ):
        """E-8 / AC-11: converse だけが失敗 → BEDROCK_ERROR のエラー JSON、再試行なし。"""
        client = MagicMock()
        client.converse.side_effect = exc
        monkeypatch.setattr(boto3, "client", MagicMock(return_value=client))
        monkeypatch.setattr(
            "image_summary_agent.app.make_bedrock_invoker", make_bedrock_invoker
        )

        error = _assert_error_shape(invoke(jpeg_payload))

        assert error["code"] == "BEDROCK_ERROR"
        assert client.converse.call_count == 1
