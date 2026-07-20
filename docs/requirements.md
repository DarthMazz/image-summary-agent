# 要件定義 — 画像要約エージェント

## 概要

AWS Bedrock AgentCore の機能検証を目的とした、画像要約エージェント。1 枚の画像を受け取り、日本語の要約・画像内テキスト・分類タグを構造化 JSON で返す。

実運用は想定していない。AgentCore を使ったエージェントをローカルで動かし、そのまま AgentCore Runtime にデプロイして同じ結果を得る、という一連の流れを通すことを主目的とする。

## ユースケース

1. 開発者がローカルの CLI に画像ファイルパスを渡し、要約結果を標準出力で確認する
2. AgentCore Runtime にデプロイし、HTTP エンドポイントに Base64 画像を投げて 1 と同じ結果を得る

## 機能要件

- **FR-1** ローカル画像ファイルパスを引数に取る CLI を提供する
- **FR-2** AgentCore Runtime の HTTP エントリポイントで Base64 エンコードされた画像を受け取る
- **FR-3** CLI と HTTP エントリポイントは同一の要約ロジックを共有する
- **FR-4** 入力画像は PNG / JPEG 形式、1 リクエストにつき 1 枚、5MB 以下とする
- **FR-5** 出力は以下のフィールドを持つ JSON とする
  - `summary` — 日本語の要約文(数文程度)
  - `text` — 画像内から読み取れた文字列。読み取れる文字がなければ空文字
  - `tags` — 分類・検索に使う短いキーワードの配列
- **FR-6** 以下は異常終了させず、理由が判別できるエラーとして返す
  - 非対応の画像形式
  - サイズ上限(5MB)の超過
  - ファイルが存在しない
- **FR-7** モデル出力が JSON として解釈できない場合もエラーとして扱い、生の出力を握り潰さない

## 非機能要件

- **NFR-1** リージョンは `ap-northeast-1` を使用する
- **NFR-2** 推論モデルは日本国内クロスリージョン推論プロファイル(`jp.anthropic.claude-sonnet-4-5-20250929-v1:0`)を利用する。モデル ID は設定値として差し替え可能にする
  - 当初は APAC プロファイル(`apac.anthropic.claude-sonnet-4-5-*`)を想定していたが、`ap-northeast-1` から利用可能な Claude Sonnet 4.5 のプロファイルは `jp.*` と `global.*` の2つであることを確認済み(2026-07-20)。推論を国内(ap-northeast-1 / ap-northeast-3)に留められる `jp.*` を採用する
- **NFR-3** 実行環境は Python 3.12+、テストフレームワークは pytest
- **NFR-4** レイテンシ・スループット・コストの数値目標は設けない(検証用途のため)
- **NFR-5** 要約ロジックは Bedrock 呼び出しをモック可能な形に分離し、AWS 認証情報なしでテストできること

## 制約・前提

- AWS 認証情報はローカルの標準クレデンシャルチェーン(環境変数 / `~/.aws/credentials` / IAM ロール)から取得する
- ローカル実行時とデプロイ後で同一のコードが動作すること。デプロイは `agentcore` CLI を用いる
- ✅ `ap-northeast-1` における AgentCore Runtime の対応は確認済み(2026-07-20)。[公式ドキュメントの対応リージョン一覧](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)に加え、`aws bedrock-agentcore-control list-agent-runtimes --region ap-northeast-1` が正常応答することを実アカウントで確認した

## スコープ外

- 認証・認可の独自実装(AgentCore 既定の IAM に委ねる)
- 要約結果の永続化(DB / S3 への保存)
- マルチターン対話および AgentCore Memory の利用
- 監視・ロギング基盤(CloudWatch ダッシュボード等)の整備
- 複数画像の一括要約
