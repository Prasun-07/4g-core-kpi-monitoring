Window: 2026-10-12 07:50:00 to 2026-10-12 08:00:00

| KPI | Value |
|---|---|
| Attach attempts (MME log) | 13 |
| Attach complete | 9 |
| Attach rejected | 4 (cause 8: 4) |
| Attach success rate | 69.2% |
| HSS authentication failure rate | 30.8% |

Cross-check between independent sources:

| MME log | HSS counter | Result |
|---|---|---|
| attach attempts 13 | S6a auth requests 13 | match |
| attach rejects 4 | S6a auth errors 4 | match |
| attach completes 9 | S6a location updates 9 | match |

Availability (share of samples):

| Node | Service active | Metrics reachable |
|---|---|---|
| mme | 100.0% | 100.0% |
| sgwc | 100.0% | no endpoint |
| sgwu | 100.0% | no endpoint |
| smf | 100.0% | 100.0% |
| upf | 100.0% | 100.0% |
| hss | 100.0% | 100.0% |
| pcrf | 100.0% | 100.0% |
