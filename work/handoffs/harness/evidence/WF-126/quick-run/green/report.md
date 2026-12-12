# Benchmark v1.0 (81c0fc0) → HEAD (a03e60b): level quick, model claude-sonnet-5-5, auth subscription, machine unlabelled

# Benchmark comparison: B against A

A `3d2d88fddeba174e9f9a7527952bdaa57ef73d4e` · B `3d2d88fddeba174e9f9a7527952bdaa57ef73d4e` · model `claude-sonnet-5-5` · Harbor `0.28.0` · machine `unlabelled`

| measure | B − A | 95% CI | verdict | trials | missing |
|---|---|---|---|---|---|
| aborts | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| ac_iterations | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| compactions | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| completed | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| context_tokens_max | -13302.00 | [-13302.00, -13302.00] | better | 2 | none |
| cost_usd | 0.04 | [0.04, 0.04] | worse | 2 | none |
| expected_missed | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| gate_failures | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| guard_refusals | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| human_pauses | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| minutes | 0.72 | [0.72, 0.72] | worse | 2 | none |
| minutes_close | -0.12 | [-0.12, -0.12] | better | 2 | none |
| minutes_g1 | n/a | n/a | inconclusive | 0 | 2 missing |
| minutes_g2 | 0.48 | [0.48, 0.48] | worse | 2 | none |
| minutes_green | 0.65 | [0.65, 0.65] | worse | 2 | none |
| minutes_normalize | -0.33 | [-0.33, -0.33] | better | 2 | none |
| minutes_plan | -0.10 | [-0.10, -0.10] | better | 2 | none |
| minutes_pr-review | n/a | n/a | inconclusive | 0 | 2 missing |
| minutes_red | 0.25 | [0.25, 0.25] | worse | 2 | none |
| pass | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| pause_minutes | 0.00 | [0.00, 0.00] | worse | 2 | none |
| persona | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| review_findings | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| scope_blocks_amended | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| scope_blocks_drift | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| scripted | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| status_overrides | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| test_escapes | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| tests_passed | 0.00 | [0.00, 0.00] | no difference | 2 | none |
| tokens | -130587.00 | [-130587.00, -130587.00] | better | 2 | none |

| task | A pass@1 | A pass^3 | B pass@1 | B pass^3 |
|---|---|---|---|---|
| plain-feature | 1.00 | n/a | 1.00 | n/a |
