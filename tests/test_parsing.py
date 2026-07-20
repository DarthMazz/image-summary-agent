"""T-4 要約コア: モデル出力の解釈のテスト。

根拠: docs/spec.md §3.3, §4, §4.2, S-3, S-5, E-6, E-7,
AC-1, AC-2, AC-7, AC-8, AC-9, AC-12。

AC-12: 本テストは AWS 認証情報を一切必要としない。
"""

import json

import pytest

from image_summary_agent.errors import InvalidModelOutputError
from image_summary_agent.parsing import parse_model_output

VALID_PAYLOAD = {
    "summary": "会議室のホワイトボードに棒グラフが描かれている。右上に赤字の書き込みがある。",
    "text": "Q3 目標達成",
    "tags": ["ホワイトボード", "グラフ", "会議"],
}


class TestParseValidOutput:
    """正常系(AC-1, S-3/AC-2)。"""

    def test_ac1_valid_json_returns_all_three_fields(self):
        # AC-1: summary / text / tags の 3 フィールドが揃った結果が返る
        result = parse_model_output(json.dumps(VALID_PAYLOAD, ensure_ascii=False))
        assert result.summary == VALID_PAYLOAD["summary"]
        assert result.text == VALID_PAYLOAD["text"]
        assert result.tags == VALID_PAYLOAD["tags"]

    def test_ac1_to_dict_matches_spec_3_3_structure(self):
        # AC-1 / §3.3: 成功時出力 JSON と同一構造の dict
        result = parse_model_output(json.dumps(VALID_PAYLOAD, ensure_ascii=False))
        assert result.to_dict() == VALID_PAYLOAD

    def test_s3_ac2_empty_text_is_preserved_as_empty_string(self):
        # S-3 / AC-2: 読み取れる文字がない場合 text は ""(null やキー欠落にしない)
        payload = {"summary": "文字のない風景写真。", "text": "", "tags": ["風景", "空", "山"]}
        result = parse_model_output(json.dumps(payload, ensure_ascii=False))
        assert result.text == ""
        assert result.to_dict()["text"] == ""
        assert "text" in result.to_dict()


class TestCodeFence:
    """コードフェンス剥がし(§4.2-1, S-5, AC-8)。"""

    def test_s5_ac8_json_fence_is_stripped(self):
        # S-5 / AC-8: ```json ... ``` のフェンスを剥がして解釈する
        raw = '```json\n{"summary":"机の上の写真。","text":"memo","tags":["a","b","c"]}\n```'
        result = parse_model_output(raw)
        assert result.summary == "机の上の写真。"
        assert result.text == "memo"
        assert result.tags == ["a", "b", "c"]

    def test_ac8_plain_fence_is_stripped(self):
        # §4.2-1: ``` ... ```(言語指定なし)も剥がして解釈する
        raw = '```\n{"summary":"机の上の写真。","text":"memo","tags":["a","b","c"]}\n```'
        result = parse_model_output(raw)
        assert result.to_dict() == {
            "summary": "机の上の写真。",
            "text": "memo",
            "tags": ["a", "b", "c"],
        }


class TestInvalidJson:
    """JSON として解釈できない出力(§4.2-3/4, E-6, AC-7)。"""

    def test_e6_ac7_non_json_raises_invalid_model_output(self):
        # E-6 / AC-7: 非 JSON は INVALID_MODEL_OUTPUT
        raw = "これは JSON ではない"
        with pytest.raises(InvalidModelOutputError) as exc_info:
            parse_model_output(raw)
        assert exc_info.value.code == "INVALID_MODEL_OUTPUT"
        # §4.2-4: message に生出力が含まれる(握り潰さない)
        assert raw in str(exc_info.value)

    def test_ac7_message_contains_first_500_chars_of_long_raw_output(self):
        # §4.2-4: 生出力の「先頭 500 文字」を含める(500 文字超は切り詰め)
        head = "x" * 500
        tail_marker = "TAIL_MARKER_BEYOND_500"
        raw = head + tail_marker
        with pytest.raises(InvalidModelOutputError) as exc_info:
            parse_model_output(raw)
        message = str(exc_info.value)
        assert raw[:500] in message
        # 先頭 500 文字「のみ」を含める: 500 文字より後ろの部分は含まれない
        assert tail_marker not in message

    def test_ac7_short_raw_output_is_fully_included(self):
        # §4.2-4: 500 文字未満の生出力はそのまま message に含まれる
        raw = "not-json-at-all"
        with pytest.raises(InvalidModelOutputError) as exc_info:
            parse_model_output(raw)
        assert raw in str(exc_info.value)


class TestMissingFields:
    """フィールド欠落(§4.2-3, E-7, AC-9)。"""

    @pytest.mark.parametrize(
        "missing_field",
        ["summary", "text", "tags"],
    )
    def test_e7_ac9_missing_field_raises_invalid_model_output(self, missing_field):
        # E-7 / AC-9: summary / text / tags のいずれかが欠落 → INVALID_MODEL_OUTPUT
        payload = dict(VALID_PAYLOAD)
        del payload[missing_field]
        raw = json.dumps(payload, ensure_ascii=False)
        with pytest.raises(InvalidModelOutputError) as exc_info:
            parse_model_output(raw)
        assert exc_info.value.code == "INVALID_MODEL_OUTPUT"
        # §4.2-4: message に生出力の先頭 500 文字が含まれる
        assert raw[:500] in str(exc_info.value)

    def test_ac9_top_level_array_is_treated_as_missing_fields(self):
        # §4.2-3: トップレベルが JSON オブジェクトでない(配列)場合も同様に扱う
        raw = '["summary", "text", "tags"]'
        with pytest.raises(InvalidModelOutputError) as exc_info:
            parse_model_output(raw)
        assert exc_info.value.code == "INVALID_MODEL_OUTPUT"
        assert raw[:500] in str(exc_info.value)

    def test_ac9_top_level_string_is_treated_as_missing_fields(self):
        # §4.2-3: トップレベルが JSON 文字列の場合も同様に扱う
        raw = '"just a json string"'
        with pytest.raises(InvalidModelOutputError) as exc_info:
            parse_model_output(raw)
        assert exc_info.value.code == "INVALID_MODEL_OUTPUT"
        assert raw[:500] in str(exc_info.value)
