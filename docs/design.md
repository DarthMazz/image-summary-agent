# 技術設計 — 画像要約エージェント

入力: `docs/spec.md`

この文書と `docs/spec.md` が implementer サブエージェントの唯一の入力となる。

## 1. アーキテクチャ概要

```mermaid
flowchart LR
  CLI[cli.py] --> V[validation.py]
  HTTP["app.py<br/>@app.entrypoint"] --> V
  V --> S["summarizer.py<br/>要約コア"]
  S -->|ModelInvoker 注入| B["bedrock.py<br/>Converse API"]
  S --> P["parsing.py<br/>フェンス剥がし + JSON 解釈"]
  B --> BR[("Bedrock Runtime<br/>ap-northeast-1")]
```

CLI と HTTP は境界層としてのみ振る舞い、検証・要約・解釈のロジックはすべて共有する(FR-3)。境界層の責務は「入力の受け取り」と「例外 → エラー JSON / 終了コードへの変換」のみ。

## 2. モジュール構成

```
src/image_summary_agent/
  __init__.py
  config.py       Config(region, model_id)。環境変数で上書き可能
  errors.py       例外階層、エラーコード、to_error_dict()
  validation.py   存在 / 拡張子 / media_type / サイズの検査 → ImageInput
  bedrock.py      Bedrock Runtime converse API 呼び出し。ModelInvoker を生成
  parsing.py      コードフェンス剥がし + JSON 解釈 + 3 フィールド検証
  summarizer.py   要約コア。ModelInvoker を注入して SummaryResult を返す
  cli.py          argparse による CLI。stdout / stderr と終了コード
  app.py          BedrockAgentCoreApp のエントリポイント
```

| モジュール | 責務 |
|---|---|
| `config.py` | リージョンとモデル ID を保持。既定値は `ap-northeast-1` と `jp.*` 推論プロファイル |
| `errors.py` | `ImageSummaryError` を基底とする例外階層。各例外が `code` を持つ |
| `validation.py` | spec 3.1 / 3.2 / 3.5 の検査。違反時に型付き例外を raise |
| `bedrock.py` | boto3 `bedrock-runtime` の `converse` を呼び、モデルの生テキストを返す |
| `parsing.py` | spec 4.2 のモデル出力解釈手順を実装 |
| `summarizer.py` | 検証済み画像とモデル呼び出し関数を受け取り結果を組み立てる。AWS に一切依存しない |
| `cli.py` | FR-1。引数解析、結果の標準出力、例外の標準エラー出力と終了コード 1 |
| `app.py` | FR-2。`@app.entrypoint` で payload を受け取り、例外をエラー JSON に変換 |

## 3. 主要インターフェース

### 3.1 型エイリアスとデータモデル

```python
ModelInvoker = Callable[[bytes, str], str]
"""(画像バイト列, media_type) -> モデルの生テキスト"""

@dataclass(frozen=True)
class ImageInput:
    data: bytes
    media_type: str  # "image/png" | "image/jpeg"

@dataclass(frozen=True)
class SummaryResult:
    summary: str
    text: str
    tags: list[str]

    def to_dict(self) -> dict[str, object]: ...

@dataclass(frozen=True)
class Config:
    region: str
    model_id: str

    @classmethod
    def from_env(cls) -> "Config": ...
```

### 3.2 例外

```python
class ImageSummaryError(Exception):
    code: ClassVar[str]
    def to_error_dict(self) -> dict[str, object]:
        """{"error": {"code": ..., "message": ...}} を返す"""

class ImageNotFoundError(ImageSummaryError):        code = "IMAGE_NOT_FOUND"
class UnsupportedImageFormatError(ImageSummaryError): code = "UNSUPPORTED_FORMAT"
class ImageTooLargeError(ImageSummaryError):        code = "IMAGE_TOO_LARGE"
class InvalidBase64Error(ImageSummaryError):        code = "INVALID_BASE64"
class InvalidModelOutputError(ImageSummaryError):   code = "INVALID_MODEL_OUTPUT"
class BedrockInvocationError(ImageSummaryError):    code = "BEDROCK_ERROR"
```

### 3.3 関数

```python
# validation.py
MAX_IMAGE_BYTES: int = 5 * 1024 * 1024  # 5_242_880
EXTENSION_TO_MEDIA_TYPE = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
SUPPORTED_MEDIA_TYPES = frozenset({"image/png", "image/jpeg"})

def load_image_from_path(path: Path) -> ImageInput: ...
def load_image_from_payload(payload: dict) -> ImageInput: ...

# parsing.py
def parse_model_output(raw: str) -> SummaryResult: ...

# summarizer.py
def summarize(image: ImageInput, invoke: ModelInvoker) -> SummaryResult: ...

# bedrock.py
def make_bedrock_invoker(config: Config) -> ModelInvoker: ...

# cli.py
def main(argv: list[str] | None = None) -> int: ...
```

