#!/usr/bin/env python3
"""Run repeated srsRAN attach cycles (valid and unknown-IMSI) and record what each cycle did.

Usage: sudo python3 traffic_gen.py --cycles 12 --fail-every 4

Every cycle restarts the MME (so the UE must authenticate from scratch) and starts a fresh eNB
(the eNB's ZMQ radio uses fail_on_disconnect=true, so it exits when the UE stops).
"""
import argparse, csv, os, re, signal, subprocess, sys, time

ENB_LOG, UE_LOG, TMP_UE_CONF = "/tmp/cycle_enb.log", "/tmp/cycle_ue.log", "/tmp/ue_cycle.conf"


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def wait_for(path, needles, timeout):
    """Poll a log file until one of the needles appears; return (needle or None, file text)."""
    text = ""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with open(path, errors="replace") as f:
                text = f.read()
        except FileNotFoundError:
            text = ""
        for n in needles:
            if n in text:
                return n, text
        time.sleep(0.5)
    return None, text


def stop(proc, grace):
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def restart_mme():
    run(["systemctl", "restart", "open5gs-mmed"])
    end = time.time() + 20
    while time.time() < end:
        if "36412" in run(["ss", "-lnp"]).stdout:
            break
        time.sleep(0.5)
    time.sleep(5)  # let the MME reconnect to the HSS over Diameter


def preflight(conf_dir):
    if os.geteuid() != 0:
        sys.exit("Run with sudo:  sudo python3 traffic_gen.py")
    for prog in ("srsenb", "srsue"):
        if run(["pgrep", "-x", prog]).returncode == 0:
            sys.exit(f"{prog} is already running - stop it first")
    if "ue1" not in run(["ip", "netns", "list"]).stdout:
        sys.exit("Network namespace ue1 is missing - run: sudo ~/lab-up.sh")
    for name in ("enb.conf", "ue.conf"):
        if not os.path.exists(os.path.join(conf_dir, name)):
            sys.exit(f"Missing {os.path.join(conf_dir, name)}")


def one_cycle(n, mode, conf_dir, base_imsi, args):
    t0 = time.time()
    imsi = base_imsi if mode == "valid" else str(int(base_imsi) + n).zfill(len(base_imsi))
    with open(os.path.join(conf_dir, "ue.conf")) as f:
        ue_text = f.read()
    with open(TMP_UE_CONF, "w") as f:
        f.write(re.sub(r"(?m)^imsi\s*=.*$", f"imsi = {imsi}", ue_text))
    if not args.keep_mme:
        restart_mme()
    enb = ue = None
    outcome, detail = "", ""
    try:
        enb = subprocess.Popen(["stdbuf", "-oL", "-eL", "srsenb", os.path.join(conf_dir, "enb.conf")],
                               stdout=open(ENB_LOG, "w"), stderr=subprocess.STDOUT)
        hit, etext = wait_for(ENB_LOG, ["==== eNodeB started ==="], 30)
        if not hit:
            return "enb_start_failed", "", time.time() - t0
        if "S1 Setup Failure" in etext:
            return "s1_setup_failed", "", time.time() - t0
        time.sleep(2)
        ue = subprocess.Popen(["stdbuf", "-oL", "-eL", "srsue", TMP_UE_CONF],
                              stdout=open(UE_LOG, "w"), stderr=subprocess.STDOUT)
        hit, text = wait_for(UE_LOG, ["Network attach successful", "Received Attach Reject"], args.attach_timeout)
        if hit == "Network attach successful":
            outcome = "attach_ok"
            m = re.search(r"IP:\s*([\d.]+)", text)
            detail = m.group(1) if m else ""
            time.sleep(args.hold)
        elif hit:
            outcome = "attach_reject"
            m = re.search(r"Cause=\s*([0-9A-Fa-f]+)", text)
            detail = f"emm_cause {int(m.group(1), 16)}" if m else ""
        else:
            outcome = "timeout"
    finally:
        if ue:
            stop(ue, 8)
        if enb:
            try:
                enb.wait(timeout=12)
            except subprocess.TimeoutExpired:
                stop(enb, 8)
    return outcome, detail, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=8)
    ap.add_argument("--fail-every", type=int, default=4, help="every Nth cycle uses an unknown IMSI (0 = never)")
    ap.add_argument("--attach-timeout", type=int, default=40)
    ap.add_argument("--hold", type=float, default=4, help="seconds to keep a successful attach up")
    ap.add_argument("--gap", type=float, default=3)
    ap.add_argument("--keep-mme", action="store_true", help="do not restart the MME between cycles")
    ap.add_argument("--out", default="data/traffic_runs.csv")
    ap.add_argument("--conf-dir")
    args = ap.parse_args()
    user = os.environ.get("SUDO_USER")
    home = os.path.expanduser("~" + user) if user else os.path.expanduser("~")
    conf_dir = args.conf_dir or os.path.join(home, ".config", "srsran")
    preflight(conf_dir)
    with open(os.path.join(conf_dir, "ue.conf")) as f:
        base_imsi = re.search(r"(?m)^imsi\s*=\s*(\d+)", f.read()).group(1)
    new = not os.path.exists(args.out) or os.path.getsize(args.out) == 0
    counts = {}
    with open(args.out, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["cycle", "mode", "start_time", "outcome", "detail", "seconds"])
        try:
            for n in range(1, args.cycles + 1):
                mode = "unknown_imsi" if args.fail_every and n % args.fail_every == 0 else "valid"
                start = time.strftime("%Y-%m-%d %H:%M:%S")
                outcome, detail, secs = one_cycle(n, mode, conf_dir, base_imsi, args)
                w.writerow([n, mode, start, outcome, detail, f"{secs:.0f}"])
                if outcome != "attach_ok" or mode == "unknown_imsi":
                    os.makedirs("data/cycle_logs", exist_ok=True)
                    if os.environ.get("SUDO_UID"):
                        os.chown("data/cycle_logs", int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
                    for src, tag in ((ENB_LOG, "enb"), (UE_LOG, "ue")):
                        dst = f"data/cycle_logs/cycle{n}_{mode}_{tag}.log"
                        try:
                            with open(src, errors="replace") as a, open(dst, "w") as b:
                                b.write(a.read())
                            if os.environ.get("SUDO_UID"):
                                os.chown(dst, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
                        except OSError:
                            pass
                f.flush()
                counts[outcome] = counts.get(outcome, 0) + 1
                print(f"cycle {n}/{args.cycles} [{mode}] -> {outcome} {detail} ({secs:.0f}s)")
                time.sleep(args.gap)
        except KeyboardInterrupt:
            print("Interrupted.")
    if os.environ.get("SUDO_UID"):
        try:
            os.chown(args.out, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
        except OSError:
            pass
    total = sum(counts.values())
    print("Outcomes:", counts)
    if total:
        print(f"Attach success rate over {total} cycles: {100.0 * counts.get('attach_ok', 0) / total:.1f}%")


if __name__ == "__main__":
    main()
