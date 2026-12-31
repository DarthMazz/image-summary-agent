"""CLI エントリポイントのテスト(spec §3.1 / §3.3 / §3.4, S-1, E-1 / E-1b / E-2 / E-4 / E-6 / E-8 / E-9)。

根拠は docs/spec.md のみ。モデル呼び出しは実 AWS を使わず、CLI が内部で
使う invoker 生成部(``image_summary_agent.cli.make_bedrock_invoker``)を
monkeypatch でスタブに差し替える(AC-12: AWS 認証情報なしで実行可能)。

エラーの判別は ``code`` フィールドで行い、``message`` 文言には依存しない
(spec §4 補足)。

TestClientCreationFailure(E-9)と TestConverseFailure(E-8)は実際の生成部を通し、
boto3 のクライアント生成または converse だけを失敗させる。
"""

from __future__ import annotations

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

from image_summary_agent.bedrock import make_bedrock_invoker
from image_summary_agent.cli import main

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


@pytest.fixture(autouse=True)
def no_real_bedrock(monkeypatch):
    """全テストで実 Bedrock を呼ばない(AC-12)。

    既定では正常な 3 フィールド JSON を返すスタブに差し替える。
    個別テストで上書き可。
    """
    monkeypatch.setattr(
        "image_summary_agent.cli.make_bedrock_invoker",
        _stub_invoker_factory(VALID_MODEL_OUTPUT),
    )


@pytest.fixture
def png_file(tmp_path):
    """5MB 以下の有効な PNG ファイル(S-1 の Given)。"""
    path = tmp_path / "sample.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
    return path


# ---------------------------------------------------------------------------
# S-1 / AC-1: CLI 経路の正常系
# ---------------------------------------------------------------------------


class TestSuccess:
    def test_s1_ac1_valid_png_outputs_json_to_stdout_exit_0(self, png_file, capsys):
        """S-1 / AC-1: 有効な PNG → 3 フィールド JSON が stdout、終了コード 0。"""
        exit_code = main([str(png_file)])
        captured = capsys.readouterr()

        assert exit_code == 0
        result = json.loads(captured.out)
        assert set(result.keys()) == {"summary", "text", "tags"}

    def test_s1_stderr_is_empty_on_success(self, png_file, capsys):
        """S-1: 成功時はエラー JSON(stderr)を出さない。"""
        exit_code = main([str(png_file)])
        captured = capsys.readouterr()

        assert exit_code == 0
        assert captured.err == ""

    def test_3_3_output_structure_types(self, png_file, capsys):
        """§3.3: summary は string、text は string、tags は string[]。"""
        main([str(png_file)])
        result = json.loads(capsys.readouterr().out)

        assert isinstance(result["summary"], str)
        assert isinstance(result["text"], str)
        assert isinstance(result["tags"], list)
        assert all(isinstance(tag, str) for tag in result["tags"])

    def test_3_3_non_ascii_not_escaped(self, png_file, capsys):
        """§3.3: stdout の JSON は非 ASCII をエスケープしない(日本語がそのまま出る)。"""
        main([str(png_file)])
        out = capsys.readouterr().out

        assert "ホワイトボード" in out
        assert "Q3 目標達成" in out
        assert "\\u" not in out


# ---------------------------------------------------------------------------
# 異常系: バリデーションエラー(E-1 / E-1b / E-2 / E-4)
# ---------------------------------------------------------------------------


def _read_error(capsys):
    """stderr のエラー JSON を読み、§3.4 の構造を検証したうえで error 部を返す。"""
    captured = capsys.readouterr()
    payload = json.loads(captured.err)
    # §3.4: {"error": {"code": ..., "message": ...}} 構造
    assert set(payload.keys()) == {"error"}
    assert set(payload["error"].keys()) == {"code", "message"}
    assert isinstance(payload["error"]["code"], str)
    assert isinstance(payload["error"]["message"], str)
    return payload["error"], captured


class TestValidationErrors:
    def test_e1_ac5_nonexistent_path_image_not_found(self, tmp_path, capsys):
        """E-1 / AC-5: 存在しないパス → IMAGE_NOT_FOUND、終了コード 1、stdout 空。"""
        missing = tmp_path / "no_such_file.png"
        exit_code = main([str(missing)])
        error, captured = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "IMAGE_NOT_FOUND"
        assert captured.out == ""

    def test_e1b_directory_with_png_extension_image_not_found(self, tmp_path, capsys):
        """E-1b: .png 名のディレクトリ → IMAGE_NOT_FOUND、終了コード 1。"""
        directory = tmp_path / "sample.png"
        directory.mkdir()
        exit_code = main([str(directory)])
        error, _ = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "IMAGE_NOT_FOUND"

    def test_e2_ac4_gif_unsupported_format(self, tmp_path, capsys):
        """E-2 / AC-4: .gif → UNSUPPORTED_FORMAT、終了コード 1。"""
        gif = tmp_path / "sample.gif"
        gif.write_bytes(b"GIF89a" + b"\x00" * 10)
        exit_code = main([str(gif)])
        error, _ = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "UNSUPPORTED_FORMAT"

    def test_e4_size_limit_exceeded_image_too_large(self, tmp_path, capsys):
        """E-4 / AC-3: 5,242,881 bytes → IMAGE_TOO_LARGE、終了コード 1。"""
        big = tmp_path / "big.png"
        big.write_bytes(b"\x00" * (SIZE_LIMIT + 1))
        exit_code = main([str(big)])
        error, _ = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "IMAGE_TOO_LARGE"


