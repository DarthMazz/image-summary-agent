"""T-4 要約コア: summarize のテスト。

根拠: docs/spec.md §2, §4.1, S-5, E-6, E-8,
AC-1, AC-7, AC-8, AC-11, AC-12。

AC-12: モデル呼び出し関数 ``(bytes, str) -> str`` を注入するため、
本テストは AWS 認証情報なしで実行できる(spec §2 / NFR-5)。
"""

import json

import pytest

from image_summary_agent.errors import BedrockInvocationError, InvalidModelOutputError
from image_summary_agent.summarizer import summarize
from image_summary_agent.validation import ImageInput

VALID_MODEL_OUTPUT = json.dumps(
    {
        "summary": "会議室のホワイトボードに棒グラフが描かれている。右上に赤字の書き込みがある。",
        "text": "Q3 目標達成",
        "tags": ["ホワイトボード", "グラフ", "会議"],
    },
    ensure_ascii=False,
)

IMAGE = ImageInput(data=b"\x89PNG\r\n\x1a\nfake-image-bytes", media_type="image/png")


class TestSummarizeSuccess:
    """正常系(AC-1, S-5/AC-8)。"""

    def test_ac1_returns_result_with_all_three_fields(self):
        # AC-1: 有効な出力から summary / text / tags が揃った結果が返る
        result = summarize(IMAGE, lambda data, media_type: VALID_MODEL_OUTPUT)
        assert result.summary == "会議室のホワイトボードに棒グラフが描かれている。右上に赤字の書き込みがある。"
        assert result.text == "Q3 目標達成"
        assert result.tags == ["ホワイトボード", "グラフ", "会議"]

    def test_spec_2_invoke_receives_image_bytes_and_media_type(self):
        # §2: 注入されるモデル呼び出し関数のシグネチャは (bytes, str) -> str。
        # 第 1 引数は画像バイト列、第 2 引数は media_type。
        calls = []

        def fake_invoke(data, media_type):
            calls.append((data, media_type))
            return VALID_MODEL_OUTPUT

        summarize(IMAGE, fake_invoke)
        assert calls == [(IMAGE.data, IMAGE.media_type)]

    def test_s5_ac8_fenced_model_output_is_parsed(self):
        # S-5 / AC-8: コードフェンス付きモデル出力でも正常な結果が返る
        fenced = f"```json\n{VALID_MODEL_OUTPUT}\n```"
        result = summarize(IMAGE, lambda data, media_type: fenced)
        assert result.to_dict() == json.loads(VALID_MODEL_OUTPUT)


class TestSummarizeErrors:
    """異常系(E-6/AC-7, E-8/AC-11)。"""

    def test_e6_ac7_non_json_output_raises_invalid_model_output(self):
        # E-6 / AC-7: モデルが非 JSON を返すと INVALID_MODEL_OUTPUT、message に生出力
        raw = "これは JSON ではない"
        with pytest.raises(InvalidModelOutputError) as exc_info:
            summarize(IMAGE, lambda data, media_type: raw)
        assert exc_info.value.code == "INVALID_MODEL_OUTPUT"
        assert raw in str(exc_info.value)

    def test_e8_ac11_bedrock_error_propagates_without_retry(self):
        # E-8 / AC-11: モデル呼び出しの BedrockInvocationError はそのまま伝播し、
        # アプリケーション層で再試行しない(§4.1: invoke は 1 回だけ呼ばれる)
        call_count = 0

        def failing_invoke(data, media_type):
            nonlocal call_count
            call_count += 1
            raise BedrockInvocationError("model invocation failed")

        with pytest.raises(BedrockInvocationError) as exc_info:
            summarize(IMAGE, failing_invoke)
        assert exc_info.value.code == "BEDROCK_ERROR"
        assert call_count == 1

    def test_4_1_no_retry_on_invalid_model_output(self):
        # §4.1: JSON パース失敗時の再生成も行わない(invoke は 1 回だけ)
        call_count = 0

        def non_json_invoke(data, media_type):
            nonlocal call_count
            call_count += 1
            return "not json"

        with pytest.raises(InvalidModelOutputError):
            summarize(IMAGE, non_json_invoke)
        assert call_count == 1