### 3.4 各関数の振る舞い

**`load_image_from_path`**
1. パスが通常ファイルでなければ(`Path.is_file()` が偽: 不存在・ディレクトリ等)`ImageNotFoundError`
2. 拡張子(小文字化して判定)が `EXTENSION_TO_MEDIA_TYPE` になければ `UnsupportedImageFormatError` — 大文字拡張子も受け付ける(AC-13)
3. ファイルを読み、サイズが `MAX_IMAGE_BYTES` を**超える**場合のみ `ImageTooLargeError`(ちょうどは許可)
4. `ImageInput` を返す

**`load_image_from_payload`**
1. `media_type` が `SUPPORTED_MEDIA_TYPES` になければ `UnsupportedImageFormatError`
2. `image_base64` を `base64.b64decode(..., validate=True)` でデコード。失敗時は `InvalidBase64Error`
3. デコード**後**のバイト長でサイズ検査(spec 3.5)
4. `ImageInput` を返す

検査順は「形式 → Base64 → サイズ」とする。形式不正の場合に無駄なデコードを行わないため。

**`parse_model_output`**
1. 前後の空白を除去する
2. ` ```json ... ``` ` または ` ``` ... ``` ` で囲まれていればフェンスを剥がす
3. `json.loads` する。失敗時は `InvalidModelOutputError`
4. `summary` / `text` / `tags` のいずれかが欠落していれば `InvalidModelOutputError`
5. 例外の `message` には生出力の**先頭 500 文字**を含める(spec 4.2)

**`summarize`**
1. `invoke(image.data, image.media_type)` を呼ぶ
2. 戻り値を `parse_model_output` に渡して `SummaryResult` を返す

AWS SDK を import しない。これにより AC-12(AWS 認証情報なしでのテスト)を満たす。

**`make_bedrock_invoker`**

前提条件: 返されたクロージャに渡す `media_type` は検証済み(`SUPPORTED_MEDIA_TYPES` のいずれか)であること。呼び出し側は必ずバリデーション層を通過した `ImageInput` の値を渡す。

`boto3.client("bedrock-runtime", region_name=config.region)` を生成し、以下を呼ぶクロージャを返す。クライアント生成(`boto3.client(...)` の 1 呼び出しのみを `try` で囲む)で送出された例外は、`Exception` で捕捉してすべて `BedrockInvocationError` に変換する(spec E-9 / AC-14)。botocore は生成時に `BotoCoreError` 系以外(不正なエンドポイント URL での組み込み `ValueError` 等)も送出するため、型を列挙しない。変換は `make_bedrock_invoker` 内で行い、境界層(`cli.py` / `app.py`)は変更しない。

```python
client.converse(
    modelId=config.model_id,
    messages=[{
        "role": "user",
        "content": [
            {"image": {"format": fmt, "source": {"bytes": data}}},
            {"text": SUMMARY_PROMPT},
        ],
    }],
)
```

- `fmt` は `media_type` から導出(`image/png` → `"png"`、`image/jpeg` → `"jpeg"`)
- レスポンスの `output.message.content[0].text` を返す。この経路が構造不一致(キー欠落・空リスト・テキストブロック非先頭)で取り出せない場合も `BedrockInvocationError` とする(spec §4)
- `client.converse(...)` の 1 呼び出しのみを `try` で囲み、送出された例外は `Exception` で捕捉してすべて `BedrockInvocationError` に変換する(spec E-8 / AC-11)。認証情報の更新失敗や不正な応答では `ClientError` / `BotoCoreError` 以外(`JSONDecodeError`、`ResponseParserError` 等)も送出されるため、生成時と同じく型を列挙しない。**アプリケーション層では再試行しない**(spec 4.1)

**`SUMMARY_PROMPT`**

以下を必ず指示する。

- JSON オブジェクトのみを出力し、前後に説明文を付けないこと
- `summary` は日本語で 2〜4 文
- `text` は画像内から読み取れた文字列。読み取れる文字がなければ空文字
- `tags` は日本語の短いキーワードを 3〜7 個

**`cli.py::main`**
1. `argparse` で画像パスを 1 つ受け取る
2. `load_image_from_path` → `summarize`(invoker は `make_bedrock_invoker(Config.from_env())`)
3. 成功時: `json.dumps(result.to_dict(), ensure_ascii=False, indent=2)` を stdout に出力し `0` を返す
4. `ImageSummaryError` 捕捉時: `to_error_dict()` を同形式で stderr に出力し `1` を返す

