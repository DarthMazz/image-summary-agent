"""設定値のテスト。

根拠: docs/spec.md §6 / §6.1 のみ。

- 既定値: リージョン ``ap-northeast-1``、モデル ID ``jp.amazon.nova-2-lite-v1:0``
- 上書き用環境変数: ``AGENT_REGION`` / ``AGENT_MODEL_ID``
- 環境変数が未設定または空文字の場合は既定値を用いる
- §6.1 / AC-15: 必須依存だけで ``awscrt`` が導入され、``aws login`` の認証情報を読み込める
- AC-12: すべてのテストが AWS 認証情報なしで実行できる(autouse フィクスチャ)
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
from datetime import datetime, timedelta, timezone
from importlib.metadata import PackageNotFoundError, requires
from pathlib import Path

import boto3
import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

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


# ---------------------------------------------------------------------------
# §6.1 / AC-15: aws login の認証情報に必要な依存
# ---------------------------------------------------------------------------


def _required_distributions(name: str) -> set[str]:
    """extras を指定せずに導入したとき、推移的に必須となる配布物名を返す。"""
    found: set[str] = set()
    seen: set[tuple[str, str]] = set()
    pending = [(canonicalize_name(name), "")]
    while pending:
        dist, extra = pending.pop()
        if (dist, extra) in seen:
            continue
        seen.add((dist, extra))
        try:
            requirements = [Requirement(line) for line in requires(dist) or []]
        except PackageNotFoundError:
            continue
        for req in requirements:
            if req.marker and not req.marker.evaluate({"extra": extra}):
                continue
            child = canonicalize_name(req.name)
            found.add(child)
            pending.extend((child, e) for e in ("", *req.extras))
    return found


class TestAwsLoginDependency:
    def test_ac15_awscrt_is_a_mandatory_dependency(self) -> None:
        """AC-15: awscrt が extras なしの必須依存に含まれ、import できる。

        テスト環境には dev extra も入るため、import の成否だけでなく
        必須依存の宣言をたどって確認する。
        """
        assert "awscrt" in _required_distributions("image-summary-agent")
        importlib.import_module("awscrt")

    def test_6_1_aws_login_credentials_are_loadable(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """§6.1 / AC-15: aws login のキャッシュを標準チェーンで読み込める。

        一時ディレクトリに有効期限内のダミーのキャッシュを置く(通信は発生しない)。
        """
        for name in list(os.environ):
            if name.startswith("AWS_"):
                monkeypatch.delenv(name)
        login_session = "arn:aws:iam::123456789012:user/test"
        config_file = tmp_path / "config"
        config_file.write_text(
            f"[default]\nlogin_session = {login_session}\n", encoding="utf-8"
        )
        cache_dir = tmp_path / "login-cache"
        cache_dir.mkdir()
        cache_key = hashlib.sha256(login_session.encode("utf-8")).hexdigest()
        expires_at = datetime.now(timezone.utc) + timedelta(hours=12)
        (cache_dir / f"{cache_key}.json").write_text(
            json.dumps(
                {
                    "accessToken": {
                        "accessKeyId": "dummy-access-key",
                        "secretAccessKey": "dummy-secret-key",
                        "sessionToken": "dummy-session-token",
                        "accountId": "123456789012",
                        "expiresAt": expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                    "tokenType": "urn:aws:params:oauth:token-type:access_token_sigv4",
                    "refreshToken": "dummy-refresh-token",
                    "idToken": "dummy-id-token",
                    "clientId": "arn:aws:signin:::devtools/same-device",
                    "dpopKey": "dummy-dpop-key",
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("AWS_CONFIG_FILE", str(config_file))
        monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "credentials"))
        monkeypatch.setenv("AWS_LOGIN_CACHE_DIRECTORY", str(cache_dir))
        monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")

        credentials = boto3.Session().get_credentials()

        assert credentials is not None
        assert credentials.method == "login"
        assert credentials.get_frozen_credentials().access_key == "dummy-access-key"
