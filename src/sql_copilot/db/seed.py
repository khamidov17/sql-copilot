"""Deterministic seed for the synthetic Relay database. Run: python -m sql_copilot.db.seed"""

from __future__ import annotations

import math
import random
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from sql_copilot.config import get_settings

START = date(2025, 1, 1)
END = date(2026, 11, 30)
SCHEMA_SQL = Path(__file__).with_name("schema.sql")

PLANS = [  # id, name, tier, price per seat (cents), seat_limit
    (1, "Free", 1, 0, 5),
    (2, "Starter", 2, 1200, 25),
    (3, "Growth", 3, 2900, 100),
    (4, "Business", 4, 5900, 500),
    (5, "Enterprise", 5, 9900, None),
]
COUNTRIES = [
    ("United States", 35), ("United Kingdom", 10), ("Germany", 9), ("Canada", 7),
    ("France", 6), ("Australia", 5), ("Brazil", 5), ("India", 5), ("Netherlands", 4),
    ("Sweden", 3), ("Spain", 3), ("Japan", 3), ("Singapore", 2), ("Mexico", 3),
]  # fmt: skip
INDUSTRIES = [
    ("SaaS", 22), ("E-commerce", 18), ("Healthcare", 8), ("Finance", 10), ("Education", 8),
    ("Retail", 10), ("Logistics", 7), ("Media", 6), ("Manufacturing", 6), ("Travel", 5),
]  # fmt: skip
SIZES = ["1-10", "11-50", "51-200", "201-1000", "1000+"]
SIZE_W = [30, 35, 22, 10, 3]
PLAN_BY_SIZE = {
    "1-10": [(1, .35), (2, .5), (3, .15)],
    "11-50": [(2, .3), (3, .5), (4, .2)],
    "51-200": [(3, .3), (4, .5), (5, .2)],
    "201-1000": [(4, .5), (5, .5)],
    "1000+": [(5, 1.0)],
}  # fmt: skip
SEATS_BY_SIZE = {"1-10": (2, 5), "11-50": (6, 40), "51-200": (30, 150),
                 "201-1000": (100, 450), "1000+": (400, 1500)}  # fmt: skip
CHURN = {"1-10": 0.04, "11-50": 0.025, "51-200": 0.015, "201-1000": 0.008, "1000+": 0.004}
MONTH_MULT = {1: .9, 2: .95, 3: 1.2, 4: 1.0, 5: 1.0, 6: .95, 7: .9, 8: .85, 9: 1.05,
              10: 1.1, 11: 1.35, 12: .95}  # fmt: skip

FIRST = ["Ava","Liam","Noah","Emma","Olivia","Mia","Lucas","Sofia","Ethan","Zoe","Omar","Priya",
         "Chen","Yuki","Hana","Mateo","Isla","Arjun","Nora","Leo","Elif","Tariq","Sara","Ivan"]  # fmt: skip
LAST = ["Smith","Garcia","Kim","Patel","Muller","Rossi","Silva","Nguyen","Brown","Tanaka",
        "Ivanov","Khan","Dubois","Lopez","Berg","Cohen","Okafor","Sato","Costa","Weber"]  # fmt: skip
NAME_A = ["Blue","Nova","Apex","Summit","Orbit","Pine","Atlas","Lumen","Vertex","Harbor","Quartz",
          "Maple","Cobalt","Ember","Zenith","Delta","Aurora","Falcon","Granite","Willow"]  # fmt: skip
NAME_B = ["Labs","Systems","Group","Works","Logistics","Health","Media","Retail","Cloud","Foods",
          "Partners","Studio","Networks","Capital","Travel","Learning"]  # fmt: skip


def pick(rng: random.Random, pairs: list[tuple]) -> object:
    items = [p[0] for p in pairs]
    weights = [p[1] for p in pairs]
    return rng.choices(items, weights)[0]


def poisson(rng: random.Random, lam: float) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, 28))


def ts(d: date, rng: random.Random) -> datetime:
    """Random business-hours timestamp on day d (UTC)."""
    hour = int(min(23, max(0, rng.gauss(13, 3.5))))
    return datetime(d.year, d.month, d.day, hour, rng.randrange(60), rng.randrange(60), tzinfo=UTC)


def clamp(t: datetime) -> datetime:
    cap = datetime(END.year, END.month, END.day, 23, 59, 59, tzinfo=UTC)
    return min(t, cap)


