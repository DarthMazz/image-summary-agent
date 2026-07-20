# レビュー対象: T-4 要約コアロジック / 1回目

対象成果物: `src/image_summary_agent/parsing.py`(`parse_model_output` / `SummaryResult`)、`src/image_summary_agent/summarizer.py`(`summarize`)、`tests/test_parsing.py`(13 件)、`tests/test_summarizer.py`(6 件)

errors / validation / config / bedrock と既存テスト 38 件は T-2 / T-3 でレビュー済み。git status で HEAD(456070d)から無変更であることを確認した。cli / app は次タスクのスコープであり、先行実装がないことも確認済み(`src/image_summary_agent/` に cli.py / app.py は存在しない)。

## 判定: 合格

must 指摘は 0 件(should 1 件、備考 3 件)。spec §2 / §3.3 / §4 / §4.1 / §4.2、S-3 / S-5、E-6 / E-7 / E-8、AC-1 / 2 / 7 / 8 / 9 / 11 / 12、design §3.1 / §3.3 / §3.4 との照合、およびレビュアー自身によるテスト実行(57 件全通過、AWS 認証情報なし環境での再実行を含む)・境界値のワンライナー検証をすべて通過した。

## AC / spec カバレッジ表(T-4 スコープ内)

| 項目 | 内容 | 実装 | テスト | 備考 |
|---|---|---|---|---|
| spec §2 | 要約コアは `(bytes, str) -> str` のモデル呼び出し関数を注入され、`(画像バイト列, media_type)` で呼ぶ | ○ | ○ | `summarizer.py:35`。テストが実引数 `(IMAGE.data, IMAGE.media_type)` と呼び出し回数を検証 |
| §4.2-1 / S-5 / AC-8 | コードフェンス(```json / ```)を剥がして解釈 | ○ | ○ | `parsing.py:33-40`。```json / ``` の両方をテスト。parsing 単体と summarize 経由の双方でカバー |
| §4.2-2/3 / E-6 / AC-7 | JSON 解釈不能 → `INVALID_MODEL_OUTPUT` | ○ | ○ | `parsing.py:66-69`。code と生出力包含の両方をアサート |
| §4.2-3 / E-7 / AC-9 | `summary` / `text` / `tags` の欠落 → `INVALID_MODEL_OUTPUT` | ○ | ○ | 3 フィールドをパラメタライズして各個に欠落を検証 |
| §4.2-3(改訂)| トップレベルが JSON オブジェクトでない場合も欠落と同様に扱う | ○ | ○ | `parsing.py:71-72`。配列・文字列の 2 ケースをテスト(数値もエラーになることをレビュアーが追加検証) |
| §4.2-4 / AC-7 | message に生出力の先頭 500 文字を含める(握り潰さない) | ○ | ○ | `raw[:500]`。500 文字ちょうど+超過分のケースで「先頭 500 文字を含み、501 文字目以降を含まない」ことをテスト。off-by-one なし(レビュアーも 500/510 文字で検証) |
| §3.3 / AC-1 | `summary` / `text` / `tags` の揃った結果、`to_dict` が §3.3 と同一構造 | ○ | ○ | `SummaryResult.to_dict()` を spec のペイロードと突き合わせ |
| S-3 / AC-2 | `text` が `""` でもそのまま通す(null・キー欠落にしない) | ○ | ○ | 空文字を保持し `"text"` キーが存在することをアサート |
| §4.1 / E-8 / AC-11 | invoke の例外は捕捉せず伝播、再試行・再生成しない | ○ | ○ | `summarize` は try/except なし。テストが `BedrockInvocationError` 伝播と `call_count == 1` を、パース失敗時の再生成なし(`call_count == 1`)も検証 |
| AC-12 / NFR-5 | AWS 認証情報なしでテスト可能、summarizer は AWS SDK を import しない | ○ | ○ | `ModelInvoker` は `TYPE_CHECKING` 下でのみ参照。レビュアーが単体 import 後の `sys.modules` に boto3/botocore が無いことを確認 |
| design §3.1 | `SummaryResult` は frozen dataclass + `to_dict` | ○ | ○ | シグネチャ・フィールド名とも design と一致 |
| design §3.3 | `parse_model_output(raw: str) -> SummaryResult` / `summarize(image, invoke) -> SummaryResult` | ○ | ○ | 一致 |

## 自分で実行した検証

