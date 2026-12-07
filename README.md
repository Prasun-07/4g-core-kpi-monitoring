# 4G Core KPI Monitoring and Alarming (Open5GS)

Python tooling that turns the logs and metrics of a lab 4G core into KPIs, cross-checks them against independent
counters, raises alarms, and documents a fault drill. The core is the one from
[4g-core-lab-open5gs](https://github.com/ankita13406/4g-core-lab-open5gs).

## Pipeline

    MME log ------------------> parse_mme_log.py --> attach_events.csv, attach_kpi_windows.csv --+
    Node /metrics + systemd ---> collector.py -----> metrics.csv ---------------------------------+--> make_report.py --> report/
    srsRAN eNB and UE --------> traffic_gen.py ----> traffic_runs.csv --------------------------+
    Node /metrics + systemd ---> watcher.py -------> alarms.csv

Monitored nodes: MME, SGW-C, SGW-U, SMF, UPF, HSS, PCRF. In this Open5GS version, MME, SMF, UPF, HSS and PCRF expose
Prometheus-format metrics on port 9090. SGW-C and SGW-U expose none and are monitored through systemd only.

## KPI definitions

| KPI | Definition |
|---|---|
| Attach attempts, completes, rejects | Counted from the MME log, because the MME exposes no attach counters here |
| Attach success rate | completes / attempts. Attempts include UE retries, as the network sees them |
| Reject causes | EMM cause in the MME "Attach reject" line |
| HSS authentication failure rate | increase of `s6a_rx_air_error` / increase of `s6a_rx_air` |
| Availability | share of samples with the systemd service active and the metrics endpoint reachable |

Node counters are cumulative and reset when a node restarts, so the report uses increases and handles resets.

## Results

Collection window 2026-10-12 07:50:11 to 08:16:33. 16 generator cycles (9 valid, 7 with an unknown IMSI) produced
20 attach attempts at the MME, because the UE retries after some rejects.

| KPI | Value |
|---|---|
| Attach attempts / completes / rejects | 20 / 9 / 11 (all EMM cause 8) |
| Attach success rate | 45.0% |
| HSS authentication failure rate | 55.0% |

The success rate reflects the traffic mix chosen for the test, not the quality of the network.

Cross-check of independent sources:

| MME log | HSS counter | Result |
|---|---|---|
| attach attempts 20 | S6a authentication requests 20 | match |
| attach rejects 11 | S6a authentication errors 11 | match |
| attach completes 9 | S6a location updates 9 | match |

Charts and the full summary are in `report/`.

## Findings

1. **Independent sources agree.** The log-derived KPIs and the HSS counters match exactly, which validates the parser.
2. **Some gauges cannot be trusted.** The SMF showed `pfcp_sessions_active -2` and `fivegs_smffunction_sm_sessionnbr -2`
   while its create and delete session counters were balanced. A session count cannot be negative, so they were not used.
   The cause was not investigated.
3. **Client-side outcomes disagreed with the network.** The traffic generator recorded some unknown-IMSI cycles as
   timeouts because the UE console did not print the reject. The MME log and the HSS error counter show the network
   rejected every unknown IMSI, and the UE retried. Network-side data is used for all KPIs.
4. **A valid security context hides the HSS.** A UE the MME already knows can skip authentication, so the generator
   restarts the MME every cycle to force a fresh authentication. This causes brief MME restarts (MME metrics endpoint
   reachable 99.4% of samples).
5. **HSS outage drill.** The failure is distinguishable from an unknown subscriber by the MME log (result code 3002
   against 5001, EMM cause 15 against 8). See `runbook.md`.

## Alarms

| Alarm | Condition |
|---|---|
| SERVICE_DOWN:node | systemd service not active |
| METRICS_DOWN:node | metrics endpoint unreachable |
| ENB_LOST | MME reports no connected eNB (optional flag) |
| AUTH_FAILURE_SPIKE | at least 3 HSS authentications in 2 minutes with 50% or more failing |

An alarm is raised after 2 consecutive bad checks (5 s apart) and cleared on the first good check.

Drill result: stopping the HSS raised SERVICE_DOWN:hss and METRICS_DOWN:hss at 09:29:52 (about 10 s after the stop), and
both cleared at 09:31:35 after the restart. An MME restart in the recovery cycle did not raise an alarm.
ENB_LOST and AUTH_FAILURE_SPIKE are implemented but were not exercised.

## Limitations

- One UE, a simulated radio, and all nodes on loopback addresses.
- Synthetic traffic with a fixed mix of valid and unknown-IMSI attaches.
- The log parser matches the Open5GS v2.8.0 log format and assumes the current year, since log lines carry no year.
- The reject-cause names in the parser are a partial list.
- Single-run results, with no repeated measurements.

## Run it

Needs the core and srsRAN lab from the lab repository, Python 3 and `python3-matplotlib`.

    sudo ~/lab-up.sh                              # restore settings that reset when WSL restarts
    python3 collector.py                          # scrape metrics and service state every 5 s
    sudo python3 traffic_gen.py --cycles 12 --fail-every 4
    sudo cat /var/log/open5gs/mme.log > data/mme.log
    python3 parse_mme_log.py data/mme.log
    python3 make_report.py                        # writes report/
    python3 watcher.py                            # raises and clears alarms

## Files

| Path | Contents |
|---|---|
| `collector.py`, `parse_mme_log.py`, `traffic_gen.py`, `make_report.py`, `watcher.py` | The tools |
| `runbook.md` | HSS outage runbook from the drill |
| `report/` | KPI summary and dashboard chart |
| `data/` | Run results, parsed events, alarms, drill evidence, per-cycle logs, compressed raw metrics |