def build(rng: random.Random) -> dict[str, list[tuple]]:
    t: dict[str, list[tuple]] = {k: [] for k in (
        "plans customers users subscriptions invoices payments refunds support_agents tickets "
        "ticket_messages product_events").split()}  # fmt: skip
    t["plans"] = [tuple(p) for p in PLANS]
    price = {p[0]: p[3] for p in PLANS}

    # agents
    for i in range(1, 25):
        team = "Tier1" if i <= 12 else "Tier2" if i <= 19 else "Billing"
        hired = date(2022, 1, 1) + timedelta(days=rng.randrange(0, 1300))
        t["support_agents"].append(
            (i, f"{rng.choice(FIRST)} {rng.choice(LAST)}", team, hired, i not in (11, 20))
        )
    agents_by_team = {
        tm: [a[0] for a in t["support_agents"] if a[2] == tm and a[4]]
        for tm in ("Tier1", "Tier2", "Billing")
    }

    n_cust = 600
    uid = sid = iid = pid = rid = tid = mid = eid = 0
    span = (END - date(2025, 1, 1)).days - 15
    for cid in range(1, n_cust + 1):
        size = rng.choices(SIZES, SIZE_W)[0]
        if cid == 1:
            size = "1000+"
        if rng.random() < 0.2:
            signup = date(2024, 7, 1) + timedelta(days=rng.randrange(0, 184))
        else:
            signup = date(2025, 1, 1) + timedelta(days=int(span * rng.random() ** 0.75))
        if cid == 1:
            signup = date(2024, 9, 3)
        name = f"{rng.choice(NAME_A)} {rng.choice(NAME_B)} {cid}"
        t["customers"].append(
            (cid, name, pick(rng, COUNTRIES), pick(rng, INDUSTRIES), size, signup)
        )

        # subscription lifecycle
        plans, w = zip(*PLAN_BY_SIZE[size], strict=True)
        plan = 5 if cid == 1 else rng.choices(plans, w)[0]
        lo, hi = SEATS_BY_SIZE[size]
        seats = 1500 if cid == 1 else rng.randint(lo, hi)
        seats = min(seats, PLANS[plan - 1][4] or seats)
        seg_start = signup
        segs: list[list[Any]] = []
        month = 0
        churn_p = CHURN[size] * (1.5 if plan == 1 else 1.0)
        if cid == 1:
            churn_p = 0
        while True:
            month += 1
            nxt = add_months(signup, month)
            if nxt > END:
                segs.append([plan, seats, seg_start, None, None])
                break
            r = rng.random()
            if r < churn_p:
                segs.append([plan, seats, seg_start, nxt, "churn"])
                break
            if r < churn_p + 0.022 and plan < 5:
                segs.append([plan, seats, seg_start, nxt, "upgrade"])
                plan += 1
                seats = min(int(seats * 1.3) + 1, PLANS[plan - 1][4] or 10**6)
                seg_start = nxt
            elif r < churn_p + 0.032 and plan > 1:
                segs.append([plan, seats, seg_start, nxt, "downgrade"])
                plan -= 1
                seats = max(1, min(int(seats * 0.8), PLANS[plan - 1][4] or 10**6))
                seg_start = nxt
        cust_end = segs[-1][3]
        seat_max = max(s[1] for s in segs)

        for si, (pl, st, a, b, reason) in enumerate(segs):
            sid += 1
            last = si == len(segs) - 1
            if b is None:
                status = (
                    "trialing"
                    if (END - a).days < 14
                    else ("past_due" if rng.random() < 0.03 else "active")
                )
            else:
                status = "canceled"
            mrr = st * price[pl]
            t["subscriptions"].append((sid, cid, pl, status, a, b, st, mrr, reason))
            if pl == 1:
                continue
            # monthly invoices
            k = 0
            while True:
                d = add_months(a, k)
                k += 1
                if d > END or (b is not None and d >= b):
                    break
                if d < START:
                    continue
                iid += 1
                near_end = (END - d).days < 20
                r = rng.random()
                if near_end and r < 0.45:
                    stt = "open"
                elif r < 0.02:
                    stt = "void"
                elif r < 0.06 and not near_end:
                    stt = "uncollectible"
                else:
                    stt = "paid"
                if status == "past_due" and last and k >= 1 and (END - d).days < 70:
                    stt = "open" if rng.random() < 0.6 else stt
                t["invoices"].append((iid, cid, sid, d, d + timedelta(days=14), mrr, stt))
                method = rng.choices(["card", "ach", "wire"], [7, 2, 1] if pl < 5 else [2, 3, 5])[0]
                if stt in ("paid", "uncollectible") and rng.random() < (
                    0.04 if stt == "paid" else 1
                ):
                    pid += 1
                    t["payments"].append((pid, iid, clamp(ts(d, rng)), mrr, method, "failed"))
                if stt == "paid":
                    pid += 1
                    paid_at = clamp(ts(d + timedelta(days=rng.randrange(0, 11)), rng))
                    t["payments"].append((pid, iid, paid_at, mrr, method, "succeeded"))
                    if rng.random() < 0.035:
                        rid += 1
                        reason_r = rng.choices(
                            [
                                "duplicate_charge",
                                "service_issue",
                                "customer_request",
                                "fraud",
                                "other",
                            ],
                            [20, 30, 35, 5, 10],
                        )[0]
                        amt = mrr if rng.random() < 0.6 else int(mrr * rng.choice([0.25, 0.5]))
                        t["refunds"].append(
                            (rid, pid, clamp(paid_at + timedelta(days=rng.randrange(1, 30))),
                             amt, reason_r)
                        )  # fmt: skip
        if cid == 1:  # outlier: one very large fraud refund
            big = [p for p in t["payments"] if p[5] == "succeeded"][-3]
            rid += 1
            t["refunds"].append((rid, big[0], clamp(big[2] + timedelta(days=3)), big[3], "fraud"))

        # users
        n_users = max(1, min(seat_max, rng.randint(2, 12)))
        if cid == 1:
            n_users = 40
        user_ids = []
        for _ in range(n_users):
            uid += 1
            c = signup + timedelta(days=rng.randrange(0, 60))
            if c > END:
                c = END
            fn, ln = rng.choice(FIRST), rng.choice(LAST)
            domain = name.lower().replace(" ", "") + ".com"
            role = rng.choices(["admin", "member", "viewer"], [1, 6, 3])[0]
            t["users"].append(
                (uid, cid, f"{fn}.{ln}{uid}@{domain}".lower(), f"{fn} {ln}", role, ts(c, rng),
                 rng.random() > 0.1)
            )  # fmt: skip
            user_ids.append(uid)

        # tickets: monthly Poisson, seasonality, outlier high-volume customers
        end_c = cust_end or END
        vol = 8.0 if cid in (1, 77) else 1.0
        d = date(max(signup.year, 2025), signup.month, 1) if signup >= START else START
        while d <= min(end_c, END):
            lam = (0.25 + 0.1 * math.sqrt(seat_max)) * MONTH_MULT[d.month] * vol
            for _ in range(poisson(rng, lam)):
                day = d + timedelta(days=rng.randrange(0, 28))
                if day < signup or day > min(end_c, END):
                    continue
                tid += 1
                cat = rng.choices(
                    ["billing", "bug", "how_to", "feature_request", "account"], [20, 30, 25, 10, 15]
                )[0]
                prio = rng.choices(
                    ["low", "normal", "high", "urgent"],
                    [20, 45, 20, 15] if cat == "bug" else [30, 50, 15, 5],
                )[0]
                chan = rng.choices(["email", "chat", "web", "phone"], [40, 30, 20, 10])[0]
                team = (
                    "Billing"
                    if cat == "billing"
                    else rng.choices(
                        ["Tier1", "Tier2"], [3, 1] if prio in ("low", "normal") else [1, 2]
                    )[0]
                )
                agent = rng.choice(agents_by_team[team])
                created = clamp(ts(day, rng))
                frt_min = rng.lognormvariate(
                    {"chat": 2.0, "phone": 1.5, "email": 4.2, "web": 4.0}[chan]
                    - (0.7 if prio == "urgent" else 0),
                    0.8,
                )
                first = created + timedelta(minutes=frt_min)
                recent = (END - created.date()).days < 7
                if recent and rng.random() < 0.8:
                    stt = rng.choice(["open", "pending"])
                else:
                    stt = rng.choices(["solved", "closed", "pending"], [60, 37, 3])[0]
                res = None
                csat = None
                if stt in ("solved", "closed"):
                    hrs = rng.lognormvariate(
                        2.2 + (0.8 if cat == "bug" else 0) - (0.5 if prio == "urgent" else 0), 0.9
                    )
                    res = first + timedelta(hours=hrs)
                    if res > clamp(res):
                        stt, res = "pending", None
                if res is not None and rng.random() < 0.55:
                    hrs_total = (res - created).total_seconds() / 3600
                    base = 4.6 - min(1.8, hrs_total / 60) - (0.3 if prio == "urgent" else 0)
                    csat = int(min(5, max(1, round(rng.gauss(base, 0.9)))))
                if stt in ("open",) and first > clamp(first):
                    first_v = None
                else:
                    first_v = clamp(first)
                if stt == "open" and rng.random() < 0.4:
                    first_v = None
                t["tickets"].append(
                    (tid, cid, agent, chan, cat, prio, stt, created, first_v, res, csat)
                )
                # messages
                mid += 1
                t["ticket_messages"].append((mid, tid, "customer", created, rng.randint(15, 160)))
                if first_v is not None:
                    mid += 1
                    t["ticket_messages"].append((mid, tid, "agent", first_v, rng.randint(20, 120)))
                    cur = first_v
                    for j in range(rng.choices([0, 1, 2, 3, 4], [30, 30, 20, 12, 8])[0]):
                        cur = cur + timedelta(hours=rng.uniform(0.2, 20))
                        if cur > (res or clamp(cur)):
                            break
                        mid += 1
                        t["ticket_messages"].append(
                            (
                                mid,
                                tid,
                                "customer" if j % 2 == 0 else "agent",
                                cur,
                                rng.randint(5, 100),
                            )
                        )
            d = add_months(d, 1).replace(day=1)

        # product events
        for u in user_ids:
            lo_d = max(START, signup)
            hi_d = min(end_c, END)
            if hi_d <= lo_d:
                continue
            for _ in range(rng.randint(1, 6) if cid != 1 else rng.randint(20, 40)):
                eid += 1
                day = lo_d + timedelta(days=rng.randrange((hi_d - lo_d).days + 1))
                t["product_events"].append(
                    (eid, cid, u,
                     rng.choices(["dashboard","reports","automations","integrations","api",
                                  "mobile_app","knowledge_base"], [30,20,15,10,10,10,5])[0],
                     rng.choices(["view","create","export","share"], [60,20,10,10])[0],
                     ts(day, rng))
                )  # fmt: skip
    return t


