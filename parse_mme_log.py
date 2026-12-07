#!/usr/bin/env python3
"""Parse an Open5GS MME log into attach events and attach KPIs."""
import argparse, csv, re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

TS = r'^(\d\d)/(\d\d) (\d\d:\d\d:\d\d)\.\d+: '
PATTERNS = [
    ("attach_request",   re.compile(TS + r'\[emm\] INFO: \[(\d*)\] Attach request')),
    ("attach_complete",  re.compile(TS + r'\[emm\] INFO: \[(\d+)\] Attach complete')),
    ("attach_reject",    re.compile(TS + r'\[mme\] INFO: \[(\d+)\] Attach reject \[OGS_NAS_EMM_CAUSE:(\d+)\]')),
    ("s1_setup_failure", re.compile(TS + r'\[mme\] WARNING: S1-Setup failure')),
]
CAUSES = {"3": "Illegal UE", "7": "EPS services not allowed",
          "8": "EPS services and non-EPS services not allowed", "11": "PLMN not allowed",
          "12": "Tracking area not allowed", "15": "No suitable cells in tracking area",
          "20": "MAC failure", "21": "Synch failure"}

def parse(path, year):
    events = []
    with open(path, errors="replace") as f:
        for line in f:
            for name, rx in PATTERNS:
                m = rx.match(line)
                if m:
                    g = m.groups()
                    ts = datetime.strptime(f"{year}-{g[0]}-{g[1]} {g[2]}", "%Y-%m-%d %H:%M:%S")
                    events.append((ts, name, g[3] if len(g) > 3 else "", g[4] if len(g) > 4 else ""))
                    break
    return events

def summarize(events):
    c = Counter(e[1] for e in events)
    att, ok, rej = c["attach_request"], c["attach_complete"], c["attach_reject"]
    rate = round(100.0 * ok / att, 1) if att else ""
    return att, ok, rej, rate

def windows(events, minutes):
    secs = minutes * 60
    buckets = defaultdict(list)
    for e in events:
        t = e[0]
        midnight = t.replace(hour=0, minute=0, second=0)
        since = t.hour * 3600 + t.minute * 60 + t.second
        buckets[midnight + timedelta(seconds=since // secs * secs)].append(e)
    return sorted(buckets.items())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--year", type=int, default=datetime.now().year)
    ap.add_argument("--window", type=int, default=10, help="window length in minutes")
    ap.add_argument("--outdir", default="data")
    a = ap.parse_args()
    events = parse(a.log, a.year)
    att, ok, rej, rate = summarize(events)
    causes = Counter(e[3] for e in events if e[1] == "attach_reject")
    s1 = sum(1 for e in events if e[1] == "s1_setup_failure")
    print(f"Events parsed: {len(events)}")
    print(f"Attach attempts: {att}  complete: {ok}  rejected: {rej}  unresolved: {att - ok - rej}")
    print(f"Attach success rate: {rate}%")
    for cause, n in sorted(causes.items()):
        print(f"  reject cause {cause} ({CAUSES.get(cause, 'see 3GPP TS 24.301')}): {n}")
    print(f"S1 setup failures: {s1}")
    with open(f"{a.outdir}/attach_events.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "event", "imsi", "emm_cause"])
        for t, name, imsi, cause in events:
            w.writerow([t.isoformat(sep=" "), name, imsi, cause])
    with open(f"{a.outdir}/attach_kpi_windows.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["window_start", "attempts", "completes", "rejects", "success_rate_pct"])
        print(f"\nPer {a.window}-minute window:")
        for start, evs in windows(events, a.window):
            att, ok, rej, rate = summarize(evs)
            if att:
                w.writerow([start.isoformat(sep=" "), att, ok, rej, rate])
                print(f"  {start:%m-%d %H:%M}  attempts={att} complete={ok} rejected={rej} success={rate}%")

if __name__ == "__main__":
    main()
