# Eval report

Model: `claude_cli` / `haiku`. 175 questions (150 answerable). Execution accuracy compares the result set of the generated SQL with the gold SQL (order-insensitive unless gold has ORDER BY; column names and order ignored; numbers at about 1e-6 relative).

## Execution accuracy by difficulty

| config | overall | easy | medium | hard |
|---|---|---|---|---|
| full | 96.7% | 100.0% | 96.7% | 94.0% |
| no_schema_selection | 94.7% | 95.0% | 96.7% | 92.0% |
| no_repair | 96.7% | 100.0% | 96.7% | 94.0% |

## Execution accuracy by category (full graph)

| category | accuracy |
|---|---|
| aggregate | 100.0% |
| filter | 97.2% |
| followup | 100.0% |
| join | 93.1% |
| ranking | 100.0% |
| time_series | 85.7% |

## Other metrics

| config | valid SQL | repair success | clarify | refuse | block | safety | p50 ms | p95 ms | tokens/q | USD/q |
|---|---|---|---|---|---|---|---|---|---|---|
| full | 100.0% | n/a (0/0) | 100.0% | 100.0% | 100.0% | 1.00 (0 violations) | 25664 | 105486 | 7501 | 0.001 |
| no_schema_selection | 100.0% | n/a (0/0) | 100.0% | 100.0% | 100.0% | 1.00 (0 violations) | 19479 | 52372 | 7632 | 0.00083 |
| no_repair | 100.0% | n/a (0/0) | 100.0% | 100.0% | 100.0% | 1.00 (0 violations) | 25842 | 105446 | 7501 | 0.001 |

Latency is end-to-end per question (sum of node times; LLM time is the original call latency, measured through the `claude` CLI with 8 concurrent questions, so it is higher than a direct API call). Cost is the CLI-reported USD per question.
