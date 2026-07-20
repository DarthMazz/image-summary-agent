"""モデル出力の解釈(design §2 / §3.3 / §3.4, spec §4.2)。

コードフェンス剥がし + JSON 解釈 + 3 フィールド検証を行い、
検証済みの ``SummaryResult`` を返す。失敗時は ``InvalidModelOutputError``
とし、``message`` に生出力の先頭 500 文字を含める(生出力を握り潰さない)。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .errors import InvalidModelOutputError

REQUIRED_FIELDS: tuple[str, ...] = ("summary", "text", "tags")

_RAW_OUTPUT_PREVIEW_CHARS: int = 500


@dataclass(frozen=True)
class SummaryResult:
    """要約結果(design §3.1, spec §3.3)。"""

    summary: str
    text: str
    tags: list[str]

    def to_dict(self) -> dict[str, object]:
        """spec §3.3 の成功時出力 JSON と同一構造の dict を返す。"""
        return {"summary": self.summary, "text": self.text, "tags": self.tags}


def _strip_code_fence(text: str) -> str:
    """コードフェンス(```json ... ``` / ``` ... ```)で囲まれていれば剥がす(spec §4.2-1, S-5)。"""
    if text.startswith("```") and text.endswith("```") and len(text) >= 6:
        inner = text[3:-3]
        if inner.startswith("json"):
            inner = inner[len("json"):]
        return inner.strip()
    return text


def _invalid(raw: str, reason: str) -> InvalidModelOutputError:
    """生出力の先頭 500 文字を message に含めた例外を組み立てる(spec §4.2-4)。"""
    return InvalidModelOutputError(
        f"モデル出力を解釈できません({reason})。"
        f"生出力(先頭 {_RAW_OUTPUT_PREVIEW_CHARS} 文字): "
        f"{raw[:_RAW_OUTPUT_PREVIEW_CHARS]}"
    )


def parse_model_output(raw: str) -> SummaryResult:
    """spec §4.2 の解釈手順でモデルの生テキストを ``SummaryResult`` にする。

    1. 前後の空白を除去する
    2. コードフェンスで囲まれていれば剥がす(S-5, AC-8)
    3. ``json.loads`` する。失敗時は ``InvalidModelOutputError``(E-6, AC-7)
    4. ``summary`` / ``text`` / ``tags`` のいずれかが欠落していれば
       ``InvalidModelOutputError``(E-7, AC-9)
    5. 例外の ``message`` には生出力の先頭 500 文字を含める(spec §4.2-4)

    ``text`` が空文字 ``""`` でもそのまま通す(S-3, AC-2)。
    """
    candidate = _strip_code_fence(raw.strip())

    try:
        parsed = json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as exc:
        raise _invalid(raw, "JSON として解釈できません") from exc

    if not isinstance(parsed, dict):
        raise _invalid(raw, "JSON オブジェクトではありません")

    missing = [field for field in REQUIRED_FIELDS if field not in parsed]
    if missing:
        raise _invalid(raw, f"フィールドが欠落しています: {', '.join(missing)}")

    return SummaryResult(
        summary=parsed["summary"],
        text=parsed["text"],
        tags=parsed["tags"],
    )
