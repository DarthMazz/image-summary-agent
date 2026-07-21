# レビュー — T-6(AgentCore HTTP エントリポイント)/ 1回目

- **レビュー回数**: 1 回目(差し戻し 0 回)
- **対象**: `src/image_summary_agent/app.py`(新規)、`tests/test_app.py`(新規)
- **根拠**: `docs/spec.md`(§3.2 / §3.3 / §3.4 / §3.5 / §4 / S-2 / S-6 / E-3 / E-5 / E-6 / E-7 / E-8 / AC-6 / AC-10 / AC-12)、`docs/design.md`(§1 / §2 / §3.4 app.py 節)
- **前提確認**: `git status` により、HEAD からの差分は未追跡の `app.py` / `test_app.py` のみで、既存モジュール・既存テストは無変更であることを確認した。

## 判定: 合格

must の指摘は 0 件(should 0 件、備考 2 件)。app.py は design §3.4 の規定と構造的に一致し、境界層責務(入力の受け取り + 例外 → エラー JSON 変換)を逸脱していない。tests/test_app.py は spec の振る舞いから起こされ、AWS 認証情報なしで通り、判別を `code` で行っている。レビュアー自身によるテスト実行(82 件全通過、AWS 認証情報を外した環境での再実行を含む)を通過した。

## AC / spec カバレッジ表(T-6 で app.py が責務を負う項目)

| 項目 | 内容 | 実装 | テスト | 備考 |
|---|---|---|---|---|
| AC-6 / E-5 | 不正 Base64 → `INVALID_BASE64` | ○ | ○ | `test_e5_ac6_invalid_base64`。`load_image_from_payload` 経由 |
| AC-10 / S-6 | CLI 経路と HTTP 経路が同一構造の JSON | ○ | ○ | `test_s6_ac10_same_image_same_structure`。同一 stub invoker を cli / app 双方に注入し、キー集合と内容の一致を検証 |
| AC-12 / NFR-5 | 全テストが AWS 認証情報なしで実行可能 | ○ | ○ | `make_bedrock_invoker` を app 名前空間側で monkeypatch。import 時に boto3 client を生成しない設計。認証情報を外した環境で 82 件全通過を確認 |
| §3.5 / AC-3(HTTP 側) | デコード後 5,242,880 は成功 / 5,242,881 は `IMAGE_TOO_LARGE` | ○ | ○ | `TestSizeBoundary` 2 件。デコード後バイト長で判定 |
| S-2 | HTTP で JPEG を要約 → 同一構造 | ○ | ○ | `test_s2_http_jpeg_returns_three_fields`、型検証 `test_3_3_output_structure_types` |
| §3.2 | media_type `image/png` も対応 | ○ | ○ | `test_3_3_png_media_type_also_supported` |
| E-3 | 非対応 media_type → `UNSUPPORTED_FORMAT` | ○ | ○ | `test_e3_unsupported_media_type` |
| E-6 / §4.2 | 非 JSON 出力 → `INVALID_MODEL_OUTPUT`(生出力包含) | ○ | ○ | `test_e6_...`。`raw in message` も検証(§4.2-4 必須) |
| E-7 | フィールド欠落 → `INVALID_MODEL_OUTPUT` | ○ | ○ | `test_e7_missing_field_...` |
| E-8 / AC-11(HTTP 側) | 呼び出し例外 → `BEDROCK_ERROR`(再試行しない) | ○ | ○ | `test_e8_bedrock_invocation_error`。境界層が `ImageSummaryError` を捕捉しエラー JSON へ変換 |
| §4 補足 | `media_type` 欠落=`UNSUPPORTED_FORMAT` / `image_base64` 欠落=`INVALID_BASE64` | ○ | ○ | `test_4_media_type_missing_*` / `test_4_image_base64_missing_*` |
| design §3.4 | `app = BedrockAgentCoreApp()` / `@app.entrypoint def invoke(payload: dict) -> dict` / `__main__` で `app.run()` | ○ | ○ | 擬似コードと一致。`invoke` が直接呼べることをテストが実証 |

