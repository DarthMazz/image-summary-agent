# IAM ロールと権限

ローカル実行・デプロイ・実行・呼び出し・削除で必要になる IAM の情報をまとめる。`@aws/agentcore` 1.8.1 が生成した CloudFormation テンプレートと、CDK 2.1126.0 の bootstrap テンプレートの内容に基づく(2026-12-31 時点)。CLI や CDK の版が変わると内容も変わりうる。

## 全体像

| 場面 | 使うもの | 作成者 | 自分で用意するか |
|---|---|---|---|
| ローカル CLI の実行 | 自分の IAM ユーザー / ロール | 利用者 | 必要 |
| デプロイ・削除 | 自分の IAM ユーザー / ロール + CDK の土台のロール | 利用者 / CLI | 前者のみ必要 |
| Runtime の実行 | AgentCore 実行ロール | CLI(アプリのスタック内) | 不要 |
| デプロイ済み Runtime の呼び出し | 自分の IAM ユーザー / ロール | 利用者 | 必要 |

## 1. AgentCore 実行ロール(Runtime が使う)

アプリのスタック `AgentCore-ImageSummaryAgent-default` の中に自動で作られ、スタックの削除と一緒に消える。

**信頼ポリシー**: `bedrock-agentcore.amazonaws.com` が `sts:AssumeRole` できる。`aws:SourceAccount` が自アカウント、`aws:SourceArn` が `runtime/ImageSummaryAgent_default_summarizer*` の場合に限られる。

**CLI が付与する権限**:

| 目的 | アクション | リソース | 本アプリで必要か |
|---|---|---|---|
| モデル呼び出し | `bedrock:InvokeModel`, `InvokeModelWithResponseStream`, `CountTokens` | 全リージョンの基盤モデル、自アカウントの推論プロファイル | `InvokeModel` のみ使う |
| アプリコードの読み取り | `s3:GetObject*`, `GetBucket*`, `List*` | CDK の土台の S3 バケット | 必要 |
| ログの書き込み | `logs:CreateLogGroup`, `CreateLogStream`, `PutLogEvents`, `DescribeLogGroups`, `DescribeLogStreams` | `/aws/bedrock-agentcore/runtimes/*`(`DescribeLogGroups` は全ロググループ) | 必要 |
| ログの読み取りとポリシー設定 | `logs:GetLogEvents`, `FilterLogEvents`, `PutResourcePolicy` | `/aws/bedrock-agentcore/runtimes/*` | 使わない |
| トレースとメトリクス | `xray:Put*`, `xray:GetSampling*`, `cloudwatch:PutMetricData` | `*`(メトリクスは名前空間 `bedrock-agentcore` のみ) | 計装を無効にしているため使わない |
| Identity のトークン取得 | `bedrock-agentcore:GetWorkloadAccessToken*` | 自アカウントの workload identity | 使わない |
| 構成バンドルの参照 | `bedrock-agentcore:Get/ListConfigurationBundle*` | 自アカウントの構成バンドル | 使わない |

### モデル呼び出しを絞る場合

CLI の既定は広い。自前のロールに絞る場合の例を示す(この形での動作は未検証)。`jp.*` はクロスリージョン推論のため、推論プロファイルと、推論先の両リージョンの基盤モデルの**双方**が必要になる。

```json
{
  "Effect": "Allow",
  "Action": "bedrock:InvokeModel",
  "Resource": [
    "arn:aws:bedrock:ap-northeast-1:<ACCOUNT_ID>:inference-profile/jp.amazon.nova-2-lite-v1:0",
    "arn:aws:bedrock:ap-northeast-1::foundation-model/amazon.nova-2-lite-v1:0",
    "arn:aws:bedrock:ap-northeast-3::foundation-model/amazon.nova-2-lite-v1:0"
  ]
}
```

自前のロールを使うには、`agentcore/agentcore.json` のランタイムに `executionRoleArn` を指定する。その場合、CLI はロールに権限を追加しないため、上の表の「必要」の権限をすべて自分で付ける。

## 2. CDK の土台のロール(デプロイと削除に使う)

`CDKToolkit` スタックが作る。アカウントとリージョンの組み合わせごとに 1 回だけ作られ、同じ場所の他の CDK アプリと共有される。名前の末尾には `-<ACCOUNT_ID>-ap-northeast-1` が付く。

| ロール | 使う主体 | 主な権限 |
|---|---|---|
| `cdk-hnb659fds-deploy-role` | 自アカウントの利用者 | CloudFormation スタックの作成・更新・削除、`cfn-exec-role` の `iam:PassRole` |
| `cdk-hnb659fds-cfn-exec-role` | CloudFormation | **`AdministratorAccess`**(既定)。スタック内のリソースを実際に作成・削除する |
| `cdk-hnb659fds-file-publishing-role` | 自アカウントの利用者 | S3 バケットへのアプリコードのアップロード |
| `cdk-hnb659fds-image-publishing-role` | 自アカウントの利用者 | ECR へのイメージの登録(CodeZip では使わない) |
| `cdk-hnb659fds-lookup-role` | 自アカウントの利用者 | `ReadOnlyAccess`(`kms:Decrypt` は拒否) |

`cfn-exec-role` は強い権限を持つため、CDK を使い続けないなら検証後に `CDKToolkit` ごと削除する。

## 3. サービスにリンクされたロール

初回デプロイ時に、AgentCore が `AWSServiceRoleForBedrockAgentCoreRuntimeIdentity` を自動で作る。スタックには含まれないため、スタックを削除しても残る。他の Runtime がなければ `aws iam delete-service-linked-role` で削除できる。

## 4. 利用者の IAM ユーザー / ロール

| 場面 | 必要な権限 |
|---|---|
| ローカル CLI の実行 | `bedrock:InvokeModel`(リソースは上の JSON と同じ) |
| 初回デプロイ(土台の作成) | CloudFormation、IAM ロールとポリシー、S3 バケット、ECR リポジトリ、SSM パラメータの作成権限 |
| 2 回目以降のデプロイ、アプリのスタックの削除 | 土台の `deploy` / `file-publishing` / `lookup` ロールへの `sts:AssumeRole`、`cloudformation:DescribeStacks` |
| デプロイ済み Runtime の呼び出し | `bedrock-agentcore:InvokeAgentRuntime`(Runtime とそのエンドポイントの ARN) |
| 土台とログの削除 | 初回デプロイで作った各リソースの削除権限、`s3:DeleteObjectVersion`、`logs:DeleteLogGroup`、`iam:DeleteServiceLinkedRole` |

ここに挙げたのはテンプレートから整理した主な権限で、最小権限として 1 つずつ検証したものではない。検証で使った IAM ユーザーは、これより広い権限を持つ。
