"""The harness agent (WF-98, ADR-0007): a trial that is a run of the real harness.

Harbor loads it with ``-a bench.harbor_agents.harness:HarnessAgent``, the model with ``-m``, and
these kwargs with ``--ak``: ``task_dir`` (required, the task folder's absolute path: Harbor gives a
custom agent no task folder), ``ref`` (default ``HEAD``) and ``mode`` (``model`` or ``no-model``,
default ``model``). The steps are ``bench/harness_trial.py``'s; this adapter only hands them
Harbor's environment and the trial's ``agent/`` folder.
"""

from pathlib import Path

from harbor.agents.base import BaseAgent

from bench import harness_trial


class HarnessAgent(BaseAgent):
    def __init__(self, logs_dir, model_name=None, *, task_dir, ref="HEAD", mode="model", **kwargs):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        self.task_dir = Path(task_dir)
        self.ref = str(ref)  # Harbor parses --ak values as JSON when it can (a numeric sha)
        self.mode = mode

    @staticmethod
    def name():
        return "workflow-harness"

    def version(self):
        return "1"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        await harness_trial.run(environment, instruction, ref=self.ref, task_dir=self.task_dir,
                                mode=self.mode, model=self.model_name, logs_dir=self.logs_dir)