`main` は `sys.exit` を呼ばず終了コードを戻り値で返す。テストから直接呼べるようにするため。`__main__` ガードで `sys.exit(main())` する。

**`app.py`**

```python
app = BedrockAgentCoreApp()

@app.entrypoint
def invoke(payload: dict) -> dict:
    try:
        image = load_image_from_payload(payload)
        return summarize(image, make_bedrock_invoker(Config.from_env())).to_dict()
    except ImageSummaryError as e:
        return e.to_error_dict()

if __name__ == "__main__":
    app.run()
```

`BedrockAgentCoreApp` は `POST /invocations` を提供する Starlette アプリ。エントリポイントには payload の dict がそのまま渡る。

## 4. AWS リソース構成

| 項目 | 内容 |
|---|---|
| リージョン | `ap-northeast-1`(環境変数 `AGENT_REGION` で上書き可) |
| モデル | Amazon Nova 2 Lite の国内クロスリージョン推論プロファイル `jp.amazon.nova-2-lite-v1:0`(環境変数 `AGENT_MODEL_ID` で上書き可) |
| API | Bedrock Runtime `converse` |
| デプロイ | `agentcore` CLI(`@aws/agentcore`、npm)。`app/summarizer/` を CodeZip でデプロイする(下記) |

### デプロイ CLI

デプロイには AWS 公式の **`@aws/agentcore` CLI**(`npm install -g @aws/agentcore`、1.8.1 で確認)を用いる。CLI は AWS CDK で CloudFormation スタックを作成する。旧 `bedrock-agentcore-starter-toolkit`(pip)は上流で非推奨のため使わない。

```
agentcore/
  agentcore.json      ランタイム定義(コミットする)
  cdk/                CLI が生成した CDK アプリ(コミットする)
  aws-targets.json    デプロイ先のアカウントとリージョン(コミットしない)
  .cli/ .env.local    CLI のローカル状態(コミットしない)
app/summarizer/       デプロイ対象のフォルダ(codeLocation)
  main.py             起動用。image_summary_agent.app の app を起動するだけ
  pyproject.toml      image-summary-agent をローカルパス依存として参照
  uv.lock
```

- **起動方法**: CodeZip では AgentCore がエントリポイントのファイルを直接実行する。`src/image_summary_agent/app.py` は相対 import を使うため直接実行できない。そこで `app/summarizer/main.py` が、インストール済みパッケージの `image_summary_agent.app` から `app` を import して `app.run()` を呼ぶ。検証・要約のロジックは置かず、ローカルと同一のコードを動かす
- **`codeLocation`**: フォルダ全体がアップロードされるため、リポジトリルートは指定しない(ドキュメントやローカル設定が含まれるのを防ぐ)
- **ランタイム設定**: `build: "CodeZip"`、`runtimeVersion: "PYTHON_3_12"`、`protocol: "HTTP"`。無操作時の課金を抑えるため `idleRuntimeSessionTimeout: 60`、`maxLifetime: 900`(秒)とする
- **依存の更新**: デプロイ時は `app/summarizer/uv.lock` の版が使われる。ルートの `pyproject.toml` の依存を変えたら、`app/summarizer/` でも `uv lock` を実行する
- **コード変更の反映**: uv はローカルパス依存の再ビルド要否を、既定では `src/` の `.py` の変更で判断しない。そのままでは編集後も古いコードがデプロイ物に入るため、ルートの `pyproject.toml` の `[tool.uv] cache-keys` に `src/**/*.py` を含める。`src/` からモジュールを削除した場合は、`build/` に残った古いファイルが入らないよう、デプロイ前に `build/` も削除する
- **計装**: 監視基盤は要件のスコープ外のため `instrumentation.enableOtel: false` とし、OpenTelemetry の依存を追加しない
- **アカウント全体の設定**: CLI は既定で CloudWatch Transaction Search を有効化する。スタックの外の変更でありスタックを削除しても戻らないため、`agentcore config transactionSearch false` で無効にする
- **アカウント ID**: リポジトリは公開のため、`aws-targets.json` をコミットしない。`region` には `ap-northeast-1` を設定する(NFR-1)
- **HTTP ペイロード**: `{"image_base64", "media_type"}`(spec §3.2)の生 JSON を渡す。ローカルは `POST /invocations`、デプロイ後は `bedrock-agentcore` の `invoke_agent_runtime` を使う

### 削除

検証後にすべて削除する。スタックの削除だけでは残るものがあるため、次の順に行い、デプロイ前後のリソース一覧を比較して漏れを確認する。

