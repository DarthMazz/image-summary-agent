"""要約コア(design §2 / §3.3 / §3.4, spec §2)。

検証済みの ``ImageInput`` と注入されたモデル呼び出し関数
(``ModelInvoker``: ``(bytes, str) -> str``)を受け取り、モデルの生テキストを
``parse_model_output`` で解釈して ``SummaryResult`` を返す。

このモジュールは AWS SDK を import しない(design §3.4)。これにより
AWS 認証情報なしでテストできる(spec NFR-5, AC-12)。``ModelInvoker`` 型
エイリアスの実体は ``bedrock.py`` にあるが、boto3 の実行時 import を避ける
ため ``typing.TYPE_CHECKING`` 下でのみ参照する(注釈は
``from __future__ import annotations`` により実行時に評価されない)。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .parsing import SummaryResult, parse_model_output
from .validation import ImageInput

if TYPE_CHECKING:  # pragma: no cover - 型検査時のみ(実行時に boto3 を import しない)
    from .bedrock import ModelInvoker


def summarize(image: ImageInput, invoke: ModelInvoker) -> SummaryResult:
    """要約コア(design §3.4)。

    1. ``invoke(image.data, image.media_type)`` を呼ぶ
    2. 戻り値を ``parse_model_output`` に渡して ``SummaryResult`` を返す

    ``invoke`` が送出する例外(``BedrockInvocationError`` 等)は捕捉せず
    そのまま伝播させる。アプリケーション層では再試行しない
    (spec §4.1, E-8, AC-11)。
    """
    raw = invoke(image.data, image.media_type)
    return parse_model_output(raw)
