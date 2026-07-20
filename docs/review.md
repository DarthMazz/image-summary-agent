# レビュー対象: T-2 画像バリデーション / 1回目

対象成果物: `src/image_summary_agent/errors.py`, `src/image_summary_agent/validation.py`, `tests/test_validation.py`

config / bedrock / parsing / summarizer / cli / app は次タスク以降のスコープのため対象外。

## 判定: 合格

must 指摘は 0 件(should 2 件)。spec §3.4 / §3.5 / §4 / §5.2 E-1〜E-5、design §3.1〜§3.4 との照合、および境界値(5,242,880 / 5,242,881)のレビュアー自身による再検証をすべて通過した。T-2 完了条件(形式外 / サイズ超過 / 不存在の 3 ケースが理由を判別できるエラーとして区別される)を満たす。

## AC / E ケースカバレッジ表(T-2 スコープ内)

| ケース | 内容 | 実装 | テスト | 備考 |
|---|---|---|---|---|
| AC-3 / S-4 / E-4 | 5,242,880 は許可、5,242,881 は `IMAGE_TOO_LARGE` | ○ | ○ | CLI 経路・HTTP 経路の両方でテストあり。off-by-one なし(`>` 判定) |
| AC-4 / E-2 | `.gif` を CLI に渡すと `UNSUPPORTED_FORMAT` | ○ | ○ | `test_gif_extension_raises_unsupported_format` |
| AC-5 / E-1 | 存在しないパスは `IMAGE_NOT_FOUND` | ○ | ○ | エラーコード部分のみ。stderr 出力・終了コード 1 は T-5(CLI)スコープ |
| AC-6 / E-5 | 不正 Base64 は `INVALID_BASE64` | ○ | ○ | spec の例 `"!!!not-base64!!!"` をそのまま使用 |
| AC-12 | AWS 認証情報なしで実行可 | ○ | ○ | validation/errors は AWS SDK を import しない。テストは autouse fixture で AWS 環境変数を除去して全件実行 |
| AC-13 | `.PNG` 等の大文字拡張子を受け付ける | ○ | ○ | `suffix.lower()` で判定 |
| E-3 | `media_type: image/gif` は `UNSUPPORTED_FORMAT` | ○ | ○ | |
| §3.4 | エラー JSON 形式 `{"error": {"code", "message"}}` | ○ | ○ | `to_error_dict()` の構造をキー集合で厳密に検証 |
| §3.4 | `IMAGE_TOO_LARGE` の message 文言 | ○ | ○ | spec の形式と完全一致(下記の実測参照) |
| §3.5 | サイズ判定はデコード**後**のバイト長 | ○ | ○ | テストは Base64 文字列長(約 7MB)が上限を超えるデータで、デコード後判定であることを明示的に検証 |
| §4 補足 | `media_type` 欠落 → `UNSUPPORTED_FORMAT` | ○ | ○ | |
| §4 補足 | `image_base64` 欠落 → `INVALID_BASE64` | ○ | ○ | `b64decode(None)` の `TypeError` を捕捉する実装。実行で確認済み |
| design §3.4 | 検査順: 形式 → Base64 → サイズ | ○ | △ | 形式 → Base64 の順序テストあり。Base64 → サイズの順序は構造上デコードなしにサイズ判定できないため実質保証 |

design §3.1(`ImageInput` frozen dataclass)、§3.2(例外階層・`code` ClassVar・`to_error_dict`)、§3.3(`MAX_IMAGE_BYTES` / `EXTENSION_TO_MEDIA_TYPE` / `SUPPORTED_MEDIA_TYPES` / 関数シグネチャ)はいずれも設計どおり。スコープ外の先行実装(config / bedrock 等)は存在しない。

## レビュアー自身による検証

### 1. テストスイート実行

```
$ .venv/bin/python -m pytest tests/ -v
============================== 20 passed in 0.08s ==============================
```

20 件全パス(Python 3.12.10 / pytest 8.4.2)。

### 2. 境界値・エッジケースの独立検証(Python スクリプトで実行)

| 検証 | 結果 |
|---|---|
| `MAX_IMAGE_BYTES == 5_242_880` | 一致 |
| payload 経路: デコード後 5,242,880 bytes | 許可(`ImageInput` 返却) |
| payload 経路: デコード後 5,242,881 bytes | `ImageTooLargeError`。message は `画像サイズが上限を超えています: 5242881 bytes (上限 5242880 bytes)` — spec §3.4 の形式と完全一致 |
| path 経路: 5,242,880 bytes の `.png` | 許可 |
| `SAMPLE.PNG`(大文字拡張子) | `image/png` として受理(AC-13) |
| `{"media_type": "image/png"}`(image_base64 欠落) | `INVALID_BASE64` |
| `{"image_base64": ...}`(media_type 欠落) | `UNSUPPORTED_FORMAT` |
| `{}`(両方欠落) | `UNSUPPORTED_FORMAT`(検査順どおり形式が先) |
| `image_base64` に非文字列(int) | `INVALID_BASE64`(TypeError を捕捉) |
| 改行入り Base64 | `INVALID_BASE64`(design §3.4 指定の `validate=True` の帰結。spec に規定なし、問題なし) |
| 拡張子なしファイル | `UNSUPPORTED_FORMAT` |
| **`.png` という名前のディレクトリ** | **未捕捉の `IsADirectoryError` が送出される**(下記指摘 1) |

