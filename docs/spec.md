# 振る舞い仕様 — 画像要約エージェント

入力: `docs/requirements.md`, `docs/tasks.md`

この文書は実装(`src/`)とテスト(`tests/`)の唯一の根拠となる。

## 1. 対象スコープ

- **対象タスク**: T-1, T-2, T-3, T-4, T-5, T-6, T-8
- **対象要件**: FR-1 〜 FR-7, NFR-1, NFR-2, NFR-3, NFR-5
- **対象外**: T-7(デプロイ手順)、NFR-4(数値目標なし)

## 2. 層構造と責務

| 層 | 責務 |
|---|---|
| バリデーション層 | ファイル存在 / 形式 / サイズを検査し、違反時は型付き例外を raise する |
| 要約コア | `(画像バイト列, media_type)` を受け取り、モデル呼び出し関数を注入された状態で結果 JSON を組み立てる |
| 境界層(CLI / HTTP) | 例外を捕捉し、エラー JSON および終了コードへ変換する |

要約コアに注入されるモデル呼び出し関数のシグネチャは `(bytes, str) -> str` とする。第 1 引数は画像バイト列、第 2 引数は media_type、戻り値はモデルの生テキスト。この注入により、テストは AWS 認証情報なしで実行できる(NFR-5)。

## 3. 入出力仕様

### 3.1 CLI 入力(FR-1)

- 引数: 画像ファイルパス 1 つ
- 対応拡張子: `.png` / `.jpg` / `.jpeg`(大文字小文字を区別しない)
- 引数の過不足(0 個・2 個以上)は argparse の既定動作に委ねる(usage を stderr に出力し終了コード 2。エラー JSON・終了コード 1 の対象外)

### 3.2 HTTP 入力(FR-2)

```json
{
  "image_base64": "<Base64 エンコードされた画像>",
  "media_type": "image/png"
}
```

- `media_type` の対応値: `image/png` / `image/jpeg`

### 3.3 成功時出力(FR-5)

```json
{
  "summary": "会議室のホワイトボードに、四半期の売上推移を示す棒グラフが描かれている。右上に「Q3 目標達成」と赤字で書かれている。",
  "text": "Q3 目標達成",
  "tags": ["ホワイトボード", "グラフ", "会議"]
}
```

| フィールド | 型 | 制約 |
|---|---|---|
| `summary` | string | 日本語、2〜4 文 |
| `text` | string | 読み取れた文字列。読み取れる文字がない場合は `""`(null にしない) |
| `tags` | string[] | 3〜7 要素 |

CLI はこの JSON を UTF-8(非 ASCII をエスケープしない)で標準出力に出す。HTTP は同一構造をレスポンスボディとして返す。

### 3.4 エラー時出力(FR-6, FR-7)

```json
{
  "error": {
    "code": "IMAGE_TOO_LARGE",
    "message": "画像サイズが上限を超えています: 6291456 bytes (上限 5242880 bytes)"
  }
}
```

CLI はこの JSON を標準エラー出力に出し、終了コード **1** で終了する。HTTP はこの JSON をレスポンスボディとして返す。

### 3.5 境界値

| 項目 | 値 |
|---|---|
| サイズ上限 | **5,242,880 bytes**(5 × 1024 × 1024) |
| 境界の扱い | ちょうど 5,242,880 bytes は**許可**、5,242,881 bytes は**拒否** |
| サイズ判定の対象 | Base64 デコード**後**の画像バイト列(Base64 文字列長ではない) |

## 4. エラー仕様

| 例外 | code | 発生条件 |
|---|---|---|
| `ImageNotFoundError` | `IMAGE_NOT_FOUND` | CLI: 指定パスが存在しない、または通常ファイルでない(ディレクトリ等) |
| `UnsupportedImageFormatError` | `UNSUPPORTED_FORMAT` | 拡張子 / media_type が対象外 |
| `ImageTooLargeError` | `IMAGE_TOO_LARGE` | デコード後のサイズが 5,242,880 bytes を超える |
| `InvalidBase64Error` | `INVALID_BASE64` | HTTP: `image_base64` が Base64 としてデコードできない |
| `InvalidModelOutputError` | `INVALID_MODEL_OUTPUT` | モデル出力が JSON として解釈できない、または 3 フィールドのいずれかが欠落 |
| `BedrockInvocationError` | `BEDROCK_ERROR` | Bedrock クライアントの生成時またはモデル呼び出し時に boto3 / botocore が例外を送出した(呼び出し時は既定の再試行を使い果たした後)、またはレスポンスから先頭のテキストブロックを取り出せない |

