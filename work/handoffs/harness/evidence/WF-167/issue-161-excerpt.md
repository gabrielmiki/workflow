# Excerpt of GitHub issue gabrielmiki/workflow#161 (state OPEN on 2026-12-23), the lines WF-167 relies on

> - `work/tickets/WF-165.md` — feedback writer: reconcile its original command-location, environment-variable, and newest-run assumptions with the Home Repo contract. Avoid creating a second competing writer.
> - `work/tickets/WF-167.md` — legacy notes/backfill: also depends on the resulting storage/writer contract; retain its separately specified import behavior unless explicitly revised.
> - Support local, Git-ignored storage at `<home-repo>/private/runs/<repository-key>/<run-name>/`, through an explicit `--runs-dir` argument.
> - Never restamp historical runs with the current skill version. Any migration requires a separate explicit plan.
> - Use internal tag `note`; retain the existing tag vocabulary for other consumers. No automatic classification.
