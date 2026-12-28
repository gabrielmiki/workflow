# Research: ledgerlint sketch

Findings behind the quality view's options. Each finding has an ID cited on the board and in `05-quality.md`.

## Q1 Largest extract and speed (feeds QS1, QS7; G18)

Answer: no primary source gives typical monthly journal-line counts by company size, so the size choice rests on the author's knowledge, not data.
Speed is not the limit up to 10M rows: every engine measured checks 10M rows well under a minute; memory and the spreadsheet row limit decide instead.

- R1 Excel sheets hold at most 1,048,576 rows. https://support.microsoft.com/en-us/office/excel-specifications-and-limits-1672b34d-7043-467e-8e27-269d656771c3 (checked 2026-12-15)
- R2 pandas needs 5-10x the dataset size in RAM (Wes McKinney). https://wesmckinney.com/blog/apache-arrow-pandas-internals/ (2017-09-21)
- R3 Polars PDS-H benchmark: streaming engines (Polars, DuckDB) handle data that makes pandas run out of memory. https://pola.rs/posts/benchmarks/ (2025-06-01; server hardware)
- R4 Local measurement (not a public benchmark; Apple M5 Max, 4 threads, warm cache; 9 columns, 8 rules): 10M rows took 9.1 s with the standard csv module (17 MB RAM), 1.5 s with pandas (2.3 GB), 0.26 s with Polars streaming (605 MB), 0.48 s with DuckDB (277 MB). A typical business laptop is guessed 2-4x slower (unverified).
- Unverified: monthly GL line counts by company size; cross-row rules (balancing per document) were not measured.

## Q2 Setup without admin rights (feeds QS6; G17)

Answer: Python's own installers cannot give a no-admin Python 3.11 on both platforms; a self-contained install (a signed executable, or uv bringing its own Python) is the realistic route.
No primary source measures setup time for non-developers; every time estimate is unverified.

- R5 Windows python.org "Install Now" installs per user, no admin. https://docs.python.org/3.11/using/windows.html (2026-10-26)
- R6 macOS python.org installer requires an Administrator account. https://docs.python.org/3/using/mac.html (2026-12-15)
- R7 Python 3.11.9 (2024-04-02) was the last 3.11 release with binary installers; end of life around October 2027. https://peps.python.org/pep-0664/
- R8 uv installs per user and downloads its own Python; `uv tool upgrade` updates tools; `--system-certs` uses the OS certificate store. https://docs.astral.sh/uv/ (undated)
- R9 PyInstaller builds per OS need no Python on the target; unsigned builds trigger SmartScreen and Gatekeeper, and managed Macs may block "Open Anyway". https://pyinstaller.org/en/stable/ ; https://learn.microsoft.com/en-us/windows/security/operating-system-security/virus-and-threat-protection/microsoft-defender-smartscreen/ (2026-11-17); https://support.apple.com/en-us/102445 (2026-05-27)
- R10 pipx and pip --user need an existing Python and PATH steps. https://packaging.python.org/en/latest/guides/installing-stand-alone-command-line-tools/ (undated)
- Unverified: setup times; whether corporate policy blocks uv's install script; antivirus false positives on PyInstaller builds.
