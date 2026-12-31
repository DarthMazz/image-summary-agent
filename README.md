# image-summary-agent

AWS Bedrock AgentCore + Python による画像要約エージェント。1 枚の画像(PNG / JPEG、5MB 以下)を受け取り、日本語の要約・画像内テキスト・分類タグを構造化 JSON で返す。

ローカル CLI と AgentCore Runtime の HTTP エントリポイントが**同一の要約ロジックを共有**し(FR-3)、ローカルで動かしたものをそのまま `ap-northeast-1` にデプロイして同じ結果を得ることを主目的とする。

- 仕様: [`docs/spec.md`](docs/spec.md)(振る舞い仕様) / [`docs/design.md`](docs/design.md)(技術設計)
- 要件: [`docs/requirements.md`](docs/requirements.md)

## 出力形式

```json
{
  "summary": "会議室のホワイトボードに、四半期の売上推移を示す棒グラフが描かれている。…",
  "text": "Q3 目標達成",
  "tags": ["ホワイトボード", "グラフ", "会議"]
}
```

エラー時は異常終了せず、理由が判別できる JSON を返す(CLI は stderr + 終了コード 1、HTTP はレスポンスボディ)。

```json
{ "error": { "code": "IMAGE_TOO_LARGE", "message": "画像サイズが上限を超えています: …" } }
```

## アーキテクチャ

```
cli.py ─┐                         ┌─ validation.py(存在/形式/サイズ検査)
        ├─ 境界層(例外→JSON)──┤
app.py ─┘  (BedrockAgentCoreApp)  ├─ summarizer.py(要約コア, ModelInvoker 注入)
                                  ├─ parsing.py(フェンス剥がし + JSON 解釈)
                                  └─ bedrock.py(Bedrock Runtime converse)
```

境界層(`cli.py` / `app.py`)は「入力の受け取り」と「例外 → エラー JSON への変換」のみを担い、検証・要約・解釈のロジックを共有する。

## 前提

