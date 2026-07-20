"""設定(design §2 / §3.1, spec §6)。

リージョンとモデル ID を保持する。既定値は ``ap-northeast-1`` と
国内クロスリージョン推論プロファイル ``jp.amazon.nova-2-lite-v1:0`` で、
環境変数 ``AGENT_REGION`` / ``AGENT_MODEL_ID`` で上書きできる。
環境変数が未設定または空文字の場合は既定値を用いる(spec §6)。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_REGION: str = "ap-northeast-1"  # NFR-1
DEFAULT_MODEL_ID: str = "jp.amazon.nova-2-lite-v1:0"  # NFR-2 (Amazon Nova 2 Lite)

ENV_REGION: str = "AGENT_REGION"
ENV_MODEL_ID: str = "AGENT_MODEL_ID"


@dataclass(frozen=True)
class Config:
    """リージョンとモデル ID の設定(design §3.1)。"""

    region: str
    model_id: str

    @classmethod
    def from_env(cls) -> "Config":
        """環境変数から設定を組み立てる(spec §6)。

        ``AGENT_REGION`` / ``AGENT_MODEL_ID`` が未設定または空文字の場合は
        既定値を用いる。
        """
        return cls(
            region=os.environ.get(ENV_REGION) or DEFAULT_REGION,
            model_id=os.environ.get(ENV_MODEL_ID) or DEFAULT_MODEL_ID,
        )
