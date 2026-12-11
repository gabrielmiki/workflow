"""An agent that only lists what it can see in its container (WF-97 AC-03).

It writes every path under `/` (pruning /proc, /sys and /dev) to `<trial>/agent/files.txt`, so
smoke can check that the hidden tests are not there before the verifier runs.
"""

from harbor.agents.base import BaseAgent

FIND = r"find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -print"


class ListFiles(BaseAgent):
    @staticmethod
    def name():
        return "list-files"

    def version(self):
        return "1"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        result = await environment.exec(FIND)
        (self.logs_dir / "files.txt").write_text(result.stdout or "")
