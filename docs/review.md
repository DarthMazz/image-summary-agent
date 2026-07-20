# レビュー対象: T-5 CLI エントリポイント / 1回目

対象成果物: `src/image_summary_agent/cli.py`(`main(argv) -> int`)、`tests/test_cli.py`(12 件)

errors / validation / config / bedrock / parsing / summarizer と既存テスト 57 件は T-2〜T-4 でレビュー済み。`git status` で HEAD(846b5a4)からの差分が `docs/spec.md`(§3.1 への 1 行追記、備考 2 参照)と未追跡の `cli.py` / `test_cli.py` のみであり、既存モジュール・既存テストが無変更であることを確認した。app.py(T-6)は未実装であることも確認済み。

## 判定: 合格

must 指摘は 0 件(should 0 件、備考 3 件)。spec §3.1 / §3.3 / §3.4、S-1、E-1 / E-1b / E-2 / E-4、E-6(CLI 側)、AC-4 / AC-5 / AC-12、design §3.3 / §3.4 / §6 との照合、およびレビュアー自身によるテスト実行(69 件全通過、`env -i` での再実行を含む)と CLI の手動実行検証をすべて通過した。

## AC / spec カバレッジ表(T-5 スコープ内)

| 項目 | 内容 | 実装 | テスト | 備考 |
|---|---|---|---|---|
| §3.1 | 引数は画像ファイルパス 1 つ(argparse) | ○ | ○ | `cli.py:30-41`。positional 1 個のみ定義 |
| §3.1 | 引数の過不足は argparse 既定(usage を stderr、終了コード 2、エラー JSON の対象外) | ○ | ○ | 0 個・2 個の双方で `SystemExit(2)` と usage を検証。stderr が JSON でないことも別テストで確認 |
| §3.3 / S-1 / AC-1 | 成功時: `summary` / `text` / `tags` の JSON を stdout、終了コード 0 | ○ | ○ | `cli.py:63-64`。キー集合・型・stderr 空をテスト。レビュアーもリダイレクトで stdout/stderr の分離を確認 |
| §3.3 | 非 ASCII をエスケープしない(`ensure_ascii=False`) | ○ | ○ | 日本語がそのまま出力され `\u` を含まないことをアサート |
| §3.4 | エラー JSON `{"error": {"code", "message"}}` を stderr、終了コード 1 | ○ | ○ | `cli.py:57-62`。成功時と同形式(`ensure_ascii=False, indent=2`)。`_read_error` が構造を毎回検証 |
| E-1 / AC-5 | 存在しないパス → `IMAGE_NOT_FOUND`、終了コード 1 | ○ | ○ | stdout が空であることも検証。レビュアーの手動実行でも exit=1 を確認 |
| E-1b | `.png` 名のディレクトリ → `IMAGE_NOT_FOUND`(OS 例外を漏らさない) | ○ | ○ | 手動実行でも確認 |
| E-2 / AC-4 | `.gif` → `UNSUPPORTED_FORMAT` | ○ | ○ | 手動実行でも exit=1 を確認 |
| E-4 | 5,242,881 bytes → `IMAGE_TOO_LARGE`(CLI 経路) | ○ | ○ | 境界値そのもの(5,242,880 許可)は T-2 の validation テストでカバー済み |
| E-6 / AC-7(CLI 側) | 非 JSON のモデル出力 → `INVALID_MODEL_OUTPUT`、終了コード 1 | ○ | ○ | スタブ invoker で「これは JSON ではない」を返して検証 |
| AC-12 / NFR-5 | AWS 認証情報なしで実行可能 | ○ | ○ | autouse フィクスチャで `cli.make_bedrock_invoker` を差し替え。`env -i` での全件通過をレビュアーが確認 |
| design §3.3 | `main(argv: list[str] \| None = None) -> int` | ○ | ○ | シグネチャ一致。テストは戻り値で終了コードを検証 |
| design §3.4 | 処理手順 `load_image_from_path` → `summarize(make_bedrock_invoker(Config.from_env()))` | ○ | — | `cli.py:55-56`。設計どおり |
| design §3.4 / §6 | `sys.exit` 非使用・終了コードは戻り値・`__main__` ガードで `sys.exit(main())` | ○ | ○ | `cli.py:67-68`。argparse 内部の `SystemExit(2)` は spec §3.1 が明示的に許容 |
| design §6 | argparse 採用(標準ライブラリのみ) | ○ | — | 追加依存なし |

(AC-10 / S-6 の CLI–HTTP 一致は app.py と対で検証するものであり T-6 スコープ)

## 自分で実行した検証

1. `.venv/bin/python -m pytest tests/ -v` — **69 passed**(test_cli 12 件、既存 57 件)
2. `env -i HOME=... PATH=/usr/bin:/bin .venv/bin/python -m pytest tests/ -q` — **69 passed**。AWS 認証情報・AWS 系環境変数なしで全通過(AC-12)
3. CLI 手動実行(実 Bedrock は不使用):
   - 存在しないパス → `IMAGE_NOT_FOUND` の JSON、exit=1
   - `.gif` → `UNSUPPORTED_FORMAT` の JSON、exit=1
   - `.png` 名のディレクトリ → `IMAGE_NOT_FOUND` の JSON、exit=1
   - 引数 0 個 / 2 個 → usage を stderr、exit=2(エラー JSON なし)
   - リダイレクト分離により、エラー JSON が stderr に出て stdout が 0 バイトであることを確認(混線なし)

## 指摘事項

なし(must 0 件、should 0 件)。

## 備考(指摘外)

1. **未捕捉例外の扱い**: `main` は `ImageSummaryError` のみ捕捉する(design §3.4 どおり)。存在するが読み取り権限のない `.png` 等では `read_bytes()` の `PermissionError` がトレースバックのまま漏れる。spec §4 はこのケースを規定しておらず設計にも準拠しているため指摘としないが、扱いを定めるなら先に spec への追記が必要(CLAUDE.md「仕様に不足があればまず仕様を更新する」)。
2. **spec §3.1 の追記が未コミット**: 「引数の過不足は argparse 既定に委ねる」の 1 行が作業ツリー上の未コミット変更として存在する(`git diff docs/spec.md`)。本レビューは作業ツリー版 spec を基準とした。T-5 の PR に含めてコミットすること。
3. **monkeypatch の差し替え箇所**: テストは `image_summary_agent.cli.make_bedrock_invoker` を差し替えており、cli.py の `from .bedrock import make_bedrock_invoker` という import 形式に依存する。autouse フィクスチャで全テストに適用され、現状の実装では boto3 クライアント生成にも到達しないことを確認済み。将来 cli.py の import 形式を変える場合はテストの差し替え先も追従が必要。

## 良かった点

- 境界層の責務(入力受け取りと例外→JSON/終了コード変換のみ)が design §1 どおりに保たれており、cli.py に検証・要約ロジックの重複がない。
- エラー JSON の出力が成功時と同一の `json.dumps(..., ensure_ascii=False, indent=2)` 形式で統一されている。
- テストが `code` フィールドのみで判別し `message` 文言に依存しない(spec §4 補足の遵守)。期待値はすべて spec の規定(キー集合・終了コード・出力先)から導出されており、実装出力の写しになっていない。
- 引数過不足(exit 2)がエラー JSON 経路(exit 1)と混ざらないことを負のテスト(stderr が JSON でない)まで含めて検証している。
- 全テストが autouse フィクスチャで実 AWS 呼び出しを遮断しており、個別テストの書き漏らしで実 Bedrock に到達する余地がない。
