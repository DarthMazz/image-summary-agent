"""例外階層とエラーコード(design §3.2, spec §3.4 / §4)。

すべての業務例外は ``ImageSummaryError`` を基底とし、クラス属性 ``code`` に
spec §4 のエラーコードを持つ。境界層は ``to_error_dict()`` の戻り値を
そのままエラー JSON として出力する(spec §3.4)。
"""

from __future__ import annotations

from typing import ClassVar


class ImageSummaryError(Exception):
    """画像要約エージェントの業務例外の基底クラス。"""

    code: ClassVar[str] = "IMAGE_SUMMARY_ERROR"

    def to_error_dict(self) -> dict[str, object]:
        """spec §3.4 のエラー JSON 形式 ``{"error": {"code": ..., "message": ...}}`` を返す。"""
        return {"error": {"code": self.code, "message": str(self)}}


class ImageNotFoundError(ImageSummaryError):
    """CLI: 指定パスにファイルが存在しない(spec §4, E-1)。"""

    code = "IMAGE_NOT_FOUND"


class UnsupportedImageFormatError(ImageSummaryError):
    """拡張子 / media_type が対象外(spec §4, E-2 / E-3)。"""

    code = "UNSUPPORTED_FORMAT"


class ImageTooLargeError(ImageSummaryError):
    """デコード後のサイズが 5,242,880 bytes を超える(spec §4, E-4)。"""

    code = "IMAGE_TOO_LARGE"


class InvalidBase64Error(ImageSummaryError):
    """HTTP: ``image_base64`` が Base64 としてデコードできない(spec §4, E-5)。"""

    code = "INVALID_BASE64"


class InvalidModelOutputError(ImageSummaryError):
    """モデル出力が JSON として解釈できない、または 3 フィールドのいずれかが欠落(spec §4)。"""

    code = "INVALID_MODEL_OUTPUT"


class BedrockInvocationError(ImageSummaryError):
    """クライアント生成時・モデル呼び出し時の boto3 / botocore の例外、またはレスポンスの構造不一致(spec §4, E-8 / E-9)。"""

    code = "BEDROCK_ERROR"
