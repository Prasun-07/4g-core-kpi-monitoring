#!/usr/bin/env python3
"""Watch the Open5GS core and raise/clear alarms, with debouncing.

Alarms:
  SERVICE_DOWN:<node>   the node's systemd service is not active
  METRICS_DOWN:<node>   the node's metrics endpoint is unreachable
  ENB_LOST              (only with --expect-enb) the MME reports no connected eNB
  AUTH_FAILURE_SPIKE    many HSS authentication errors within the recent window

An alarm is raised only after --confirm consecutive bad checks, so a brief blip such as an
MME restart does not raise a false alarm. It is cleared on the first good check.
"""
import argparse, csv, os, time
from collections import deque

from collector import NODES, scrape, service_active


def delta(samples, idx):
    """Increase of a cumulative counter across (time, air, err) samples, tolerating counter resets."""
    total, prev = 0.0, None
    for s in samples:
        v = s[idx]
        if prev is not None:
            total += v - prev if v >= prev else v
        prev = v
    return total


def evaluate(args, hss_hist):
    """Return {alarm_key: message} for every condition that is bad right now."""
    bad = {}
    for node, (addr, unit) in NODES.items():
        if not service_active(unit):
            bad[f"SERVICE_DOWN:{node}"] = f"{unit} is not active"
        if not addr:
            continue
        data = scrape(addr)
        if data is None:
            bad[f"METRICS_DOWN:{node}"] = f"metrics endpoint {addr}:9090 unreachable"
            continue
        if node == "mme" and args.expect_enb and data.get("enb", 0) < 1:
            bad["ENB_LOST"] = "MME reports no connected eNB"
        if node == "hss":
            now = time.time()
            hss_hist.append((now, data.get("s6a_rx_air", 0.0), data.get("s6a_rx_air_error", 0.0)))
            while hss_hist and now - hss_hist[0][0] > args.window:
                hss_hist.popleft()
    reqs, errs = delta(hss_hist, 1), delta(hss_hist, 2)
    if reqs >= args.min_requests and errs / reqs >= args.fail_ratio:
        bad["AUTH_FAILURE_SPIKE"] = f"{errs:.0f} of {reqs:.0f} authentications failed in the last {args.window}s"
    return bad


def emit(writer, fh, when, event, alarm, detail):
    print(f"{when}  {event:<7} {alarm}  {detail}".rstrip())
    writer.writerow([when, event, alarm, detail])
    fh.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=5)
    ap.add_argument("--confirm", type=int, default=2, help="consecutive bad checks before an alarm is raised")
    ap.add_argument("--window", type=int, default=120, help="seconds of HSS history for the failure-rate alarm")
    ap.add_argument("--min-requests", type=int, default=3)
    ap.add_argument("--fail-ratio", type=float, default=0.5)
    ap.add_argument("--expect-enb", action="store_true")
    ap.add_argument("--out", default="data/alarms.csv")
    args = ap.parse_args()
    new = not os.path.exists(args.out) or os.path.getsize(args.out) == 0
    state = {}  # alarm key -> [consecutive bad checks, active]
    hss_hist = deque()
    with open(args.out, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "event", "alarm", "detail"])
        print(f"Watching every {args.interval}s, confirm={args.confirm}, expect_enb={args.expect_enb} (Ctrl+C to stop)")
        try:
            while True:
                bad = evaluate(args, hss_hist)
                now = time.strftime("%Y-%m-%d %H:%M:%S")
                for key in sorted(set(state) | set(bad)):
                    st = state.setdefault(key, [0, False])
                    if key in bad:
                        st[0] += 1
                        if st[0] >= args.confirm and not st[1]:
                            st[1] = True
                            emit(w, f, now, "RAISED", key, bad[key])
                    else:
                        if st[1]:
                            emit(w, f, now, "CLEARED", key, "")
                        st[0], st[1] = 0, False
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("Stopped.")


if __name__ == "__main__":
    main()
