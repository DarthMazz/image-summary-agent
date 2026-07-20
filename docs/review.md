# レビュー対象: T-1 プロジェクト基盤 / 1回目

対象成果物: `pyproject.toml`, `src/image_summary_agent/__init__.py`

## 判定: 合格

must 指摘は 0 件。完了条件(依存関係 bedrock-agentcore / boto3 / pytest の定義、pytest 実行可能)を満たしていることをレビュアー自身の実行で確認した。

## 検証項目と結果

| # | 観点 | 検証方法(実行コマンド) | 結果 |
|---|---|---|---|
| 1 | design §5: 3 依存が `~=` 指定 | `pyproject.toml` 目視 + `egg-info/requires.txt` 確認 | 合格。`bedrock-agentcore~=1.18` / `boto3~=1.35`(dependencies)、`pytest~=8.0`(optional-dependencies.dev)— design §5 の表と完全一致 |
| 2 | design §5: Python 3.12+ 要求 | `pyproject.toml` の `requires-python = ">=3.12"` / `.venv/bin/python --version` → `Python 3.12.10` | 合格 |
| 3 | design §2: src レイアウト整合 | `src/image_summary_agent/__init__.py` の存在確認 + `[tool.setuptools.packages.find] where = ["src"]` | 合格。design §2 のモジュール構成 `src/image_summary_agent/` と整合 |
| 4 | pytest 実行 | `.venv/bin/python -m pytest` | 合格。`collected 0 items`、終了コード 5(テスト 0 件時の正常挙動)。`configfile: pyproject.toml`, `testpaths: tests` が認識されている |
| 5 | パッケージ import | `.venv/bin/python -c "import image_summary_agent"` | 合格。`src/image_summary_agent/__init__.py` から import 成功(editable install) |
| 6 | 依存の実インストール確認 | `importlib.metadata.version` で確認 | 合格。bedrock-agentcore 1.18.1 / boto3 1.43.51 / pytest 8.4.2 — いずれも指定子を満たす |
| 7 | 品質: 認証情報ハードコード | `pyproject.toml` / `__init__.py` 全文確認 | 問題なし。認証情報・リージョン・モデル ID 等の記載なし |
| 8 | 品質: スコープ外実装の有無 | `src/image_summary_agent/` 配下の一覧確認 | 問題なし。`__init__.py`(docstring のみ)以外の実装ファイルなし。config/errors 等は未実装だが次タスクのスコープであり指摘対象外 |
| 9 | 品質: 生成物の管理 | `.gitignore` 確認 | 問題なし。`.venv/` `.pytest_cache/` `*.egg-info/` `__pycache__/` は ignore 済み |

## 指摘事項

must 指摘: なし。

| 対象 | 内容 | 修正の方向性 | 重要度 |
|---|---|---|---|
| `pyproject.toml`(設計方針との齟齬の共有) | design §5 の文言は「マイナーバージョンまで固定する `~=`」だが、2 要素指定子 `~=1.35` は PEP 440 上「>=1.35, ==1.*」を意味し、実際にはメジャーのみ固定でマイナー更新を許容する。現に .venv には boto3 1.43.51(マイナー 35→43)がインストールされている。マイナーまで固定するなら `~=1.35.0` 形式が必要 | pyproject は design §5 の表の表記(`~=1.35` 等)と完全一致しており実装側の落ち度ではない。design の表自体がこの表記のため合格判定に影響しないが、方針の文言と指定子の実挙動の齟齬は design 側で明確化するのが望ましい(実装を変える場合は design の更新とセットで) | should |

## 良かった点

- 依存関係が design §5 の表と一字一句一致しており、pytest を dev extra に分離する構成も適切
- `[tool.pytest.ini_options] testpaths = ["tests"]` により pytest の探索範囲が明示され、実行可能な状態が整っている
- `__init__.py` は docstring のみでスコープを厳守しており、先行実装の混入がない
