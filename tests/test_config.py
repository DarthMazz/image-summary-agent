"""設定値のテスト。

根拠: docs/spec.md §6 のみ。

- 既定値: リージョン ``ap-northeast-1``、モデル ID ``jp.amazon.nova-2-lite-v1:0``
- 上書き用環境変数: ``AGENT_REGION`` / ``AGENT_MODEL_ID``
- 環境変数が未設定または空文字の場合は既定値を用いる
- AC-12: すべてのテストが AWS 認証情報なしで実行できる(autouse フィクスチャ)
"""

from __future__ import annotations

import pytest

from image_summary_agent.config import Config

DEFAULT_REGION = "ap-northeast-1"
DEFAULT_MODEL_ID = "jp.amazon.nova-2-lite-v1:0"


@pytest.fixture(autouse=True)
def _no_aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-12: すべてのテストが AWS 認証情報なしで実行できることを保証する。"""
    for var in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
        "AWS_SHARED_CREDENTIALS_FILE",
    ):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture(autouse=True)
def _clean_agent_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """各テストを AGENT_REGION / AGENT_MODEL_ID 未設定の状態から開始する。"""
    monkeypatch.delenv("AGENT_REGION", raising=False)
    monkeypatch.delenv("AGENT_MODEL_ID", raising=False)


class TestConfigFromEnv:
    def test_defaults_when_env_unset(self) -> None:
        """§6: 環境変数が未設定の場合は既定値を用いる。"""
        config = Config.from_env()
        assert config.region == DEFAULT_REGION
        assert config.model_id == DEFAULT_MODEL_ID

    def test_defaults_when_env_empty_string(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """§6: 環境変数が空文字の場合も既定値を用いる。"""
        monkeypatch.setenv("AGENT_REGION", "")
        monkeypatch.setenv("AGENT_MODEL_ID", "")
        config = Config.from_env()
        assert config.region == DEFAULT_REGION
        assert config.model_id == DEFAULT_MODEL_ID

    def test_region_override_via_agent_region(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """§6: AGENT_REGION でリージョンを上書きできる(NFR-1)。"""
        monkeypatch.setenv("AGENT_REGION", "us-west-2")
        config = Config.from_env()
        assert config.region == "us-west-2"
        # モデル ID は未設定なので既定値のまま
        assert config.model_id == DEFAULT_MODEL_ID

    def test_model_id_override_via_agent_model_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """§6: AGENT_MODEL_ID でモデル ID を上書きできる(NFR-2)。"""
        monkeypatch.setenv("AGENT_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")
        config = Config.from_env()
        assert config.model_id == "anthropic.claude-3-haiku-20240307-v1:0"
        # リージョンは未設定なので既定値のまま
        assert config.region == DEFAULT_REGION

    def test_both_overrides_together(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """§6: 両方の環境変数を同時に上書きできる。"""
        monkeypatch.setenv("AGENT_REGION", "eu-central-1")
        monkeypatch.setenv("AGENT_MODEL_ID", "custom.model-v9:9")
        config = Config.from_env()
        assert config.region == "eu-central-1"
        assert config.model_id == "custom.model-v9:9"

    def test_one_empty_one_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """§6: 片方が空文字・片方が設定済みの場合、それぞれ独立に判定される。"""
        monkeypatch.setenv("AGENT_REGION", "")
        monkeypatch.setenv("AGENT_MODEL_ID", "custom.model-v1:0")
        config = Config.from_env()
        assert config.region == DEFAULT_REGION
        assert config.model_id == "custom.model-v1:0"
