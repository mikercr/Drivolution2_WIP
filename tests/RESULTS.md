# Execution integration checks

Local run on 16 December 2026. .NET SDK 8.0.428, PostgreSQL 19 on loopback, simulated notifications posted directly to the running ASP.NET Core API. The test isolates each mode in a new schema. Quality checks use the authenticated application endpoint.

| Configuration | Normal orders | Products | Routes | Normal visits | Callback HTTP requests including extra tests | Result |
|---|---:|---:|---:|---:|---:|---|
| RFID_ONLY | 6 | 6 | 2 | 18 | 18 | Pass |
| RFID_START | 6 | 6 | 2 | 18 | 72 | Pass |
| RFID_START_END | 6 | 6 | 2 | 18 | 138 | Pass |

Each manufacturing order has one product. Odd and even products follow 1–2–3 and 1–3–2 respectively. All six normal orders completed without sequence alerts. RFID_ONLY and RFID_START use explicit final closure. In full mode the test verifies that three orders close while three remain active and checks the corresponding dashboard counts. A second assignment to the same order fails at the database and returns HTTP 409 via the product API.

Orders 7 and 8 exercise exceptions in full mode. The test checks duplicate delivery, conflicting event IDs, missing arrivals and starts, wrong stations and operations, early timestamps and transfers, failed quality, recovery, a skipped phase and correction, a repeated visit, an invalid phase and a partially rejected batch. Filling the missing phase closes order 7 while order 8 is still pending. Order 8 remains unfinished after the invalid phase. Ten callback conflicts were expected, separate from the duplicate product request.

The API built with two nullable-reference warnings. The workstation agent contract test passed with mocked HTTP calls. These regression checks use direct API callbacks. See the [separate study records](../studies/README.md) for the FIWARE experiment and performance measurements.
