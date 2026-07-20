"""CLI エントリポイントのテスト(spec §3.1 / §3.3 / §3.4, S-1, E-1 / E-1b / E-2 / E-4 / E-6)。

根拠は docs/spec.md のみ。モデル呼び出しは実 AWS を使わず、CLI が内部で
使う invoker 生成部(``image_summary_agent.cli.make_bedrock_invoker``)を
monkeypatch でスタブに差し替える(AC-12: AWS 認証情報なしで実行可能)。

エラーの判別は ``code`` フィールドで行い、``message`` 文言には依存しない
(spec §4 補足)。
"""

from __future__ import annotations

import json

import pytest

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
