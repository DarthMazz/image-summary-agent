# image-summary-agent

AWS Bedrock AgentCore + Python による画像要約エージェントを、スペック駆動で開発するリポジトリ。

## 開発フロー

以下のフェーズを必ず順番に進める。前のフェーズの成果物が存在しない状態で次のフェーズを開始してはならない。

1. **要件壁打ち** — `/requirements` でユーザーと対話しながら要件を整理する
2. **要件確定** — 合意した要件を `docs/requirements.md` に書き出す(🚧 承認ゲート)
3. **タスク洗い出し** — `/tasks` で `docs/requirements.md` からタスク一覧 `docs/tasks.md` を作成する
4. **仕様** — `/spec` で `docs/spec.md`(振る舞い仕様)を作成する
5. **設計** — `/design` で `docs/design.md`(技術設計)を作成する
6. **実装** — `implementer` サブエージェントが `docs/spec.md` と `docs/design.md` のみを入力として `src/` に実装する
7. **テスト** — `tester` サブエージェントが `docs/spec.md` のみからテストを作成し pytest で実行する
8. **レビュー** — `reviewer` サブエージェントが仕様と成果物を照合して独立レビューし `docs/review.md` を出力する

## 承認ゲート(人間の承認が必須)

- **要件確定時**: `docs/requirements.md` の内容にユーザーが明示的に承認を出すまで、タスク洗い出し以降へ進まない
- **PRマージ時**: PR のマージは必ずユーザーが行う。エージェントは自分でマージしない

## レビュー差し戻しルール

- レビューで NG(`docs/review.md` の判定が不合格)の場合、指摘事項を implementer に渡して実装を差し戻す
- **差し戻しは最大2回まで**。2回の差し戻し後もレビューが NG の場合は作業を停止し、状況を整理してユーザーに判断を仰ぐ

## 成果物の対応関係

| フェーズ | 成果物 | 入力 |
|---|---|---|
| 要件 | `docs/requirements.md` | ユーザーとの壁打ち |
| タスク | `docs/tasks.md` | `docs/requirements.md` |
| 仕様 | `docs/spec.md` | `docs/requirements.md`, `docs/tasks.md` |
| 設計 | `docs/design.md` | `docs/spec.md` |
| 実装 | `src/` | `docs/spec.md`, `docs/design.md` **のみ** |
| テスト | `tests/` | `docs/spec.md` **のみ** |
| レビュー | `docs/review.md` | `docs/spec.md`, `docs/design.md`, `src/`, `tests/` |

実装は仕様・設計以外(会話履歴やレビュー以外の口頭指示など)を根拠にしない。仕様に不足があればまず仕様を更新する。

## 技術スタック

- Python 3.12+
- AWS Bedrock AgentCore
- pytest(テスト)
