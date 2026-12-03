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

## Stress set (repair loop check)

25 hard answerable questions (`evals/questions_stress.jsonl`): window functions, month-over-month growth, cumulative sums, cohort retention, percentiles, gaps and islands, multi-CTE queries, NULL-sensitive aggregates and columns whose names are easy to confuse. One run per config.

| config | accuracy | valid SQL | first-try failures | fixed by repair | p50 ms | USD/q |
|---|---|---|---|---|---|---|
| full | 92.0% | 100.0% | 0 | 0 | 29964 | 0.00148 |
| no_repair | 92.0% | 100.0% | 0 | 0 | 29943 | 0.00148 |

Repair did not fire here either: Haiku produced executable SQL on the first try for all 25 questions, so the loop fixed 0 and the two configs match. The no_repair run reused the full run's cached first-try responses (identical prompts), so it is the same sample, not an independent one. The 2 wrong answers (s013 refund rate, s019 rolling average) executed fine and differ from the gold in interpretation (refund month attribution; months with zero new subscriptions), which a repair loop cannot catch because it only reacts to errors. The loop remains covered by unit tests with scripted failures.
