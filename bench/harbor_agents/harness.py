"""The harness agent (WF-98, ADR-0007): a trial that is a run of the real harness.

Harbor loads it with ``-a bench.harbor_agents.harness:HarnessAgent``, the model with ``-m``, and
these kwargs with ``--ak``: ``task_dir`` (required, the task folder's absolute path: Harbor gives a
custom agent no task folder), ``ref`` (default ``HEAD``) and ``mode`` (``model`` or ``no-model``,
default ``model``) and ``auth`` (``subscription`` or ``api-key``, WF-101: the credential is
read from this process's environment, which the ab command filtered, never from a kwarg) and
``cost_cap`` (USD, WF-102: the trial is stopped there; default none) and ``variant`` (WF-106: a
known-bad variant's name, applied to the ref's harness; default none). The
steps are ``bench/harness_trial.py``'s; this adapter only hands them Harbor's environment, its
agent context (which the trial fills with cost and tokens, WF-126) and the trial's ``agent/``
folder.
"""

import os
from pathlib import Path

from harbor.agents.base import BaseAgent

from bench import harness_trial


class HarnessAgent(BaseAgent):
    def __init__(self, logs_dir, model_name=None, *, task_dir, ref="HEAD", mode="model", auth=None,
                 cost_cap=None, variant=None, **kwargs):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        self.task_dir = Path(task_dir)
        self.ref = str(ref)  # Harbor parses --ak values as JSON when it can (a numeric sha)
        self.mode = mode
        self.auth = None if auth is None else str(auth)
        self.cost_cap = None if cost_cap is None else float(cost_cap)
        self.variant = None if variant is None else str(variant)

    @staticmethod
    def name():
        return "workflow-harness"

    def version(self):
        return "1"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        await harness_trial.run(environment, instruction, ref=self.ref, task_dir=self.task_dir,
                                mode=self.mode, model=self.model_name, logs_dir=self.logs_dir,
                                auth=self.auth, environ=os.environ, context=context, cost_cap=self.cost_cap,
                                variant=self.variant)