| 項目 | 内容 |
|---|---|
| Python | 3.12+ |
| パッケージ管理 | [uv](https://docs.astral.sh/uv/) |
| デプロイ CLI | [`@aws/agentcore`](https://github.com/aws/agentcore-cli)(Node.js 20+ が必要) |
| AWS | 認証情報(標準クレデンシャルチェーン)、`ap-northeast-1` の利用権限 |
| モデル | `jp.amazon.nova-2-lite-v1:0`(Amazon Nova 2 Lite 国内クロスリージョン推論プロファイル) |

## セットアップ

```bash
uv sync                 # bedrock-agentcore / boto3 を含む依存を解決
uv sync --extra dev     # 開発時: pytest を含める
```

## ローカル実行(CLI)

画像ファイルパスを引数に渡すと、結果 JSON を標準出力に出す(FR-1)。

```bash
uv run python -m image_summary_agent.cli path/to/image.png
```

- 成功: 結果 JSON を stdout、終了コード 0
- エラー(非対応形式 / サイズ超過 / ファイル不存在 / モデル出力不正など): エラー JSON を stderr、終了コード 1

> CLI は Bedrock を実呼び出しするため AWS 認証情報が必要。`aws login` で作成した認証情報も使える(必要な依存 `boto3[crt]` は `uv sync` で入る)。

## テスト

要約ロジックは Bedrock 呼び出しを注入可能な形に分離しており、**AWS 認証情報なしで全テストが通る**(NFR-5)。

```bash
uv run pytest -q
```

## AgentCore Runtime へのデプロイ

`app.py` の `BedrockAgentCoreApp` エントリポイント(FR-2)を、AWS 公式の `@aws/agentcore` CLI で `ap-northeast-1` にデプロイする。ランタイム SDK もアプリコードも変更しない(ローカルと同一コードが動く)。

### 1. CLI をインストール

```bash
npm install -g @aws/agentcore
agentcore --version
```

> 旧 `bedrock-agentcore-starter-toolkit`(pip、`agentcore configure` / `agentcore launch`)は上流で非推奨化された。既存の `.bedrock_agentcore.yaml` プロジェクトは `agentcore import` で移行できる。

### 2. 既存 `app.py` を BYO ランタイムとして登録

対話ウィザードを使わず、以下の設定ファイルを用意する(BYO = Bring Your Own code)。

`agentcore.json`(ランタイム定義):

```json
{
  "runtimes": [
    {
      "name": "ImageSummaryAgent",
      "build": "CodeZip",
      "codeLocation": ".",
      "entrypoint": "src/image_summary_agent/app.py",
      "runtimeVersion": "PYTHON_3_12",
      "protocol": "HTTP"
    }
  ]
}
```

`aws-targets.json`(デプロイ先リージョン、NFR-1):

```json
[
  {
    "name": "default",
    "description": "Tokyo (ap-northeast-1)",
    "account": "<AWS_ACCOUNT_ID>",
    "region": "ap-northeast-1"
  }
]
```

または CLI に生成させる:

```bash
agentcore add agent --type byo \
  --name ImageSummaryAgent \
  --language Python \
  --code-location . \
  --entrypoint src/image_summary_agent/app.py \
  --protocol HTTP
```

- `codeLocation` はリポジトリルート(`pyproject.toml` を含む)。CLI が `uv sync` で `bedrock-agentcore` / `boto3` を解決する。
- `app.py` の `app`(ASGI アプリ)は **module として import** される(スクリプト実行しない)ため、相対 import のまま動作する。

### 3. ローカルで動作確認(`agentcore dev`)

`agentcore dev` は `.venv` 作成 → `uv sync` → uvicorn 起動を自動で行う。エージェントの入力は text prompt ではなく `{"image_base64", "media_type"}` の生 JSON(spec §3.2)なので、HTTP エンドポイントへ直接 POST して疎通確認する。

```bash
# ターミナル1
agentcore dev

# ターミナル2(Base64 画像を JSON で POST)
IMG=$(base64 -i path/to/image.png)
curl -s -X POST http://localhost:8080/invocations \
  -H 'Content-Type: application/json' \
  -d "{\"image_base64\": \"$IMG\", \"media_type\": \"image/png\"}"
```

### 4. デプロイ

```bash
agentcore deploy            # aws-targets.json の default(ap-northeast-1)へ
agentcore status            # デプロイ状態の確認
```

### 5. IAM(Bedrock 呼び出し権限)

`@aws/agentcore` が作成する AgentCore 実行ロールに、Bedrock 呼び出し権限を付与する。`jp.*` クロスリージョン推論プロファイルは推論先リージョン双方の基盤モデル ARN が必要(design §4)。

- `bedrock:InvokeModel` を、推論プロファイル `jp.amazon.nova-2-lite-v1:0` の ARN と、推論先リージョン(`ap-northeast-1` / `ap-northeast-3`)の基盤モデル ARN の**双方**に付与
- CloudWatch Logs 書き込み等の実行ロール既定権限は CLI が付与する

### 6. デプロイ後の疎通・パリティ確認

デプロイ済みランタイムにも、CLI の text prompt 形式ではなく生 JSON ペイロードを渡す。`bedrock-agentcore` の `invoke_agent_runtime` を用いる:

```bash
uv run python - <<'PY'
import base64, json, boto3
data = base64.b64encode(open("path/to/image.png", "rb").read()).decode()
payload = {"image_base64": data, "media_type": "image/png"}
client = boto3.client("bedrock-agentcore", region_name="ap-northeast-1")
resp = client.invoke_agent_runtime(
    agentRuntimeArn="<deployed-runtime-arn>",   # agentcore status で確認
    payload=json.dumps(payload).encode(),
)
print(resp["response"].read().decode())
PY
```

**パリティ確認**: 同一画像に対し、ローカル CLI(`python -m image_summary_agent.cli`)の出力と、デプロイ済みランタイムの出力が同一構造(`summary` / `text` / `tags`)になることを確認する(AC-10)。要約文はモデルの生成なので毎回同一とは限らないが、フィールド構造・エラーコードは一致する。

## リージョン対応状況

`ap-northeast-1` の AgentCore Runtime 対応は**確認済み**(2026-07-20、実アカウント)。

- [公式ドキュメントの対応リージョン一覧](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)に掲載
- `aws bedrock-agentcore-control list-agent-runtimes --region ap-northeast-1` が正常応答
- `jp.amazon.nova-2-lite-v1:0` が `ap-northeast-1` から ACTIVE

## 設定値

| 設定 | 既定値 | 上書き用環境変数 |
|---|---|---|
| リージョン | `ap-northeast-1` | `AGENT_REGION` |
| モデル ID | `jp.amazon.nova-2-lite-v1:0` | `AGENT_MODEL_ID` |

環境変数が未設定または空文字の場合は既定値を用いる。

## ステータス

- T-1〜T-6 実装済み(バリデーション / Bedrock 抽象化 / 要約コア / CLI / HTTP エントリポイント)。全テストパス。
- T-8 実装済み: `aws login` 用の依存を追加し、Bedrock クライアント生成時・モデル呼び出し時の例外を、型を問わず `BEDROCK_ERROR` のエラー JSON で返すようにした。
- ローカル CLI から実際の Bedrock を呼び出し、PNG 1 枚の要約に成功(2026-12-31)。
- T-7: 本 README にデプロイ設定・手順を確立。`ap-northeast-1` 対応は確認済み。**`ap-northeast-1` への実デプロイ(`agentcore deploy`)による最終的なローカル↔デプロイのパリティ確認はフォローアップ**として実施する。