COLUMNS = {
    "plans": "plan_id,name,tier,price_per_seat_cents,seat_limit",
    "customers": "customer_id,name,country,industry,company_size,signup_date",
    "users": "user_id,customer_id,email,full_name,role,created_at,is_active",
    "subscriptions": "subscription_id,customer_id,plan_id,status,start_date,end_date,seats,"
    "mrr_cents,cancel_reason",
    "invoices": "invoice_id,customer_id,subscription_id,issued_date,due_date,amount_cents,status",
    "payments": "payment_id,invoice_id,paid_at,amount_cents,method,status",
    "refunds": "refund_id,payment_id,refunded_at,amount_cents,reason",
    "support_agents": "agent_id,full_name,team,hired_date,is_active",
    "tickets": "ticket_id,customer_id,agent_id,channel,category,priority,status,created_at,"
    "first_response_at,resolved_at,csat",
    "ticket_messages": "message_id,ticket_id,sender_type,sent_at,word_count",
    "product_events": "event_id,customer_id,user_id,feature,event_type,occurred_at",
}


def seed(url: str | None = None) -> dict[str, int]:
    url = url or get_settings().database_url
    data = build(random.Random(42))
    with psycopg.connect(url, autocommit=False) as conn:
        conn.execute(SCHEMA_SQL.read_text())
        for table, cols in COLUMNS.items():
            with conn.cursor().copy(f"COPY app.{table} ({cols}) FROM STDIN") as cp:
                for row in data[table]:
                    cp.write_row(row)
        conn.execute("ANALYZE")
        conn.commit()
    return {k: len(v) for k, v in data.items()}


if __name__ == "__main__":
    counts = seed(sys.argv[1] if len(sys.argv) > 1 else None)
    print(counts, "total", sum(counts.values()))