補足:

- HTTP payload のキー欠落は検査順(形式 → Base64 → サイズ)の帰結として扱う: `media_type` 欠落は `UNSUPPORTED_FORMAT`、`image_base64` 欠落は `INVALID_BASE64` とする。専用のエラーコードは設けない
- エラー `message` の文言は `IMAGE_TOO_LARGE`(§3.4 の形式)のみ規定する。他のエラーの判別は `code` で行い、テストは `message` の文言に依存してはならない(`INVALID_MODEL_OUTPUT` の生出力包含は §4.2 のとおり必須)

### 4.1 リトライ方針

アプリケーション層では再試行しない。boto3 既定の再試行にのみ委ねる。JSON パース失敗時の再生成も行わない。

### 4.2 モデル出力の解釈(FR-7)

1. モデル出力がコードフェンス(` ```json ... ``` ` または ` ``` ... ``` `)で囲まれている場合、フェンスを剥がしてから解釈する
2. 剥がした結果を JSON として解釈する
3. 解釈できない、または `summary` / `text` / `tags` のいずれかが欠落している場合は `InvalidModelOutputError` とする。JSON として解釈できてもトップレベルが JSON オブジェクトでない場合(配列・文字列等)はフィールド欠落として同様に扱う
4. `InvalidModelOutputError` の `message` には、モデルの**生出力の先頭 500 文字**を含める。生出力を握り潰してはならない

## 5. 振る舞い仕様

### 5.1 正常系

**S-1 CLI で PNG を要約する**
- Given: 5MB 以下の有効な PNG ファイルが存在する
- When: そのパスを引数に CLI を実行する
- Then: `summary` / `text` / `tags` が揃った JSON が標準出力に出力され、終了コードは 0

**S-2 HTTP で JPEG を要約する**
- Given: `{"image_base64": <有効な JPEG>, "media_type": "image/jpeg"}`
- When: HTTP エントリポイントを呼び出す
- Then: CLI と同一構造の JSON が返る

**S-3 文字が写っていない画像**
- Given: 文字が一切写っていない画像
- When: 要約する
- Then: `text` は `""` になる(null やキー欠落にはしない)

**S-4 サイズ上限ちょうど**
- Given: デコード後サイズがちょうど 5,242,880 bytes の PNG
- When: 要約する
- Then: 正常に処理される

**S-5 コードフェンス付きのモデル出力**
- Given: モデルが ` ```json\n{"summary":"...","text":"...","tags":["a","b","c"]}\n``` ` を返す
- When: 要約コアが解釈する
- Then: フェンスが剥がされ、正常な結果 JSON が返る

**S-6 CLI と HTTP の一致**
- Given: 同一の画像と、同一の結果を返すモデル呼び出し関数
- When: CLI 経路と HTTP 経路の双方で要約する
- Then: 両者は同一構造の JSON を返す

### 5.2 異常系

**E-1 ファイルが存在しない**
- Given: 存在しないパス
- When: CLI を実行する
- Then: `IMAGE_NOT_FOUND` のエラー JSON が標準エラー出力に出て、終了コードは 1

**E-1b パスが通常ファイルでない**
- Given: `.png` 等の対応拡張子を持つ**ディレクトリ**のパス
- When: 検証する
- Then: `IMAGE_NOT_FOUND` のエラーになる(未捕捉の OS 例外を漏らさない)

**E-2 非対応の拡張子**
- Given: `sample.gif`
- When: CLI を実行する
- Then: `UNSUPPORTED_FORMAT` のエラーになる

**E-3 非対応の media_type**
- Given: `{"image_base64": ..., "media_type": "image/gif"}`
- When: HTTP エントリポイントを呼び出す
- Then: `UNSUPPORTED_FORMAT` のエラー JSON が返る

**E-4 サイズ超過**
- Given: デコード後サイズが 5,242,881 bytes の PNG
- When: 要約する
- Then: `IMAGE_TOO_LARGE` のエラーになる

