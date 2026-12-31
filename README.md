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
| デプロイ CLI | [`@aws/agentcore`](https://github.com/aws/agentcore-cli)(Node.js 20.12 以上が必要) |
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

AWS 公式の `@aws/agentcore` CLI(1.8.1 で確認)で `ap-northeast-1` にデプロイする。CLI は AWS CDK を使い、CloudFormation スタックとして作成する。以下のコマンドは、すべてリポジトリのルートで実行する。

- デプロイ対象は `app/summarizer/`。`main.py` は `image_summary_agent.app` を起動するだけで、ローカルと同じコードが動く
- 必要な IAM ロールと権限は [`docs/iam.md`](docs/iam.md) を参照
- 初回は CDK の土台(`CDKToolkit` スタック)も作られる。既定で管理者権限のロールを含むため、検証後は削除する

### 1. CLI をインストールして設定する

```bash
npm install -g @aws/agentcore@1.8.1
```

CLI は既定で、アカウント全体の設定である CloudWatch Transaction Search を有効にする。スタックを削除しても戻らないため、デプロイ前に無効にする。

```bash
agentcore config transactionSearch false
```

### 2. デプロイ先を設定する

`agentcore/aws-targets.json` を作る。アカウント ID を含むため、コミットしない(`.gitignore` 済み)。

```json
[
  {
    "name": "default",
    "account": "<AWS_ACCOUNT_ID>",
    "region": "ap-northeast-1"
  }
]
```

### 3. ローカルでサーバーを起動して確認する

AgentCore と同じく `main.py` を直接実行する。

```bash
uv run --project app/summarizer python app/summarizer/main.py
```

別のターミナルから、Base64 画像を JSON で送る。

```bash
python3 -c 'import base64, json, sys; print(json.dumps({"image_base64": base64.b64encode(open(sys.argv[1], "rb").read()).decode(), "media_type": "image/png"}))' path/to/image.png \
  | curl -s -X POST http://localhost:8080/invocations -H 'Content-Type: application/json' -d @-
```

### 4. デプロイする

`src/` からモジュールを削除した場合は、先に `build/` も削除する(古いファイルがデプロイ物に残るため)。

作成されるリソースは、`agentcore build` の後に `agentcore/cdk/cdk.out/` のテンプレートで事前に確認できる。

```bash
agentcore build
```

```bash
agentcore deploy --region ap-northeast-1
```

### 5. デプロイ先を呼び出す

```bash
uv run python - path/to/image.png <<'PY'
import base64, json, sys, boto3
region = "ap-northeast-1"
runtimes = boto3.client("bedrock-agentcore-control", region_name=region).list_agent_runtimes()["agentRuntimes"]
arn = next(r["agentRuntimeArn"] for r in runtimes if r["agentRuntimeName"] == "ImageSummaryAgent_default_summarizer")
payload = {"image_base64": base64.b64encode(open(sys.argv[1], "rb").read()).decode(), "media_type": "image/png"}
resp = boto3.client("bedrock-agentcore", region_name=region).invoke_agent_runtime(
    agentRuntimeArn=arn, payload=json.dumps(payload).encode(), contentType="application/json"
)
print(resp["response"].read().decode())
PY
```

同じ画像をローカル CLI でも要約し、同一構造(`summary` / `text` / `tags`)になることを確認する(AC-10)。文面はモデルの生成のため毎回同じにはならない。

### 6. 削除する

スタックを消すだけでは、ログ、S3 バケット、サービスにリンクされたロールが残る。**削除は元に戻せない。** 3 と 4 は、同じアカウントで他の AgentCore Runtime や CDK アプリを使っていない場合にだけ行う。

1. アプリのスタックを削除する。`remove all` は `agentcore/agentcore.json` を空にするため、削除後に `git restore` で戻す(未コミットの編集も消えるので、先にコミットしておく)

   ```bash
   agentcore remove all --yes
   ```

   ```bash
   agentcore deploy --yes --region ap-northeast-1
   ```

   ```bash
   git restore agentcore/agentcore.json
   ```

2. ロググループを削除する。名前は次のコマンドで調べ、`aws logs delete-log-group --log-group-name <名前>` で消す

   ```bash
   aws logs describe-log-groups --region ap-northeast-1 --log-group-name-prefix /aws/bedrock-agentcore/runtimes/ImageSummaryAgent_ --query 'logGroups[].logGroupName'
   ```

3. サービスにリンクされたロールを削除する

   ```bash
   aws iam delete-service-linked-role --role-name AWSServiceRoleForBedrockAgentCoreRuntimeIdentity
   ```

4. CDK の土台を削除する

   ```bash
   aws cloudformation delete-stack --region ap-northeast-1 --stack-name CDKToolkit
   ```

   ```bash
   aws cloudformation wait stack-delete-complete --region ap-northeast-1 --stack-name CDKToolkit
   ```

   削除の完了後、残った S3 バケット `cdk-hnb659fds-assets-<AWS_ACCOUNT_ID>-ap-northeast-1` を空にして削除する。バージョニングが有効なため、すべてのバージョンを消す必要がある(コンソールの「空にする」が確実)

`CDKToolkit` の KMS キーは 30 日間「削除待ち」になった後、自動で消える。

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
- T-7 完了(2026-12-31): `ap-northeast-1` に実デプロイし、ローカルとデプロイ先で PNG / JPEG の要約とエラー 3 種(非対応形式・不正な Base64・サイズ超過)の構造とエラーコードが一致することを確認した。検証後、作成したリソースはすべて削除した(KMS キーは削除待ち)。
- 既知の課題: モデルの出力により、`tags` が仕様の 7 個を超えることや、要約に他言語の文字が混ざることがある。
