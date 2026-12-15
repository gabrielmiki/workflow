"""Deliberate breaks of the WF-110 code, each run against the ticket's tests in a scratch copy of the repository.

    python3 mutate.py <scratch copy> <first> <last>"""
import subprocess
import sys
from pathlib import Path

C = Path(sys.argv[1])
P, S, A = "bench/publish.py", "bench/scan.py", "bench/ab.py"
WRITE = "            _write_data(args, ready, run_dir, noise, validation, started, ended)\n"
SCRUB = "    finally:\n        scrub.scrub(run_dir, secrets)\n"
M = [
    # publish
    (P, '    _scan(files, environ)\n', '', "03 04 05"),
    (P, '        _scan({"the PR\'s text": body.encode()}, environ)\n', '', "05"),
    (P, 'scrub.credential(entry["auth"], environ)  #', 'pass  #', "03"),
    (P, 'made, "")', 'made)', "09"),
    (P, 'if f"refs/heads/{branch}" in tips:', 'if False:', "09"),
    (P, 'if git("for-each-ref", f"refs/heads/{branch}"):', 'if False:', "09"),
    (P, '"--no-write-fetch-head", ', '', "02"),
    (P, '"--no-follow-tags", ', '', "02"),
    (P, 'push = ["git", "push", "--quiet", ', 'push = ["git", "push", "--quiet", "--no-verify", ', "08"),
    (P, 'push = ["git", "push", "--quiet", ', 'push = ["git", "push", "--quiet", "--set-upstream", ', "02"),
    (P, 'scrub.without_secrets(environ).items() if k not in ELSEWHERE', 'scrub.without_secrets(environ).items()', "01"),
    (P, 'scrub.without_secrets(environ).items() if', 'environ.items() if', "01"),
    (P, '"TZ": "UTC", ', '', "01"),
    (P, '"GIT_TERMINAL_PROMPT": "0", ', '', "01"),
    (P, '"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,', '', "01"),
    (P, 'stdin=subprocess.DEVNULL if data is None', 'stdin=None if data is None', "01"),
    (P, 'os.killpg(p.pid, signal.SIGKILL)', 'p.kill()', "08"),
    (P, 'cwd=root, env=env', 'env=env', "01 02"),
    (P, '{shlex.join(push)} && {shlex.join(create)}', '{" ".join(push)} && {" ".join(create)}', "08"),
    (P, 'f"{owner.group(1)}:{branch}" if owner else branch', 'branch', "01"),
    (P, "if any(parent.is_symlink() for parent in path.parents if run_dir in parent.parents):", "if False:", "09"),
    (P, 'files = _read(run_dir, _names(run_dir) if commit else [REPORT])', 'files = _read(run_dir, _names(run_dir))', "03"),
    (P, 'set(entry) != set(KEYS) or ', '', "09"),
    (P, 'entry["run"] != run or ', '', "09"),
    (P, "names += FLOOR", "names += [n for n in FLOOR if os.path.lexists(run_dir / n)]", "09"),
    (P, '("refs/remotes/origin/HEAD", "refs/remotes/origin/main")', '("refs/remotes/origin/main",)', "08"),
    (P, '("refs/remotes/origin/HEAD", "refs/remotes/origin/main")', '("refs/remotes/origin/HEAD",)', "08"),
    (P, "data, why = floor.read_bytes(path, MAX_FILE)", "data, why = (path.read_bytes() if path.is_file() else None), None", "09"),
    (P, "else None if known_bad.RUN.fullmatch(folder.name) else", "else None if True else", "09"),
    # scan
    (S, 'run[start:]', 'run[0:]', "03 04 05"),
    (S, '.translate(bytes.maketrans(b"-_", b"+/"))', '', "03"),
    (S, 'part + b"=" * (-len(part) % 4)', 'part[:len(part) // 4 * 4]', "03 05"),
    (S, "_DEPTH = 6", "_DEPTH = 0", "03 04 05"),
    (S, "_DEPTH = 6", "_DEPTH = 3", "03 04 05"),
    (S, 'text.replace(b"\\0", b"") for text in found + plain', 'text for text in found + plain', "03 04 05"),
    (S, '_COLOUR.sub(b" ", ', '(lambda x: x)(', "05"),
    (S, 'urllib.parse.unquote_to_bytes(text) if b"%" in text else text', 'text', "05"),
    (S, '[A-Za-z0-9+/_-])+")', '[A-Za-z0-9+/_-]){7,}")', "03 05"),
    (S, '_split(b"PRIVATEKEY-----", b"", 0)', 'b"PRIVATE KEY-----"', "04"),
    (S, '(-len(part) % 4)).replace(b"\\0", b"")', '(-len(part) % 4))', "03"),
    (S, '_GAP = rb"\\s*"', '_GAP = rb""', "03 04 05"),
    (S, 'split(identity.homes, rb"(?!" + _ALNUM + rb")")', 'split(identity.homes)', "05"),
    (S, 'words(identity.users), re.I', 'words(identity.users)', "05"),
    (S, 'words(identity.hosts), re.I', 'words(identity.hosts)', "05"),
    (S, 'return [rb"(?<!" + _ALNUM + rb")" +', 'return [', "05"),
    (S, 're.escape(v.encode()) + rb"(?!" + _ALNUM + rb")" for v in values]', 're.escape(v.encode()) for v in values]', "05"),
    (S, 'environ.get("LOGNAME") or ""', '""', "05"),
    (S, 'homes, users = [account.pw_dir], [account.pw_name]', 'homes, users = [], [account.pw_name]', "05"),
    (S, 'else [host, short]', 'else [host]', "05 07"),
    (S, 'if short.lower() == "localhost"', 'if host == "localhost"', "05"),
    (S, 'h.rstrip("/") for h in homes', 'h for h in homes', "05"),
    (S, 'for v in values if v))', 'for v in values))', "05"),
    (S, "except KeyError:", "except ZeroDivisionError:", "05"),
    (S, '|(?<!" + _ALNUM + rb")(?:"', '|(?:"', "04"),
    # ab
    (A, "        _check_words(args, environ)\n", "", "07"),
    (A, '"config", "--local", "--get"', '"config", "--get"', "07"),
    (A, "if hits := _scanner(environ).find(label.encode()):", "if hits := ():", "07"),
    (A, "len(label) > MAX_LABEL or ", "", "07"),
    (A, " or not label.isprintable()", "", "07"),
    (A, "    return tasks[:LEVELS[args.level][0]]", "    return tasks", "07"),
    (A, "    if args.head.startswith(VARIANT):\n        tasks = [t for t", "    if False:\n        tasks = [t for t", "07"),
    (A, "env=publish.here(environ)", "env=environ", "07"),
    (A, "*record.MEASURES, *record.ERRORS, WORDS", "*record.MEASURES, WORDS", "07"),
    (P, '"GIT_NO_REPLACE_OBJECTS": "1", ', '', "01"),
    (P, '"GH_REPO", "GH_HOST"', '"GH_HOST"', "01"),
    (P, '"GH_REPO", "GH_HOST"', '"GH_REPO"', "01"),
    (P, '"GIT_AUTHOR_DATE",\n    "GIT_COMMITTER_DATE",', '', "01"),
    (P, "except BaseException as e:", "except subprocess.TimeoutExpired as e:", "08"),
    (P, 'print(f"publish: the report was not posted: {e}", file=sys.stderr)', 'raise', "08"),
    (A, 'if args.local or args.level == "smoke":', 'if args.local:', "07"),
    (A, 'if args.local or args.level == "smoke":', 'if args.level == "smoke":', "03 07"),
    (A, "commit=not args.local)", "commit=True)", "03 09"),
    (A, "ended = now()\n", "ended = started\n", "06"),
    (A, 'json.dumps(entry), *record.MEASURES', '*record.MEASURES', "07"),
    (A, WRITE + SCRUB, SCRUB + "    if not code:\n        _write_data(args, ready, run_dir, noise, validation, started, ended)\n", "01 03 05"),
]
for n in range(int(sys.argv[2]), min(int(sys.argv[3]), len(M))):
    path, old, new, acs = M[n]
    file = C / path
    text = file.read_text()
    if text.count(old) != 1:
        print(n, "SKIPPED", text.count(old), old[:60], flush=True)
        continue
    file.write_text(text.replace(old, new))
    try:
        red = None
        for ac in acs.split():
            p = subprocess.run([sys.executable, "-m", "unittest", "-q", f"test_bench_commit_ac{ac}"], cwd=C / "tests",
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
            if p.returncode:
                red = ac
                break
        print(n, f"caught by AC-{red}" if red else "SURVIVED", path, repr(old[:70]), flush=True)
    finally:
        file.write_text(text)
