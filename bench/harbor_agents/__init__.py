"""Agents Harbor loads with `-a bench.harbor_agents.<module>:<Class>` (WF-97, ADR-0007).

The only code in this repository that imports `harbor`. It runs inside Harbor's own process
(`uvx`, with the repository root on PYTHONPATH); nothing else imports it.
"""
