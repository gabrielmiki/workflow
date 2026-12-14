# G2 at 5bb8e60, first run: red, and why

One failure of 543: tests/test_bench_floor_ac02.py::Reused::test_the_same_command (WF-103). G0b had run the same 543 tests green at the same head.
```
    self.assertEqual(floor_line(report), f"{name} ({rev(self.w.repo, 'base')[:7]}) against itself: 2 pairs, cached, "
AssertionError: 'base (b44bf6c) against itself: 2 pairs, computed in this run.' != 'base (b44bf6c) against itself: 2 pairs, cached, computed 2026-12-14T12:56:35Z.'
- base (b44bf6c) against itself: 2 pairs, computed in this run.
+ base (b44bf6c) against itself: 2 pairs, cached, computed 2026-12-14T12:56:35Z.


```
The same test had already checked that the second run started no floor trial, so the floor was reused; the report it then read is the first run's.
tests/bench_floor_support.py last_report() takes the run folder with the newest ctime. The wall clock of this machine (WSL2) was jumping:
```
wall clock steps in 60 s: [-22.5665, 23.2226, -22.7485, 23.2235]
Dec 14 13:55:12 host systemd-journald[55]: Time jumped backwards, rotating.
Dec 14 13:55:43 host systemd-journald[55]: Time jumped backwards, rotating.
Dec 14 13:56:45 host systemd-journald[55]: Time jumped backwards, rotating.
Dec 14 13:57:46 host systemd-journald[55]: Time jumped backwards, rotating.
```
Repeated alone: 0 failures in 25 runs.