## 照合結果の要点

1. **設計適合**: app.py は design §3.4 の擬似コードと構造的に一致。`try: load_image_from_payload → summarize(make_bedrock_invoker(Config.from_env())) → to_dict()` / `except ImageSummaryError: to_error_dict()`。過不足なし。

2. **境界層責務の遵守**: app.py は検証・要約・解釈のロジックを一切持たず、`validation` / `summarizer` / `bedrock` / `errors` を共有(FR-3, design §1)。捕捉対象を `ImageSummaryError` に限定しており、validation の型付き例外・bedrock の `BedrockInvocationError` 変換という設計と整合。

3. **AC-10(CLI/HTTP 同一構造)**: 成功時に app は `SummaryResult.to_dict()` を返し、CLI も同じ `to_dict()` を JSON 化して出力。テストは同一 stub invoker・同一画像バイト列で両経路を実行し `cli_result == http_result` を確認しており、実装出力をそのまま期待値化した追従テストではなく「両経路の一致」という spec の振る舞いを検証している。

4. **HTTP のシリアライズ**: spec §3.3 の「非 ASCII を非エスケープ」は CLI 固有要件。HTTP は dict を返し、シリアライズは `BedrockAgentCoreApp` に委ねる(design §3.4)ため、app.py 側で `json.dumps` しないのは仕様どおり。

5. **スコープ外の追加なし**: app.py に仕様外の分岐・機能はない。

## 自分で実行した検証

1. `.venv/bin/python -m pytest tests/ -q` — **82 passed**(test_app 13 件、既存 69 件)
2. `env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN -u AWS_PROFILE .venv/bin/python -m pytest tests/ -q` — **82 passed**。AWS 認証情報を外した環境で全通過(AC-12)。app モジュール import 時(`app = BedrockAgentCoreApp()`)にも認証情報を要求しないことを確認。

## 指摘事項

なし(must 0 件、should 0 件)。

## 備考(指摘外)

1. **未捕捉例外の扱い**: `invoke` は `ImageSummaryError` のみ捕捉する(design §3.4 どおり)。`make_bedrock_invoker` が boto3 client 生成時に送出しうる非業務例外や、payload が dict でない場合の `AttributeError` 等はトレースバックのまま漏れる。spec §4 はこれらを規定しておらず設計に準拠しているため指摘としないが、扱いを定めるなら先に spec への追記が必要(CLAUDE.md「仕様に不足があればまず仕様を更新する」)。
2. **monkeypatch の差し替え箇所**: テストは `image_summary_agent.app.make_bedrock_invoker` を差し替えており、app.py の `from .bedrock import make_bedrock_invoker` という import 形式に依存する(cli.py と同じ作法)。autouse フィクスチャで全テストに適用され、boto3 クライアント生成に到達しないことを確認済み。将来 import 形式を変える場合はテストの差し替え先も追従が必要。

## 良かった点

- app.py が design §3.4 の擬似コードに忠実で、境界層に検証・要約ロジックの重複がなく、CLI と完全にロジックを共有している(FR-3)。
- AC-10 を「同一 stub invoker を両経路に注入し出力一致を確認」という形で検証しており、片方の実装出力を写した追従テストになっていない。
- エラー判定を `code` で行い `message` 文言に依存しない(spec §4 補足)。唯一 E-6 のみ §4.2-4 が要求する生出力包含を `raw in message` で検証しており、message 内容を規定する箇所とそうでない箇所を正しく区別している。
- 境界値(§3.5)を HTTP 経路でちょうど / +1 の両方でカバー。
- autouse フィクスチャで全テストの実 Bedrock 呼び出しを遮断しており、個別テストの書き漏らしで実 AWS に到達する余地がない。
