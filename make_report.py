#!/usr/bin/env python3
"""Build KPI charts and a summary from the collected metrics and the parsed MME attach events."""
import argparse, csv, os
from collections import Counter, defaultdict
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

TS_METRICS = "%Y-%m-%dT%H:%M:%S"
TS_ARG = "%Y-%m-%d %H:%M:%S"
WANTED = {"service_active", "scrape_up", "enb", "enb_ue", "mme_session",
          "s6a_rx_air", "s6a_rx_air_error", "s6a_rx_ulr"}


def read_metrics(path):
    series = defaultdict(list)  # (node, metric) -> [(time, value)]
    with open(path) as f:
        for row in csv.DictReader(f):
            if row["metric"] not in WANTED:
                continue
            try:
                t = datetime.strptime(row["ts_iso"], TS_METRICS)
                v = float(row["value"])
            except (ValueError, KeyError, TypeError):
                continue
            series[(row["node"], row["metric"])].append((t, v))
    return series


def read_events(path):
    events = []
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                t = datetime.strptime(row["time"], TS_ARG)
            except (ValueError, KeyError, TypeError):
                continue
            events.append((t, row["event"], row["imsi"], row["emm_cause"]))
    return events


def counter_delta(points):
    """Increase of a cumulative counter over the window, tolerating a counter reset (node restart)."""
    total, prev = 0.0, None
    for _, v in points:
        if prev is not None:
            total += v - prev if v >= prev else v
        prev = v
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", default="data/metrics.csv")
    ap.add_argument("--events", default="data/attach_events.csv")
    ap.add_argument("--start", help='e.g. "2026-10-12 07:50:00"')
    ap.add_argument("--end")
    ap.add_argument("--outdir", default="report")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)

    series = read_metrics(a.metrics)
    times = [t for pts in series.values() for t, _ in pts]
    if not times:
        raise SystemExit("No metric samples found in " + a.metrics)
    lo = datetime.strptime(a.start, TS_ARG) if a.start else min(times)
    hi = datetime.strptime(a.end, TS_ARG) if a.end else max(times)
    series = {k: [(t, v) for t, v in pts if lo <= t <= hi] for k, pts in series.items()}
    events = [e for e in read_events(a.events) if lo <= e[0] <= hi]

    # ---- KPIs ----
    c = Counter(e[1] for e in events)
    attempts, ok, rej = c["attach_request"], c["attach_complete"], c["attach_reject"]
    rate = 100.0 * ok / attempts if attempts else float("nan")
    causes = ", ".join(f"cause {k}: {n}" for k, n in
                       sorted(Counter(e[3] for e in events if e[1] == "attach_reject").items())) or "none"
    air = counter_delta(series.get(("hss", "s6a_rx_air"), []))
    air_err = counter_delta(series.get(("hss", "s6a_rx_air_error"), []))
    ulr = counter_delta(series.get(("hss", "s6a_rx_ulr"), []))
    auth_fail = 100.0 * air_err / air if air else float("nan")

    def verdict(x, y):
        return "match" if round(x) == round(y) else "DIFFERENT"

    out = [
        f"Window: {lo} to {hi}", "",
        "| KPI | Value |", "|---|---|",
        f"| Attach attempts (MME log) | {attempts} |",
        f"| Attach complete | {ok} |",
        f"| Attach rejected | {rej} ({causes}) |",
        f"| Attach success rate | {rate:.1f}% |",
        f"| HSS authentication failure rate | {auth_fail:.1f}% |", "",
        "Cross-check between independent sources:", "",
        "| MME log | HSS counter | Result |", "|---|---|---|",
        f"| attach attempts {attempts} | S6a auth requests {air:.0f} | {verdict(attempts, air)} |",
        f"| attach rejects {rej} | S6a auth errors {air_err:.0f} | {verdict(rej, air_err)} |",
        f"| attach completes {ok} | S6a location updates {ulr:.0f} | {verdict(ok, ulr)} |", "",
        "Availability (share of samples):", "",
        "| Node | Service active | Metrics reachable |", "|---|---|---|",
    ]
    for node in ("mme", "sgwc", "sgwu", "smf", "upf", "hss", "pcrf"):
        sa = series.get((node, "service_active"), [])
        su = series.get((node, "scrape_up"), [])
        sa_s = f"{100.0 * sum(v for _, v in sa) / len(sa):.1f}%" if sa else "n/a"
        su_s = f"{100.0 * sum(v for _, v in su) / len(su):.1f}%" if su else "no endpoint"
        out.append(f"| {node} | {sa_s} | {su_s} |")
    text = "\n".join(out)
    with open(os.path.join(a.outdir, "kpi_summary.md"), "w") as f:
        f.write(text + "\n")
    print(text)

    # ---- Charts ----
    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    per_min = defaultdict(lambda: [0, 0])
    for t, name, _, _ in events:
        if name == "attach_complete":
            per_min[t.replace(second=0)][0] += 1
        elif name == "attach_reject":
            per_min[t.replace(second=0)][1] += 1
    mins = sorted(per_min)
    w = 1.0 / 1440
    good = [per_min[m][0] for m in mins]
    bad = [per_min[m][1] for m in mins]
    axes[0].bar(mins, good, width=w, align="edge", color="tab:green", label="attach complete")
    axes[0].bar(mins, bad, width=w, align="edge", bottom=good, color="tab:red", label="attach reject")
    axes[0].set_ylabel("attaches per minute")
    axes[0].set_title("Attach outcomes (from MME log)")
    axes[0].legend(loc="upper left")

    for metric, label, color in (("s6a_rx_air", "auth requests (AIR)", "tab:blue"),
                                 ("s6a_rx_air_error", "auth errors", "tab:red")):
        pts = series.get(("hss", metric), [])
        if pts:
            axes[1].step([t for t, _ in pts], [v for _, v in pts], where="post", label=label, color=color)
    axes[1].set_ylabel("cumulative count")
    axes[1].set_title("HSS S6a counters")
    axes[1].legend(loc="upper left")

    for metric, label in (("enb", "eNBs connected"), ("enb_ue", "UEs connected"), ("mme_session", "MME sessions")):
        pts = series.get(("mme", metric), [])
        if pts:
            axes[2].step([t for t, _ in pts], [v for _, v in pts], where="post", label=label)
    axes[2].set_ylabel("gauge value")
    axes[2].set_title("MME gauges (a drop to 0 means the MME restarted or the eNB stopped)")
    axes[2].legend(loc="upper left")
    axes[2].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    fig.autofmt_xdate()
    fig.tight_layout()
    png = os.path.join(a.outdir, "kpi_dashboard.png")
    fig.savefig(png, dpi=120)
    print("\nSaved", png)


if __name__ == "__main__":
    main()