### 3. テスト妥当性(tester 成果物の独立確認)

- 20 テストすべてが spec の条番号(§3.1 / §3.2 / §3.4 / §3.5 / §4 / E-1〜E-5 / AC)を根拠として書かれており、実装出力を写した形跡はない
- message 文言への依存は `IMAGE_TOO_LARGE` の 1 箇所のみ(spec §4 補足で唯一文言が規定されているケース)。他はすべて例外クラス + `code` で判別しており、spec §4 補足「テストは message の文言に依存してはならない」に適合
- AC-12 を autouse fixture(AWS 環境変数の除去)で能動的に担保している点は仕様の意図に忠実

## 指摘事項

| # | 対象 | 内容 | 修正の方向性 | 重要度 |
|---|---|---|---|---|
| 1 | `src/image_summary_agent/validation.py` 57 行目(`load_image_from_path`) | 存在チェックが `path.exists()` のため、`.png` サフィックスを持つ**ディレクトリ**を渡すと `read_bytes()` で未捕捉の `IsADirectoryError` が漏れる(実行で確認済み)。読み取り不能ファイル(権限エラー等)の `OSError` も同様に型付き例外にならない。spec §4 の `IMAGE_NOT_FOUND` は「ファイルが存在しない」であり、ディレクトリは「ファイルが存在しない」に含めるのが自然。T-5 の境界層は `ImageSummaryError` のみを捕捉する設計(design §3.4 cli.py)のため、このままだと traceback がユーザーに露出する | `path.exists()` を `path.is_file()` に変更する(design §3.4 の「パスが存在しなければ」の文言に対しては design 側の追記が望ましい)。`read_bytes()` の `OSError` の扱いは spec に規定がないため、必要なら spec 更新とセットで | should |
| 2 | `tests/test_validation.py` | 指摘 1 のケース(ディレクトリ / 読み取り不能パス)のテストがない。ただし spec §5.2 / AC に明示されていないため、tester の落ち度ではなく spec の隙間 | 指摘 1 を修正する場合、`.png` 名のディレクトリで `ImageNotFoundError` になるテストを追加する | should |

補足(指摘ではない): `ImageSummaryError` 基底クラスの `code` 既定値 `"IMAGE_SUMMARY_ERROR"` は design §3.2 に規定のない追加だが、基底クラスを直接 raise しない限り観測されず、サブクラスで必ず上書きされるため実害なし。

## 良かった点

- 検査順「形式 → Base64 → サイズ」が `_check_size` の共通化とあわせて design §3.4 どおりに実装され、CLI / HTTP 両経路でサイズ判定ロジックが単一箇所に集約されている
- `IMAGE_TOO_LARGE` の message が f-string 分割にもかかわらず spec §3.4 の形式と一字一句一致(実行で確認)
- テストが「Base64 文字列長は上限超だがデコード後は上限ちょうど」というデータで §3.5 の「デコード後判定」を能動的に検証しており、仕様の急所を正しく突いている
- 欠落キー(`media_type` / `image_base64`)の挙動が spec §4 補足の「専用エラーコードを設けない」方針どおりで、`b64decode(None)` の `TypeError` まで捕捉対象に含めている

## 要約

- **判定: 合格**(must 0 件 / should 2 件 → 2 件とも解消済み、下記追記参照)
- 20 テスト全パス。境界値 5,242,880(許可)/ 5,242,881(拒否)、エラー JSON 形式、欠落キー挙動、検査順をレビュアー自身の実行で再確認済み
- should 指摘: `.png` 名のディレクトリ等で `IsADirectoryError` が型付き例外にならず漏れる件(実装 + テストの 2 件)。spec / AC の明示範囲外のため合否には影響しないが、T-5(CLI 境界層)実装前の修正を推奨

## 追記: should 指摘への対応(レビュー後)

指摘 2 件はレビュー後に同ブランチ内で対応された。

- spec §4 / §5.2 に **E-1b**(対応拡張子を持つディレクトリ → `IMAGE_NOT_FOUND`)を追加、design §3.4 手順 1 を `Path.is_file()` 基準に更新(指摘 1 の「design 側の追記が望ましい」に対応)
- implementer が `load_image_from_path` を `is_file()` 判定に修正(指摘 1)
- tester が `test_directory_path_raises_image_not_found`(E-1b)を追加(指摘 2)

検証(注: reviewer サブエージェントによる再検証がセッション上限で中断されたため、この追記の検証はオーケストレータが実施。確認内容: pytest 全 21 件パス、`load_image_from_path` のソースに `is_file` 判定が存在、`.png` 名のディレクトリで `IMAGE_NOT_FOUND` が返り OS 例外が漏れないことを実行で確認)。判定は合格のまま変更なし。
