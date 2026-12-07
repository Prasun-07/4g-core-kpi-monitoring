Window: 2026-10-12 07:50:11 to 2026-10-12 08:16:33

| KPI | Value |
|---|---|
| Attach attempts (MME log) | 20 |
| Attach complete | 9 |
| Attach rejected | 11 (cause 8: 11) |
| Attach success rate | 45.0% |
| HSS authentication failure rate | 55.0% |

Cross-check between independent sources:

| MME log | HSS counter | Result |
|---|---|---|
| attach attempts 20 | S6a auth requests 20 | match |
| attach rejects 11 | S6a auth errors 11 | match |
| attach completes 9 | S6a location updates 9 | match |

Availability (share of samples):

| Node | Service active | Metrics reachable |
|---|---|---|
| mme | 100.0% | 99.4% |
| sgwc | 100.0% | no endpoint |
| sgwu | 100.0% | no endpoint |
| smf | 100.0% | 100.0% |
| upf | 100.0% | 100.0% |
| hss | 100.0% | 100.0% |
| pcrf | 100.0% | 100.0% |