1. `.venv/bin/python -m pytest tests/ -v` — **57 passed**(test_parsing 13 件、test_summarizer 6 件、既存 38 件)
2. `env -i HOME=/nonexistent AWS_SHARED_CREDENTIALS_FILE=... AWS_CONFIG_FILE=...` で再実行 — **57 passed**。AWS 認証情報・設定ファイルなしで通過(AC-12)
3. AWS SDK 非依存の検査 — 新規プロセスで `image_summary_agent.summarizer` を import し、`sys.modules` に boto3 / botocore / `image_summary_agent.bedrock` が一切ロードされないこと、その状態で `summarize` がフェイク invoker で動作することを確認(design §3.4)
4. 境界・端ケースのワンライナー検証 — フェンスなし素の JSON / ```json フェンス / ``` フェンス / フェンス前後の空白 / json タグ直後に改行なし: いずれも正常解釈。フェンス内非 JSON / 閉じフェンスなし / 空文字列 / ``` のみ / `````` のみ: いずれも `INVALID_MODEL_OUTPUT`(未捕捉例外の漏れなし)。トップレベル配列・文字列・数値: いずれも `INVALID_MODEL_OUTPUT`。500 文字境界: 先頭 500 文字を含み 501 文字目以降を含まない、500 文字ちょうどの生出力は全文含まれる
5. `git status` / `git log` — errors / validation / config / bedrock と既存テスト 38 件は HEAD から無変更。スコープ外(cli / app)の先行実装なし。docs の未コミット差分は spec §4.2-3 への「トップレベル非オブジェクトはフィールド欠落として扱う」の追記のみで、design.md は無変更
6. 認証情報ハードコードの目視検査 — parsing.py / summarizer.py にネットワーク・認証・環境変数への依存は一切なし

## 指摘事項

1. **[should]** `docs/spec.md` §4.2-3 の改訂(トップレベル非オブジェクトをフィールド欠落として扱う)が未コミットの working tree 変更のまま残っている。`parsing.py:71-72` の実装と `test_parsing.py` の配列・文字列ケースはこの改訂を根拠としているため、T-4 の PR に必ず同梱してコミットすること(漏れるとリポジトリ上の spec とテストが乖離する)。

## 備考(指摘ではない)

- `parse_model_output` はフィールドの**存在**のみを検証するため、`{"text": null}` のように null 値で存在する場合は通過し、`SummaryResult.text` が `None` になり得る(レビュアー検証済み)。spec §4.2 の規定(欠落チェックのみ)には適合しており差し戻し対象ではないが、§3.3 の「`text` は null にしない」との間隙がある。型・null 検証を要求するなら、まず spec §4.2 を改訂してから対応するのが原則に沿う(現状は許容と判断)。
- 大文字タグ(` ```JSON `)のフェンスは剥がされず `INVALID_MODEL_OUTPUT` になる(レビュアー検証済み)。spec §4.2-1 は小文字 ` ```json ` のみを規定しているため仕様適合。実運用でモデルが大文字タグを返す場合は spec 側の改訂で対応すること。
- `SummaryResult` の配置は parsing.py。design §3.1 はデータモデルの配置モジュールを規定しておらず、生成責務(§2: parsing が 3 フィールド検証まで担う)とも整合し、循環 import も避けられているため妥当。T-3 レビュー備考の「summarizer が `from .bedrock import ModelInvoker` すると boto3 を推移的に import する」懸念は、`TYPE_CHECKING` 下の参照 + `from __future__ import annotations` で解消されている(実行時非依存を上記 3 で実証)。

## 良かった点

- テストの期待値はすべて spec のペイロード・エラーコード・AC から導出されており、実装の出力を丸写しした形跡がない。エラー message への依存も spec §4 補足が必須とする「生出力の包含」のみに限定されている。
- §4.1「再試行しない」を `call_count == 1` という観測可能な振る舞いとして、Bedrock 例外時とパース失敗時の両方で検証している(AC-11 のテストとして適切)。
- 500 文字境界のテストが「含む」「含まない」の両側をアサートしており、切り詰めの振る舞いを一意に固定している。
- `_invalid` ヘルパーで生出力包含を一元化し、JSON 解釈不能・非オブジェクト・欠落の全経路で spec §4.2-4 が漏れなく守られている。`from exc` による原因例外の保持もあり、握り潰しがない。
