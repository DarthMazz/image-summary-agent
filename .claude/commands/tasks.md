---
description: docs/requirements.md からタスクを洗い出し docs/tasks.md を生成する
---

# /tasks — タスク洗い出し

`docs/requirements.md` を読み、実装に必要なタスクを洗い出して `docs/tasks.md` を生成する。

## 前提チェック

- `docs/requirements.md` が存在しない、またはユーザーの承認を得ていない場合は中断し、先に `/requirements` を実行するよう案内する。

## 進め方

1. `docs/requirements.md` を読み込む。
2. 各機能要件・非機能要件をカバーするタスクに分解する。1タスクは1PRで完結する粒度を目安にする。
3. タスク間の依存関係と推奨着手順を明示する。
4. ドラフトをユーザーに提示し、フィードバックを反映してから `docs/tasks.md` に書き出す。

## docs/tasks.md の構成

- タスク一覧(番号付き: T-1, T-2, ...)
  - 各タスク: 目的 / 対応する要件番号(FR-x, NFR-x) / 完了条件 / 依存タスク
- 推奨着手順

生成後、次のステップとして `/spec` を案内する。

$ARGUMENTS
