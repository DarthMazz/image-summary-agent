"""HTTP エントリポイント(design §2 / §3.4 の app.py 節, spec §3.2 / §3.3 / §3.4)。

FR-2。``BedrockAgentCoreApp`` の ``@app.entrypoint`` で payload の dict を
受け取り、検証 → 要約の結果を dict で返す。境界層としての責務は
「入力の受け取り」と「例外 → エラー JSON への変換」のみ(design §1)。

- 成功時: CLI と同一構造の結果 dict を返す(spec §3.3, S-2 / S-6, AC-10)
- ``ImageSummaryError`` 捕捉時: エラー JSON を返す
  (spec §3.4, E-3 / E-5, AC-6)

CLI(``cli.py``)と検証・要約・解釈のロジックを共有する(FR-3)。
"""

from __future__ import annotations

from bedrock_agentcore import BedrockAgentCoreApp

from .bedrock import make_bedrock_invoker
from .config import Config
from .errors import ImageSummaryError
from .summarizer import summarize
from .validation import load_image_from_payload

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload: dict) -> dict:
    """AgentCore Runtime のエントリポイント(design §3.4)。

    1. ``load_image_from_payload`` で payload を検証(spec §3.2)
    2. ``summarize``(invoker は ``make_bedrock_invoker(Config.from_env())``)
    3. 成功時: 結果 dict を返す(spec §3.3)
    4. ``ImageSummaryError`` 捕捉時: エラー JSON を返す(spec §3.4)
    """
    try:
        image = load_image_from_payload(payload)
        return summarize(image, make_bedrock_invoker(Config.from_env())).to_dict()
    except ImageSummaryError as e:
        return e.to_error_dict()


if __name__ == "__main__":
    app.run()
