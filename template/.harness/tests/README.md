# tests/ — the harness tests itself

Stdlib `unittest`, run by `h selftest`. G2 always runs `h selftest` before `gates.full`, and the installer
offers a CI snippet, so a broken guard can't pass CI unnoticed.

Rule: any hook or script change gets a test that **fails first**.
