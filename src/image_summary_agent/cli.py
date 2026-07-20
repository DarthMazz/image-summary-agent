"""CLI エントリポイント(design §2 / §3.3 / §3.4, spec §3.1 / §3.3 / §3.4)。

FR-1。argparse で画像パスを 1 つ受け取り、検証 → 要約の結果 JSON を
標準出力に出す。境界層としての責務は「入力の受け取り」と
「例外 → エラー JSON / 終了コードへの変換」のみ(design §1)。

- 成功時: 結果 JSON を UTF-8(非 ASCII をエスケープしない)で stdout に
  出力し、終了コード 0(spec §3.3, S-1)
- ``ImageSummaryError`` 捕捉時: エラー JSON を stderr に出力し、
  終了コード 1(spec §3.4, E-1 / E-1b / E-2 / E-4, AC-5)

``main`` は ``sys.exit`` を呼ばず終了コードを戻り値で返す。テストから
直接呼べるようにするため(design §3.4 / §6)。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .bedrock import make_bedrock_invoker
from .config import Config
from .errors import ImageSummaryError
from .summarizer import summarize
from .validation import load_image_from_path


def _build_parser() -> argparse.ArgumentParser:
    """画像ファイルパスを 1 つ受け取るパーサを組み立てる(spec §3.1)。"""
    parser = argparse.ArgumentParser(
        prog="image-summary-agent",
        description="画像を要約し、summary / text / tags の JSON を出力する",
    )
    parser.add_argument(
        "image_path",
        type=Path,
        help="要約する画像ファイルのパス(.png / .jpg / .jpeg)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI 本体(design §3.4)。

    1. ``argparse`` で画像パスを 1 つ受け取る
    2. ``load_image_from_path`` → ``summarize``
       (invoker は ``make_bedrock_invoker(Config.from_env())``)
    3. 成功時: 結果 JSON を stdout に出力し 0 を返す
    4. ``ImageSummaryError`` 捕捉時: エラー JSON を stderr に出力し 1 を返す
    """
    args = _build_parser().parse_args(argv)
    try:
        image = load_image_from_path(args.image_path)
        result = summarize(image, make_bedrock_invoker(Config.from_env()))
    except ImageSummaryError as exc:
        print(
            json.dumps(exc.to_error_dict(), ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
