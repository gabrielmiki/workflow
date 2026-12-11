# WF-99 prototype: a pause, its answer, and the state, on a scratch install of HEAD

Install: `git archive HEAD` of this repository (3b82840), plain-feature's starting repo and its
`harness.toml`, `install.py <repo> --ci none --config <harness.toml>`, `h render`, committed.

```
$ python3 .harness/bin/h state show BENCH-1
null
rc=0
$ python3 .harness/bin/h signal emit --type human_pause --ticket BENCH-1 --phase normalize \
    --kv class=ac_approval --kv "question=Approve the ACs? A approve"
eac1885c79ba
rc=0
$ cat work/signals/signals.jsonl
{"at": "…", "checkout": "repo", "detail": {"class": "ac_approval", "question": "Approve the ACs? A approve"}, "id": "eac1885c79ba", "phase": "normalize", "session_id": "…", "ticket": "BENCH-1", "type": "human_pause"}
$ python3 .harness/bin/h signal resolve --ref eac1885c79ba --as approve
bb5228839728
rc=0
$ tail -1 work/signals/signals.jsonl
{"at": "…", "checkout": "repo", "detail": {"answered_at": "…", "ref": "eac1885c79ba", "resolution": "approve"}, "id": "bb5228839728", "phase": null, "session_id": "…", "ticket": "-", "type": "resolution"}
$ echo '{"ticket":"BENCH-1","status":"in_review"}' > .harness/run/state/BENCH-1.json
$ python3 .harness/bin/h state show BENCH-1
{"status": "in_review", "ticket": "BENCH-1"}
rc=0
```

The resume flag: `claude --help` lists `-c, --continue  Continue the most recent conversation in
the current directory`, `--no-session-persistence`, `--tools <tools...>` (`""` for none),
`--system-prompt`. The harness itself resumes a session with `--continue`
(`template/.harness/bin/core/ports/sessions.py`, the fleet worker command).