**E-5 不正な Base64**
- Given: `{"image_base64": "!!!not-base64!!!", "media_type": "image/png"}`
- When: HTTP エントリポイントを呼び出す
- Then: `INVALID_BASE64` のエラー JSON が返る

**E-6 モデル出力が JSON でない**
- Given: モデルが `これは JSON ではない` を返す
- When: 要約コアが解釈する
- Then: `INVALID_MODEL_OUTPUT` のエラーになり、`message` に生出力が含まれる

**E-7 モデル出力のフィールド欠落**
- Given: モデルが `{"summary": "...", "tags": []}`(`text` 欠落)を返す
- When: 要約コアが解釈する
- Then: `INVALID_MODEL_OUTPUT` のエラーになる

**E-8 Bedrock 呼び出し失敗**
- Given: モデル呼び出しが boto3 の例外を送出する
- When: 要約する
- Then: `BEDROCK_ERROR` のエラーになる(アプリケーション層で再試行しない)

**E-9 Bedrock クライアントの生成失敗**
- Given: 有効な画像があり、Bedrock クライアントの生成時に boto3 / botocore が例外を送出する(例: 認証情報の読み込みに必要な依存の不足、存在しない AWS プロファイルの指定)
- When: CLI を実行する、または HTTP エントリポイントを呼び出す
- Then: `BEDROCK_ERROR` のエラー JSON になる(CLI は標準エラー出力に出して終了コード 1、HTTP はレスポンスボディ)。未捕捉の例外を漏らさない

## 6. 設定値

| 設定 | 既定値 | 上書き用環境変数 | 備考 |
|---|---|---|---|
| リージョン | `ap-northeast-1` | `AGENT_REGION` | NFR-1 |
| モデル ID | `jp.amazon.nova-2-lite-v1:0`(Amazon Nova 2 Lite、国内クロスリージョン推論プロファイル) | `AGENT_MODEL_ID` | NFR-2 |

環境変数が未設定または空文字の場合は既定値を用いる。

### 6.1 AWS 認証情報

boto3 の標準クレデンシャルチェーンから取得する。`aws login` で作成した認証情報も対象とし、その読み込みに必要な依存(`awscrt`)は、本パッケージの必須依存として追加の手動インストールなしで導入される。

## 7. 受け入れ基準

- **AC-1** 有効な PNG を要約すると、`summary` / `text` / `tags` の 3 フィールドが揃った JSON が返る
- **AC-2** 文字が写っていない画像でも `text` に `""` が入る(null やキー欠落にならない)
- **AC-3** デコード後 5,242,880 bytes は成功し、5,242,881 bytes は `IMAGE_TOO_LARGE` になる
- **AC-4** `.gif` を CLI に渡すと `UNSUPPORTED_FORMAT` になる
- **AC-5** 存在しないパスを CLI に渡すと `IMAGE_NOT_FOUND` になり、終了コードは 1
- **AC-6** 不正な Base64 を HTTP に渡すと `INVALID_BASE64` になる
- **AC-7** モデルが JSON でない文字列を返すと `INVALID_MODEL_OUTPUT` になり、`message` に生出力が含まれる
- **AC-8** コードフェンスで囲まれた JSON をモデルが返しても正常に解釈される
- **AC-9** モデル出力から `summary` / `text` / `tags` のいずれかが欠落していると `INVALID_MODEL_OUTPUT` になる
- **AC-10** 同一画像に対し、CLI 経路と HTTP 経路が同一構造の JSON を返す
- **AC-11** モデル呼び出しが例外を送出すると `BEDROCK_ERROR` になり、アプリケーション層で再試行しない
- **AC-12** すべてのテストが AWS 認証情報なしで実行できる
- **AC-13** `.PNG` のように大文字の拡張子でも受け付けられる
- **AC-14** Bedrock クライアントの生成時に boto3 / botocore が例外を送出すると、CLI / HTTP の双方で `BEDROCK_ERROR` のエラー JSON になる(CLI の終了コードは 1)
- **AC-15** 本パッケージの必須依存だけを導入した環境で `awscrt` が import できる(`aws login` の認証情報を読み込める)
