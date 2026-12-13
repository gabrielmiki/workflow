# The second cap run: the stop ended the container too (2026-12-13, head 2383e26)

The cap fired at $0.50 as it should, then Harbor's verifier failed: `Failed to remove verifier reward files (exit code 1):
service "main" is not running`. So the trial was an error, and its closing cost read found nothing.

Cause: Harbor 0.28.0 starts the task's container with `command: [ "sh", "-c", "sleep infinity" ]`
(harbor/environments/docker/docker-compose-build.yaml). PID 1 is the shell and `sleep infinity` its child:

    1 ppid=0 sh -c sleep infinity
    7 ppid=1 sleep infinity

`kill(-1)` spares PID 1 but ends the sleep, and PID 1 then exits. The prototype (../../stop-prototype.txt), the Docker
test and the trial of ../first/diagnosis.md all ran `sleep infinity` as PID 1 itself, so none could show it.

Fix: the processes running before the agent's first exec (PID and start time) are listed, and the stop spares them.
