#!/usr/bin/env python3
"""Scrape Open5GS Prometheus endpoints and systemd service state into a CSV time series."""
import argparse, csv, os, re, subprocess, time, urllib.request

NODES = {  # name: (metrics address or None, systemd unit)
    "mme":  ("127.0.0.2", "open5gs-mmed"),
    "sgwc": (None,        "open5gs-sgwcd"),
    "sgwu": (None,        "open5gs-sgwud"),
    "smf":  ("127.0.0.4", "open5gs-smfd"),
    "upf":  ("127.0.0.7", "open5gs-upfd"),
    "hss":  ("127.0.0.8", "open5gs-hssd"),
    "pcrf": ("127.0.0.9", "open5gs-pcrfd"),
}
LINE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+(-?[0-9.eE+-]+)$')

def scrape(addr):
    """Return {metric: value} or None if the endpoint is unreachable."""
    try:
        text = urllib.request.urlopen(f"http://{addr}:9090/metrics", timeout=2).read().decode()
    except Exception:
        return None
    out = {}
    for line in text.splitlines():
        m = LINE.match(line.strip())
        if m and not m.group(1).startswith("process_"):
            out[m.group(1) + (m.group(2) or "")] = float(m.group(3))
    return out

def service_active(unit):
    r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
    return 1 if r.stdout.strip() == "active" else 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=5)
    ap.add_argument("--out", default="data/metrics.csv")
    args = ap.parse_args()
    new = not os.path.exists(args.out) or os.path.getsize(args.out) == 0
    with open(args.out, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts_epoch", "ts_iso", "node", "metric", "value"])
        print(f"Collecting every {args.interval}s into {args.out} (Ctrl+C to stop)")
        try:
            while True:
                now = time.time()
                iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
                for node, (addr, unit) in NODES.items():
                    w.writerow([f"{now:.0f}", iso, node, "service_active", service_active(unit)])
                    if addr:
                        data = scrape(addr)
                        w.writerow([f"{now:.0f}", iso, node, "scrape_up", 0 if data is None else 1])
                        for k, v in (data or {}).items():
                            w.writerow([f"{now:.0f}", iso, node, k, v])
                f.flush()
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("Stopped.")

if __name__ == "__main__":
    main()
