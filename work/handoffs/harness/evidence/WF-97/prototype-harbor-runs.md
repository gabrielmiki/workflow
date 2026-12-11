# Prototype runs, Harbor 0.28.0 (2026-12-11), before the ACs were approved

Task: a throwaway Harbor task (python:3.12-slim; /app/main.py prints 'hi'; the solution makes it print 'hello'; tests/test.sh runs unittest and writes reward.txt).

## 1. oracle
$ uvx --from harbor==0.28.0 harbor run -p demo -a oracle -o jobs -q
exit 0; 'Total runtime: 14s' (22 s wall, image cached)
Layout: jobs/<job>/result.json (the job) and jobs/<job>/<task>__<id>/{result.json, agent/, verifier/{reward.txt,test-stdout.txt}}
Trial result.json keys: schema_version, id, task_name, trial_name, trial_uri, task_id, source, task_checksum, config, agent_info, agent_result, verifier_result, verifier_environment_mode, exception_info, started_at, finished_at, environment_setup, agent_setup, agent_execution, verifier, step_results, reward_valid
verifier_result: {"rewards": {"reward": 1.0}}
exception_info: null
The verifier listed /tests (ls -la /tests > /logs/verifier/ls.txt): test.sh, test_outputs.py: Harbor copies tests/ in at verify time.

## 2. a custom agent from outside Harbor's environment
$ PYTHONPATH=<dir holding probeagents/> uvx --from harbor==0.28.0 harbor run -p demo -a probeagents.lister:Lister -o jobs -q
exit 0. The agent ran: find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -print, and wrote self.logs_dir/'files.txt'.
The file landed on the host at jobs/<job>/demo__<id>/agent/files.txt: 5580 lines.
Lines starting /tests: 0. Lines starting /app: /app /app/main.py 
Paths named test.sh or test_outputs.py anywhere: 0
