"""バリデーション層のテスト。

根拠: docs/spec.md のみ(§3.1, §3.2, §3.4, §3.5, §4, §5.2 E-1〜E-5, AC-3/4/5/6/12/13)。

- エラーの判別は例外クラス / code で行い、message 文言には依存しない(spec §4 補足)。
  例外: IMAGE_TOO_LARGE のみ §3.4 で message 形式が規定されているため検証する。
- AWS 認証情報なしで実行できること(AC-12)を保証するため、autouse フィクスチャで
  AWS 系環境変数を除去した状態で全テストを実行する。
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from image_summary_agent.errors import (
    ImageNotFoundError,
    ImageSummaryError,
    ImageTooLargeError,
    InvalidBase64Error,
    UnsupportedImageFormatError,
)
from image_summary_agent.validation import (
    MAX_IMAGE_BYTES,
    ImageInput,
    load_image_from_path,
    load_image_from_payload,
)

# spec §3.5: サイズ上限は 5,242,880 bytes (5 * 1024 * 1024)
SIZE_LIMIT = 5_242_880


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


def _write_image(path: Path, size: int = 128) -> bytes:
    """テスト用の画像バイト列をファイルに書き出す。

    spec は画像の中身(マジックバイト等)の妥当性検査を要求していないため、
    任意のバイト列でよい。
    """
    data = b"\x89" * size
    path.write_bytes(data)
    return data


# ---------------------------------------------------------------------------
# 定数(spec §3.5)
# ---------------------------------------------------------------------------


def test_max_image_bytes_constant_is_spec_limit() -> None:
    """spec §3.5: サイズ上限は 5,242,880 bytes。"""
    assert MAX_IMAGE_BYTES == SIZE_LIMIT


# ---------------------------------------------------------------------------
# CLI 経路: load_image_from_path
# ---------------------------------------------------------------------------


class TestLoadImageFromPath:
    def test_png_file_is_accepted(self, tmp_path: Path) -> None:
        """spec §3.1: .png は対応拡張子。"""
        data = _write_image(tmp_path / "sample.png")
        result = load_image_from_path(tmp_path / "sample.png")
        assert isinstance(result, ImageInput)
        assert result.data == data
        assert result.media_type == "image/png"

    def test_jpg_file_is_accepted(self, tmp_path: Path) -> None:
        """spec §3.1: .jpg は対応拡張子。"""
        data = _write_image(tmp_path / "sample.jpg")
        result = load_image_from_path(tmp_path / "sample.jpg")
        assert result.data == data
        assert result.media_type == "image/jpeg"

    def test_jpeg_file_is_accepted(self, tmp_path: Path) -> None:
        """spec §3.1: .jpeg は対応拡張子。"""
        _write_image(tmp_path / "sample.jpeg")
        result = load_image_from_path(tmp_path / "sample.jpeg")
        assert result.media_type == "image/jpeg"

    def test_uppercase_extension_is_accepted(self, tmp_path: Path) -> None:
        """AC-13 / §3.1: .PNG のように大文字の拡張子でも受け付けられる。"""
        data = _write_image(tmp_path / "SAMPLE.PNG")
        result = load_image_from_path(tmp_path / "SAMPLE.PNG")
        assert result.data == data
        assert result.media_type == "image/png"

    def test_nonexistent_path_raises_image_not_found(self, tmp_path: Path) -> None:
        """E-1 / AC-5(エラーコード部分): 存在しないパスは IMAGE_NOT_FOUND。"""
        with pytest.raises(ImageNotFoundError) as excinfo:
            load_image_from_path(tmp_path / "no_such_file.png")
        assert excinfo.value.code == "IMAGE_NOT_FOUND"

    def test_directory_path_raises_image_not_found(self, tmp_path: Path) -> None:
        """E-1b / §4: 対応拡張子を持つディレクトリのパスは IMAGE_NOT_FOUND。

        通常ファイルでないパスで未捕捉の OS 例外(IsADirectoryError 等)を
        漏らさないこと。
        """
        dir_path = tmp_path / "sample.png"
        dir_path.mkdir()
        with pytest.raises(ImageNotFoundError) as excinfo:
            load_image_from_path(dir_path)
        assert excinfo.value.code == "IMAGE_NOT_FOUND"

    def test_gif_extension_raises_unsupported_format(self, tmp_path: Path) -> None:
        """E-2 / AC-4: sample.gif は UNSUPPORTED_FORMAT。"""
        _write_image(tmp_path / "sample.gif")
        with pytest.raises(UnsupportedImageFormatError) as excinfo:
            load_image_from_path(tmp_path / "sample.gif")
        assert excinfo.value.code == "UNSUPPORTED_FORMAT"

    def test_exactly_size_limit_is_accepted(self, tmp_path: Path) -> None:
        """§3.5 / AC-3 / S-4: ちょうど 5,242,880 bytes は許可。"""
        _write_image(tmp_path / "limit.png", size=SIZE_LIMIT)
        result = load_image_from_path(tmp_path / "limit.png")
        assert len(result.data) == SIZE_LIMIT

    def test_one_byte_over_limit_raises_image_too_large(self, tmp_path: Path) -> None:
        """§3.5 / AC-3 / E-4: 5,242,881 bytes は IMAGE_TOO_LARGE。"""
        _write_image(tmp_path / "over.png", size=SIZE_LIMIT + 1)
        with pytest.raises(ImageTooLargeError) as excinfo:
            load_image_from_path(tmp_path / "over.png")
        assert excinfo.value.code == "IMAGE_TOO_LARGE"


# ---------------------------------------------------------------------------
# HTTP 経路: load_image_from_payload
# ---------------------------------------------------------------------------


def _payload(data: bytes = b"\x89" * 128, media_type: str = "image/png") -> dict:
    return {
        "image_base64": base64.b64encode(data).decode("ascii"),
        "media_type": media_type,
    }


class TestLoadImageFromPayload:
    def test_valid_png_payload_is_accepted(self) -> None:
        """spec §3.2: media_type=image/png の正常 payload。"""
        data = b"\x89PNG-test-bytes"
        result = load_image_from_payload(_payload(data, "image/png"))
        assert isinstance(result, ImageInput)
        assert result.data == data
        assert result.media_type == "image/png"

    def test_valid_jpeg_payload_is_accepted(self) -> None:
        """spec §3.2: media_type=image/jpeg の正常 payload。"""
        data = b"\xff\xd8jpeg-test-bytes"
        result = load_image_from_payload(_payload(data, "image/jpeg"))
        assert result.data == data
        assert result.media_type == "image/jpeg"

    def test_media_type_gif_raises_unsupported_format(self) -> None:
        """E-3: media_type=image/gif は UNSUPPORTED_FORMAT。"""
        with pytest.raises(UnsupportedImageFormatError) as excinfo:
            load_image_from_payload(_payload(media_type="image/gif"))
        assert excinfo.value.code == "UNSUPPORTED_FORMAT"

    def test_invalid_base64_raises_invalid_base64(self) -> None:
        """E-5 / AC-6: Base64 としてデコードできない文字列は INVALID_BASE64。"""
        payload = {"image_base64": "!!!not-base64!!!", "media_type": "image/png"}
        with pytest.raises(InvalidBase64Error) as excinfo:
            load_image_from_payload(payload)
        assert excinfo.value.code == "INVALID_BASE64"

    def test_missing_media_type_raises_unsupported_format(self) -> None:
        """§4 補足: media_type 欠落は UNSUPPORTED_FORMAT(専用コードなし)。"""
        payload = {"image_base64": base64.b64encode(b"x").decode("ascii")}
        with pytest.raises(UnsupportedImageFormatError) as excinfo:
            load_image_from_payload(payload)
        assert excinfo.value.code == "UNSUPPORTED_FORMAT"

    def test_missing_image_base64_raises_invalid_base64(self) -> None:
        """§4 補足: image_base64 欠落は INVALID_BASE64(専用コードなし)。"""
        payload = {"media_type": "image/png"}
        with pytest.raises(InvalidBase64Error) as excinfo:
            load_image_from_payload(payload)
        assert excinfo.value.code == "INVALID_BASE64"

    def test_check_order_format_before_base64(self) -> None:
        """§4 補足: 検査順は 形式 → Base64。両方不正なら UNSUPPORTED_FORMAT が先。"""
        payload = {"image_base64": "!!!not-base64!!!", "media_type": "image/gif"}
        with pytest.raises(UnsupportedImageFormatError):
            load_image_from_payload(payload)

    def test_decoded_size_exactly_limit_is_accepted(self) -> None:
        """§3.5 / AC-3: デコード後ちょうど 5,242,880 bytes は許可。

        Base64 文字列長は約 7MB と上限を超えるが、判定はデコード後サイズ(§3.5)。
        """
        data = b"\x00" * SIZE_LIMIT
        result = load_image_from_payload(_payload(data))
        assert len(result.data) == SIZE_LIMIT

    def test_decoded_size_one_byte_over_raises_image_too_large(self) -> None:
        """§3.5 / AC-3 / E-4: デコード後 5,242,881 bytes は IMAGE_TOO_LARGE。"""
        data = b"\x00" * (SIZE_LIMIT + 1)
        with pytest.raises(ImageTooLargeError) as excinfo:
            load_image_from_payload(_payload(data))
        assert excinfo.value.code == "IMAGE_TOO_LARGE"


# ---------------------------------------------------------------------------
# エラー JSON 形式(spec §3.4)
# ---------------------------------------------------------------------------


class TestImageTooLargeErrorJson:
    def test_error_dict_structure_and_message_format(self) -> None:
        """§3.4: IMAGE_TOO_LARGE のエラー JSON 形式と message 文言。

        message 文言が規定されているのは IMAGE_TOO_LARGE のみ(§4 補足)。
        形式: 「画像サイズが上限を超えています: <実サイズ> bytes (上限 5242880 bytes)」
        """
        oversized = SIZE_LIMIT + 1
        with pytest.raises(ImageTooLargeError) as excinfo:
            load_image_from_payload(_payload(b"\x00" * oversized))
        err_dict = excinfo.value.to_error_dict()
        assert set(err_dict.keys()) == {"error"}
        assert set(err_dict["error"].keys()) == {"code", "message"}
        assert err_dict["error"]["code"] == "IMAGE_TOO_LARGE"
        assert (
            err_dict["error"]["message"]
            == f"画像サイズが上限を超えています: {oversized} bytes (上限 5242880 bytes)"
        )

    def test_error_dict_structure_for_other_errors(self, tmp_path: Path) -> None:
        """§3.4: 他のエラーも {"error": {"code", "message"}} 構造を持つ。

        文言は検証しない(§4 補足: code で判別する)。
        """
        with pytest.raises(ImageSummaryError) as excinfo:
            load_image_from_path(tmp_path / "missing.png")
        err_dict = excinfo.value.to_error_dict()
        assert set(err_dict.keys()) == {"error"}
        assert set(err_dict["error"].keys()) == {"code", "message"}
        assert err_dict["error"]["code"] == "IMAGE_NOT_FOUND"
