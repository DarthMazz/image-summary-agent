# レビュー対象: T-3 Bedrock クライアントの抽象化 / 1回目

対象成果物: `src/image_summary_agent/config.py`, `src/image_summary_agent/bedrock.py`, `tests/test_config.py`, `tests/test_bedrock.py`

errors.py / validation.py / test_validation.py は T-2 でレビュー済み。git 上で HEAD(a93b265)から変更されていないことを確認した。parsing / summarizer / cli / app は次タスク以降のスコープのため対象外(スコープ外の先行実装がないことも確認済み)。

## 判定: 合格

must 指摘は 0 件(should 2 件、備考 2 件)。spec §2 / §4 / §4.1 / §6 / E-8 / AC-11 / AC-12、design §3.1 / §3.3 / §3.4 / §4 との照合、およびレビュアー自身によるテスト実行(38 件全通過、AWS 認証情報なし環境での再実行を含む)をすべて通過した。

## AC / spec カバレッジ表(T-3 スコープ内)

| 項目 | 内容 | 実装 | テスト | 備考 |
|---|---|---|---|---|
| spec §2 | ModelInvoker シグネチャ `(bytes, str) -> str`、戻り値はモデルの生テキスト | ○ | ○ | `bedrock.py:20` の型エイリアス、クロージャの実引数・戻り値をテストが検証(png / jpeg 両方) |
| spec §4 / E-8 / AC-11 | boto3 例外(`ClientError` / `BotoCoreError`)→ `BEDROCK_ERROR` | ○ | ○ | `bedrock.py:66-69`。両例外クラスをテスト。`from exc` で原因を保持 |
| spec §4 | レスポンスから先頭のテキストブロックを取り出せない → `BEDROCK_ERROR` | ○ | ○ | `bedrock.py:70-76` で `KeyError` / `IndexError` / `TypeError` を捕捉。テストは output 欠落・message 欠落・content 欠落・空リスト・先頭ブロック非テキストの 5 ケースをパラメタライズ |
| spec §4.1 / AC-11 | アプリケーション層で再試行しない | ○ | ○ | 実装に再試行ループなし。テストが `converse.call_count == 1` を失敗時・成功時の両方で検証(実装追従ではなく振る舞いの検証になっている) |
| spec §6 | 既定値 `ap-northeast-1` / `jp.amazon.nova-2-lite-v1:0` | ○ | ○ | `config.py:14-15`。テストは期待値を spec からリテラルで再定義しており、実装定数の丸写しではない |
| spec §6 | `AGENT_REGION` / `AGENT_MODEL_ID` による上書き、未設定・空文字時は既定値 | ○ | ○ | `config.py:36-37` の `or` 判定。未設定・空文字・片方のみ・両方の 4 パターンをテスト |
| AC-12 | AWS 認証情報なしでテスト実行可能 | ○ | ○ | `boto3.client` をモック。autouse フィクスチャで AWS 系環境変数を除去。レビュアーが `env -i`(HOME・認証ファイルも無効化)で再実行し 38 件全通過を確認 |
| design §3.4 | `converse` 呼び出し形式(image ブロック + text ブロック、`modelId`) | ○ | −(注1) | design の記載と完全一致。`fmt` 導出は `MEDIA_TYPE_TO_FORMAT`(png / jpeg) |
| design §3.4 | `SUMMARY_PROMPT` の 4 要件 | ○ | −(注1) | JSON のみ・前後に説明文なし / summary 日本語 2〜4 文 / text は空文字フォールバック / tags 日本語 3〜7 個 — すべて含まれる |

注1: converse のリクエスト形式とプロンプト文言は design 由来の実装詳細であり、spec のみを入力とする tester のスコープ外。テスト欠落とはみなさない。

## 自分で実行した検証

1. `.venv/bin/python -m pytest tests/ -v` — **38 passed**(test_bedrock 11 件、test_config 6 件、test_validation 21 件)
2. `env -i HOME=/nonexistent AWS_SHARED_CREDENTIALS_FILE=/nonexistent/creds AWS_CONFIG_FILE=/nonexistent/config ...` で再実行 — **38 passed**。AWS 認証情報・設定ファイル・シェル環境が一切ない状態でも通過(AC-12)
3. `git status` / `git diff` — errors.py / validation.py / test_validation.py は HEAD から無変更。スコープ外モジュール(parsing / summarizer / cli / app)の先行実装なし
4. 認証情報ハードコードの目視検査 — なし。`boto3.client("bedrock-runtime", region_name=...)` のみで、キー・トークン類の埋め込みは存在しない
5. docs の未コミット差分の確認 — spec §4(BEDROCK_ERROR の発生条件へのレスポンス構造不一致の追記)・§6(環境変数列の追加)、design §3.4(同追記)。いずれも「仕様を先に更新してから実装する」原則に沿った改訂で、実装・テストと整合している

## 指摘事項

1. **[should]** `src/image_summary_agent/bedrock.py:52` — `fmt = MEDIA_TYPE_TO_FORMAT[media_type]` は、対応外の media_type が渡された場合に型なしの `KeyError` を漏らす。現状はバリデーション層通過後の `ImageInput` からしか呼ばれない前提のため実害はないが、`ModelInvoker` は公開シグネチャ `(bytes, str) -> str` であり、防御的に `UnsupportedImageFormatError` へ変換するか、少なくとも前提条件をコメント・docstring に明記すると堅牢になる。修正の方向性: `MEDIA_TYPE_TO_FORMAT.get()` + 明示的な raise、または try/except 節の中へ移動しない形での前置きチェック。
2. **[should]** docs の T-3 関連改訂(spec §4 / §6、design §3.4)が未コミットの working tree 変更のまま残っている。実装・テストの正当性の根拠がこの改訂に依存しているため、T-3 の PR に必ず同梱してコミットすること(コミット漏れがあると、リポジトリ上の spec とテストが矛盾する)。

## 備考(指摘ではない)

- `ModelInvoker` 型エイリアスは現在 `bedrock.py` にのみ定義されている。design §3.4 は summarizer について「AWS SDK を import しない」と規定しているため、T-5 実装時に `from .bedrock import ModelInvoker` とすると boto3 を推移的に import してしまう。T-5 では summarizer 側にエイリアスを独立定義する(または AWS 非依存のモジュールへ移す)こと。
- `make_bedrock_invoker` は呼び出し時点で `boto3.client` を即時生成する。boto3 のクライアント生成は認証情報を遅延解決するため AC-12 上の問題はなく、テストもこの生成をモックで捕捉できている。

## 良かった点

- test_config.py が期待値(既定リージョン・モデル ID)を実装から import せず spec のリテラルとして再定義しており、実装追従(実装出力の丸写し)を避けている。
- §4.1「再試行しない」を `converse.call_count == 1` という観測可能な振る舞いとして検証しており、AC-11 のテストとして適切。
- レスポンス構造不一致の 5 ケース(キー欠落 3 種・空リスト・先頭ブロック非テキスト)のパラメタライズが spec §4 の「先頭のテキストブロックを取り出せない」を網羅的にカバーしている。
- 例外変換で `from exc` により原因例外を保持しており、握り潰しがない。
