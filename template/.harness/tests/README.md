# tests/ — the harness tests itself

Stdlib `unittest`, run by `h selftest`. G2 (`h gate full`) runs `h selftest` before `gates.full` (`[gates] selftest`, default on),
and `install.py` adds a CI workflow that runs it on every PR, so a broken guard can't pass unnoticed.

Rule: any hook or script change gets a test that **fails first**.