1. アプリのスタック: `agentcore remove all` の後に `agentcore deploy --yes`
2. Runtime のロググループ(`/aws/bedrock-agentcore/runtimes/` 以下)
3. サービスにリンクされたロール `AWSServiceRoleForBedrockAgentCoreRuntimeIdentity`(初回デプロイ時に AgentCore が自動作成し、スタックに含まれない)。他の Runtime が使っていない場合に限る
4. `CDKToolkit` スタックと、削除後も残る S3 バケット(`cdk-hnb659fds-assets-*`)。バージョニングが有効なため、全バージョンを消してからバケットを削除する。他の CDK アプリが使っていない場合に限る

2026-12-31 にこの手順で削除し、デプロイ前の一覧と一致することを確認した。Runtime に付く workload identity はスタックと一緒に消えた。`CDKToolkit` の KMS キーは、削除後 30 日間「削除待ち」の状態になる。

### IAM

- 呼び出し用ロール: `bedrock:InvokeModel` を推論プロファイル ARN と、`jp.*` プロファイルの推論先リージョン(ap-northeast-1 / ap-northeast-3)の基盤モデル ARN の双方に付与する(クロスリージョン推論では両方が必要)
- AgentCore 実行ロール: CLI がスタック内に作成する。Bedrock の基盤モデルと推論プロファイルの呼び出し権限、ログの書き込み権限は CLI が付与するため、手動での追加は不要
- 各ロールの権限、CDK の土台のロール、利用者に必要な権限の詳細は [`docs/iam.md`](iam.md) にまとめる

## 5. 依存ライブラリとバージョン方針

| ライブラリ | バージョン | 用途 |
|---|---|---|
| `bedrock-agentcore` | `~=1.18` | AgentCore Runtime のエントリポイント |
| `boto3[crt]` | `~=1.41` | Bedrock Runtime 呼び出し。`crt` extra は `aws login` の認証情報の読み込みに必要(spec §6.1)。`aws login` に対応したのが 1.41 |
| `pytest` | `~=8.0`(dev) | テスト |

- Python 3.12+(NFR-3)
- CLI とデータモデルは標準ライブラリのみで実装する(`argparse` / `dataclasses` / `json` / `base64`)
- メジャーバージョンを固定する `~=` の2要素指定(例: `~=1.41`)を用い、マイナー・パッチ更新は許容する
- 依存は `pyproject.toml` の `dependencies` に定義し、解決結果の `uv.lock` をコミットする。`pyproject.toml` を変更したら `uv lock` で更新する

## 6. 設計判断の記録

| 判断 | 採用 | 理由 | 却下した代替案 |
|---|---|---|---|
| Bedrock 呼び出し | Converse API | 画像コンテンツブロックが統一形式で、モデルを差し替えてもリクエスト body の構造を書き換えずに済む(NFR-2 のモデル差し替え可能性に直結) | `InvokeModel` — モデルベンダー固有の body 構造に密結合する |
| 構造化出力 | プロンプトで JSON を指示し自前でパース | spec の FR-7 が、フェンス剥がし・`INVALID_MODEL_OUTPUT`・生出力保持という振る舞いを前提としている | Converse の toolUse 強制 — スキーマは保証されるが spec の振る舞い規定と矛盾する。採用するなら先に spec を改訂する必要がある |
| データモデル | `dataclass` | 検証は `parsing.py` で自前に行うため、pydantic の検証機能を使う場面がない | pydantic — 依存を増やす価値が薄い |
| CLI | `argparse` | 引数が 1 つだけで、標準ライブラリで十分 | click / typer — 追加依存が過剰 |
| 依存注入の形 | 関数注入(`ModelInvoker`) | spec がシグネチャを `(bytes, str) -> str` の関数として規定済み | Protocol クラス — spec の規定と形が合わない |
| `crt` extra の置き場所 | 必須依存 | ローカルとデプロイ後で同一の依存・コードを使う。README の手順だけで `aws login` の認証情報が使える | optional extra — 入れ忘れるとクライアント生成に失敗する。デプロイ物は数 MB 小さくなるが、検証用途では利点が薄い |
| `main` の戻り値 | 終了コードを return | テストから `sys.exit` を捕捉せず直接検証できる | `main` 内で `sys.exit` — テストが書きにくい |
| デプロイ CLI | `@aws/agentcore`(npm) | 上流公式の現行ツール。CloudFormation スタックとして作成・削除できる | `bedrock-agentcore-starter-toolkit`(pip) — 上流で非推奨 |
| デプロイの起動ファイル | `app/summarizer/main.py` を分離 | `app.py` の相対 import を保ったまま直接実行に対応でき、アップロード範囲も限定できる | `app.py` を絶対 import に変更 — 直接実行はできるが、リポジトリ全体がアップロード対象になる |