# ---------------------------------------------------------------------------
# E-6(CLI 側): モデル出力が JSON でない
# ---------------------------------------------------------------------------


class TestModelOutputError:
    def test_e6_non_json_model_output_invalid_model_output(
        self, png_file, capsys, monkeypatch
    ):
        """E-6 / AC-7(CLI 経路): 非 JSON のモデル出力 → INVALID_MODEL_OUTPUT、終了コード 1。"""
        monkeypatch.setattr(
            "image_summary_agent.cli.make_bedrock_invoker",
            _stub_invoker_factory("これは JSON ではない"),
        )
        exit_code = main([str(png_file)])
        error, captured = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "INVALID_MODEL_OUTPUT"
        assert captured.out == ""


# ---------------------------------------------------------------------------
# §3.1: 引数の過不足(argparse 既定動作)
# ---------------------------------------------------------------------------


class TestArgparseDefaults:
    def test_3_1_zero_args_exits_2_with_usage(self, capsys):
        """§3.1: 引数 0 個 → argparse 既定(usage を stderr、終了コード 2)。"""
        with pytest.raises(SystemExit) as excinfo:
            main([])
        captured = capsys.readouterr()

        assert excinfo.value.code == 2
        assert "usage" in captured.err.lower()

    def test_3_1_two_args_exits_2_with_usage(self, tmp_path, capsys):
        """§3.1: 引数 2 個 → argparse 既定(usage を stderr、終了コード 2)。"""
        with pytest.raises(SystemExit) as excinfo:
            main([str(tmp_path / "a.png"), str(tmp_path / "b.png")])
        captured = capsys.readouterr()

        assert excinfo.value.code == 2
        assert "usage" in captured.err.lower()

    def test_3_1_arg_errors_do_not_emit_error_json(self, capsys):
        """§3.1: 引数過不足はエラー JSON・終了コード 1 の対象外。"""
        with pytest.raises(SystemExit):
            main([])
        captured = capsys.readouterr()

        # stderr に §3.4 形式のエラー JSON が出ていないこと
        with pytest.raises(json.JSONDecodeError):
            json.loads(captured.err)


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
            "image_summary_agent.cli.make_bedrock_invoker", make_bedrock_invoker
        )

    @pytest.mark.parametrize("exc", CLIENT_CREATION_ERRORS)
    def test_e9_ac14_client_creation_error_is_bedrock_error(
        self, exc, png_file, capsys, monkeypatch
    ):
        """E-9 / AC-14: boto3.client が例外を送出 → BEDROCK_ERROR のエラー JSON。"""
        client_factory = MagicMock(side_effect=exc)
        monkeypatch.setattr(boto3, "client", client_factory)

        exit_code = main([str(png_file)])
        error, captured = _read_error(capsys)

        client_factory.assert_called_once()
        assert exit_code == 1
        assert error["code"] == "BEDROCK_ERROR"
        assert captured.out == ""


    @pytest.mark.parametrize(("env_name", "env_value", "exc_type"), REAL_CREATION_FAILURES)
    def test_e9_ac14_real_boto3_creation_failure_is_bedrock_error(
        self, env_name, env_value, exc_type, png_file, capsys, monkeypatch
    ):
        """E-9 / AC-14: 実際の boto3 がクライアント生成に失敗しても BEDROCK_ERROR。"""
        monkeypatch.setenv(env_name, env_value)
        # Given の確認: 呼び出し時ではなく生成時に失敗する(通信は発生しない)
        with pytest.raises(exc_type):
            boto3.client("bedrock-runtime", region_name="ap-northeast-1")

        exit_code = main([str(png_file)])
        error, captured = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "BEDROCK_ERROR"
        assert captured.out == ""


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
        self, exc, png_file, capsys, isolated_aws, monkeypatch
    ):
        """E-8 / AC-11: converse だけが失敗 → BEDROCK_ERROR のエラー JSON、再試行なし。"""
        client = MagicMock()
        client.converse.side_effect = exc
        monkeypatch.setattr(boto3, "client", MagicMock(return_value=client))
        monkeypatch.setattr(
            "image_summary_agent.cli.make_bedrock_invoker", make_bedrock_invoker
        )

        exit_code = main([str(png_file)])
        error, captured = _read_error(capsys)

        assert exit_code == 1
        assert error["code"] == "BEDROCK_ERROR"
        assert captured.out == ""
        assert client.converse.call_count == 1
