# レビュー — T-8(実動作確認で見つかった不具合の修正)/ 2 回目

- **レビュー回数**: 2 回目(差し戻し 1 回)
- **対象**: ブランチ `fix/t8-client-init-error` の HEAD(9c57cb1)からの未コミットの変更すべて(未追跡の `uv.lock` を含む)
- **根拠**: `docs/spec.md`(§4、E-8、E-9、§6.1、AC-1〜AC-15)、`docs/design.md`(§3.4、§5、§6)

## 判定: 合格

must 0 件、should 1 件。

前回の must(モデル呼び出し時の一部の例外が `BEDROCK_ERROR` にならない)は解消した。design §3.4、実装、テストの 3 つが spec §4 / AC-11 と一致している。退行はない。

## 前回の指摘 1 の確認

実際の boto3 と localhost の偽サーバーで、前回漏れた条件をすべて再実行した。

| 条件 | 前回 | 今回 |
|---|---|---|
| `credential_process` の更新時の出力が JSON でない(CLI) | `JSONDecodeError` が漏れる | `BEDROCK_ERROR`、終了コード 1 |
| ContentBlock に複数のメンバーがある | `ResponseParserError` が漏れる | `BEDROCK_ERROR` |
| 応答本文が UTF-8 でない | `UnicodeDecodeError` が漏れる | `BEDROCK_ERROR` |
| 応答の JSON がオブジェクトでない(200 / 403) | `AttributeError` が漏れる | `BEDROCK_ERROR` |
| `output` や `content` の型が違う | `AttributeError` / `TypeError` が漏れる | `BEDROCK_ERROR` |
| 応答内の Base64 が不正 | `binascii.Error` が漏れる | `BEDROCK_ERROR` |

不正な応答の各条件は、CLI と HTTP(`POST /invocations`)の両方で確認した。HTTP は 200 と spec §3.4 の形式のエラー JSON を返す。どちらもモデル呼び出しは 1 回だった(boto3 の試行回数を 1 に設定して計測)。

## AC カバレッジ表

| AC | 実装 | テスト | 備考 |
|---|---|---|---|
| AC-1〜AC-10 | ○ | ○ | 退行なし。HEAD のテスト 82 件が変更後の `src/` で全件成功 |
| AC-11 | ○ | ○ | 型を限定せずに変換する。2 つの型以外の例外と、呼び出しが 1 回であることを invoker / CLI / HTTP で確認している |
| AC-12 | ○ | ○ | AWS の環境変数がなく、HOME が空の環境で 110 件成功 |
| AC-13 | ○ | ○ | 退行なし |
| AC-14 / E-9 | ○ | ○ | CLI / HTTP の双方。差し替えた例外 5 種と、実際の boto3 での生成失敗 2 種 |
| AC-15 / §6.1 | ○ | ○ | 必須依存だけを入れた新しい環境で `awscrt` 0.38.3 を import できた |

## 指摘事項

### 1. [should] `text` が文字列でない応答では、まだ例外が漏れる

- **対象**: `src/image_summary_agent/bedrock.py` 76〜82 行目
- **内容**: 応答の `content[0].text` が数値やオブジェクトの場合、boto3 は型を検査せずにそのまま返す。invoker も文字列以外を返し、`parsing.py` の `raw.strip()` で `AttributeError` になる。CLI はトレースバック、HTTP は 500 になることを偽サーバーで再現した。前回のレビューでは見落としていた。
- **must としない理由**: Bedrock の API 定義では `text` は文字列で、起きるのはサービスや中継が定義に反した応答を返した場合だけ。boto3 は例外を送出しておらず、spec §4 もこの場合を明記していないため、受け入れ基準への明確な違反とは言えない。
- **修正の方向性**: 取り出した値が `str` でなければ `BedrockInvocationError` にする。対応する場合は、先に design §3.4 の「構造不一致」に「文字列でない」を加える。

## 自分で実行した検証

| 検証 | 結果 |
|---|---|
| `pytest tests/ -v`(Python 3.14.0) | 110 件成功 |
| 同上、AWS の環境変数なし・空の HOME | 110 件成功 |
| Python 3.12.12 の新しい環境(`uv sync --locked --extra dev`) | 110 件成功 |
| HEAD のテストを変更後の `src/` で実行 | 82 件成功(退行なし) |
| 変更後のテストを HEAD の `src/` で実行 | 26 件失敗、84 件成功。失敗は追加した E-8 / E-9 のテスト全 26 件 |
| `converse` の捕捉だけを前回の 2 つの型に戻して実行 | 7 件失敗、103 件成功。失敗は今回追加した E-8 / AC-11 のテスト全 7 件 |
| `uv lock --check` | 整合している(28 パッケージ) |
| 通常の失敗(認証情報なし、接続不可、TLS エラー、4xx / 5xx、応答の切断) | 前回と同じく `BEDROCK_ERROR` |
| `aws login` の期限切れキャッシュからの更新(偽サーバー) | 更新されて要約まで成功 |

AC-15 のテスト 2 件が修正前の依存で失敗することは前回確認した。`pyproject.toml` は前回から同じ内容のため、今回は再実行していない。実際の AWS は呼び出していない。

## 設計・スコープの確認

- `try` の範囲は、生成時が `boto3.client(...)`、呼び出し時が `client.converse(...)` の各 1 呼び出しだけで、design §3.4 と一致する。
- 境界層(`cli.py` / `app.py`)は無変更で、仕様にない機能の追加はない。
- 元の例外は `raise ... from exc` で保持され、メッセージにも含まれるため、原因を追える。

## 備考(指摘外)

- README の「ステータス」は T-8 の内容として生成時の例外だけを挙げている。誤りではないが、呼び出し時の例外も対象になったことを書き足すとよい。
- README の「実際の Bedrock で PNG 1 枚の要約に成功(2026-12-31)」は、AWS を呼び出さない条件のため未確認。
- `isolated_aws` と例外の一覧が `test_cli.py` と `test_app.py` で重複している。`conftest.py` にまとめる余地がある。
