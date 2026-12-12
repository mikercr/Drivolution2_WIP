# Execution integration checks

Local run on 12 December 2026. .NET SDK 8.0.428, PostgreSQL 19 on loopback, simulated notifications posted directly to the running ASP.NET Core API. The test isolates each mode in a new schema. Quality checks use the authenticated application endpoint.

| Configuration | Normal orders | Products | Routes | Normal visits | Callback HTTP requests including extra tests | Result |
|---|---:|---:|---:|---:|---:|---|
| RFID_ONLY | 3 | 6 | 2 | 18 | 18 | Pass |
| RFID_START | 3 | 6 | 2 | 18 | 72 | Pass |
| RFID_START_END | 3 | 6 | 2 | 18 | 138 | Pass |

Each order contains two products. Odd and even products follow 1–2–3 and 1–3–2 respectively. The test dispatches concurrent HTTP requests at each route position. No normal route produced a sequence alert. All three orders reached completion in each mode. The comparison modes use an explicit manual final close. In full mode the test checks that finishing one sibling leaves the order active, and that the WIP dashboard reports three finished and three active products before the remaining siblings finish.

A fourth order with two additional products exercises exceptions in full mode. The test checks duplicate delivery, conflicting event IDs, missing arrival, missing start, wrong station, wrong operation, early timestamp, early movement, failed quality, recovery, a skipped phase and correction, a repeated visit, an invalid phase and a partially rejected batch. Ten 409 responses were expected and asserted. The exception order is deliberately left unfinished.

The tests request the timeline, production-line status and WIP endpoints. Both the API and Vue production builds succeeded. The .NET build emitted warnings. The Python agent contract test checked provisioning and JSON payloads with mocked HTTP calls.

These results apply to the software path exercised here. No live broker, physical reader, industrial controller, ML retraining, browser interaction or sustained-load test was included. This run does not establish real-time performance, RFID accuracy or industrial readiness.
