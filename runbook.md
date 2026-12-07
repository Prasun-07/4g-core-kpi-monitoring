# Runbook: HSS outage

Observed on the lab on 2026-10-12. Evidence: `data/alarms_hss_outage_drill.csv`, `data/drill_runs.csv`,
`data/drill_mme_excerpt.log`.

## Symptom

- UE attach is rejected with EMM cause 15 (the UE console prints it as hex, `Cause= 0F`).
- MME log: `Result Code: 3002`, `Authentication Information failed [3002]`, `Attach reject [OGS_NAS_EMM_CAUSE:15]`.
- The HSS log shows nothing for the attempt, because the service is not running.

## Detection

The watcher raised `SERVICE_DOWN:hss` and `METRICS_DOWN:hss` at 09:29:52, about 10 seconds after the HSS was stopped
(two consecutive bad 5-second checks are required). `AUTH_FAILURE_SPIKE` does not fire during an outage,
because the HSS counters cannot be read while it is down. The node-down alarms are what detect it.

## Telling it apart from an unknown subscriber

| | Unknown subscriber | HSS outage |
|---|---|---|
| EMM cause | 8 | 15 |
| MME log | `Experimental Result Code: 5001` | `Result Code: 3002` |
| HSS log | `Cannot find IMSI in DB` | nothing, service stopped |
| HSS service and metrics | up | down, alarms raised |

Both fail at the S6a Authentication-Information step. The MME log result code is the fastest way to tell them apart.

## Diagnosis

1. Check the alarms, or `systemctl is-active open5gs-hssd`.
2. Confirm in the MME log: `sudo grep -E "Result Code|Authentication Information failed" /var/log/open5gs/mme.log | tail`.
3. If the HSS is down, find out why (not exercised in the drill): `sudo journalctl -u open5gs-hssd --no-pager | tail -30`
   and check that MongoDB is running, since the HSS reads subscribers from it.

## Fix

`sudo systemctl start open5gs-hssd`

## Verification

- The `SERVICE_DOWN:hss` and `METRICS_DOWN:hss` alarms cleared at 09:31:35.
- A fresh attach succeeded (`attach_ok`, IP 10.45.0.18).
- Not tested: the recovery cycle also restarted the MME, so whether the MME re-peers with a restarted HSS on its own
  was not verified.

## Not tested

- UEs the MME already knows can skip authentication and may still attach during an HSS outage (the same context reuse
  seen in the wrong-key observation). The drill used one UE after an MME restart.
- Expected KPI effect: the failed attempt counts as an attach reject (cause 15) in the MME log, but the HSS counters
  cannot account for it, so the log-versus-counter cross-check should show a mismatch for that window. Not yet run.
