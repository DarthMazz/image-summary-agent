"""バリデーション層(design §2 / §3.3 / §3.4, spec §3.1 / §3.2 / §3.5)。

ファイル存在 / 形式 / サイズを検査し、違反時は型付き例外を raise して
検証済みの ``ImageInput`` を返す。
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from pathlib import Path

from .errors import (
    ImageNotFoundError,
    ImageTooLargeError,
    InvalidBase64Error,
    UnsupportedImageFormatError,
)

MAX_IMAGE_BYTES: int = 5 * 1024 * 1024  # 5_242_880 (spec §3.5)

EXTENSION_TO_MEDIA_TYPE: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

SUPPORTED_MEDIA_TYPES: frozenset[str] = frozenset({"image/png", "image/jpeg"})


@dataclass(frozen=True)
class ImageInput:
    """検証済みの画像入力(design §3.1)。"""

    data: bytes
    media_type: str  # "image/png" | "image/jpeg"


def _check_size(data: bytes) -> None:
    """サイズが ``MAX_IMAGE_BYTES`` を超える場合のみ拒否する(ちょうどは許可、spec §3.5)。"""
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageTooLargeError(
            f"画像サイズが上限を超えています: {len(data)} bytes "
            f"(上限 {MAX_IMAGE_BYTES} bytes)"
        )


def load_image_from_path(path: Path) -> ImageInput:
    """CLI 入力の検査(design §3.4, spec §3.1)。

    1. パスが通常ファイルでなければ(不存在・ディレクトリ等)``ImageNotFoundError``(E-1 / E-1b)
    2. 拡張子(小文字化して判定)が対象外なら ``UnsupportedImageFormatError``(E-2, AC-13)
    3. サイズが上限を超える場合のみ ``ImageTooLargeError``(E-4, ちょうどは許可)
    """
    path = Path(path)
    if not path.is_file():
        raise ImageNotFoundError(f"画像ファイルが存在しません: {path}")

    media_type = EXTENSION_TO_MEDIA_TYPE.get(path.suffix.lower())
    if media_type is None:
        raise UnsupportedImageFormatError(
            f"対応していない拡張子です: {path.suffix or path.name} "
            "(対応: .png / .jpg / .jpeg)"
        )

    data = path.read_bytes()
    _check_size(data)
    return ImageInput(data=data, media_type=media_type)


def load_image_from_payload(payload: dict) -> ImageInput:
    """HTTP 入力の検査(design §3.4, spec §3.2)。

    検査順は「形式 → Base64 → サイズ」(design §3.4)。

    1. ``media_type`` が対象外なら ``UnsupportedImageFormatError``(E-3)
    2. ``image_base64`` がデコードできなければ ``InvalidBase64Error``(E-5)
    3. デコード後のバイト長でサイズ検査(E-4, spec §3.5)
    """
    media_type = payload.get("media_type")
    if media_type not in SUPPORTED_MEDIA_TYPES:
        raise UnsupportedImageFormatError(
            f"対応していない media_type です: {media_type!r} "
            "(対応: image/png / image/jpeg)"
        )

    try:
        data = base64.b64decode(payload.get("image_base64"), validate=True)
    except (binascii.Error, ValueError, TypeError) as exc:
        raise InvalidBase64Error(
            f"image_base64 を Base64 としてデコードできません: {exc}"
        ) from exc

    _check_size(data)
    return ImageInput(data=data, media_type=media_type)
