"""AgentCore Runtime の起動用ファイル(design §4)。

AgentCore はこのファイルを直接実行する。処理はすべて
``image_summary_agent.app`` にあり、ここにはロジックを置かない。
"""

from image_summary_agent.app import app

if __name__ == "__main__":
    app.run()
