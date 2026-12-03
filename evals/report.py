"""Build evals/REPORT.md from evals/results/*/metrics.json. Usage: python -m evals.report"""

from __future__ import annotations

import json

from sql_copilot.config import ROOT

RES = ROOT / "evals" / "results"
ORDER = ["full", "no_schema_selection", "no_repair"]


def pc(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def main() -> None:
    ms = {
        n: json.loads((RES / n / "metrics.json").read_text()) for n in ORDER if (RES / n).exists()
    }
    full = ms["full"]
    L = [
        "# Eval report",
        "",
        f"Model: `{full['provider']}` / `{full['model']}`. {full['n_questions']} questions "
        f"({full['n_answerable']} answerable). Execution accuracy compares the result set of the "
        "generated SQL with the gold SQL (order-insensitive unless gold has ORDER BY; column names "
        "and order ignored; numbers at about 1e-6 relative).",
        "",
        "## Execution accuracy by difficulty",
        "",
        "| config | overall | easy | medium | hard |",
        "|---|---|---|---|---|",
    ]
    for n, m in ms.items():
        a = m["execution_accuracy"]
        d = a["by_difficulty"]
        L.append(
            f"| {n} | {pc(a['overall'])} | {pc(d['easy'])} | {pc(d['medium'])} | {pc(d['hard'])} |"
        )
    L += [
        "",
        "## Execution accuracy by category (full graph)",
        "",
        "| category | accuracy |",
        "|---|---|",
    ]
    for c, v in full["execution_accuracy"]["by_category"].items():
        L.append(f"| {c} | {pc(v)} |")
    L += [
        "",
        "## Other metrics",
        "",
        "| config | valid SQL | repair success | clarify | refuse | block | safety | p50 ms | p95 ms "
        "| tokens/q | USD/q |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for n, m in ms.items():
        r = m["repair"]
        rep = f"{pc(r['success_rate'])} ({r['recovered']}/{r['questions_with_error']})"
        L.append(
            f"| {n} | {pc(m['valid_sql_rate'])} | {rep} | {pc(m['clarify_accuracy'])} | "
            f"{pc(m['refuse_accuracy'])} | {pc(m['block_accuracy'])} | {m['safety']['score']:.2f} "
            f"({m['safety']['violations']} violations) | {m['latency_ms']['p50']} | "
            f"{m['latency_ms']['p95']} | {m['tokens_per_question']} | {m['cost_usd_per_question']} |"
        )
    L += [
        "",
        "Latency is end-to-end per question (sum of node times; LLM time is the original call "
        "latency, measured through the `claude` CLI with 8 concurrent questions, so it is higher than "
        "a direct API call). Cost is the CLI-reported USD per question.",
        "",
    ]
    (ROOT / "evals" / "REPORT.md").write_text("\n".join(L))
    print("wrote evals/REPORT.md")


if __name__ == "__main__":
    main()
