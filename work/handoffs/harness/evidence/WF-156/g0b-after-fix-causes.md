# WF-156 G0b after the fix (macOS, core.ignorecase=true)

Log: g0b-after-fix-area0.log (area[0]: 683 tests, failures=9, errors=0; area[1] h selftest: 471 OK).
Before the fix (WF-155 evidence): 344 errors + 3 failures. The 344 clash errors are gone.

The 9 failures, three causes, none of them the `head` branch:
1. test_module_view x3: `LICENSE is tracked but not in REPO_TREE` (WF-157).
2. test_bench_commit_ac01.ItsProcesses.test_no_credential_no_question_and_no_input: `'/proc/self/fd/0' != '/dev/null'`.
   tests/bench_commit_support.py:44 reads `os.path.realpath('/proc/self/fd/0')`; macOS has no /proc.
3. test_bench_commit_ac01.ThePr.test_what_gh_is_asked x5: `/private/var/folders/... != /var/folders/...`.
   macOS's temp folder is behind the /var -> /private/var symlink; the test compares an unresolved path.
   (Found after fixing the PR-body line `- Head: `{TIP}``, which was the only head-related part of this test.)
Linux CI is unaffected by 2 and 3. Both files are inside WF-156's allowed_paths, but no AC covers them.
