# Drivolution2_WIP

Work-in-progress monitoring with RFID arrivals and workstation-reported processing events. Derived from [Araujo2112/DRIVOLUTION at 599d5c6](https://github.com/Araujo2112/DRIVOLUTION/tree/599d5c614fc463a5f18cdce2b5ed7ce6fcb00408). The FIWARE parser and sequence handlers were recovered from upstream commit 83da5cf because the source snapshot contained placeholders.

## Manufacturing orders and study data

A customer order can request several units. The application creates one manufacturing order per physical product. Mixed models occur across orders. A manufacturing order closes when its unit satisfies the route and release rules, with no open visit. A customer order can still have other units in production.

The [E1–E4 research supplement](studies/README.md) includes scripts, anonymized synthetic test records and a reproducible summary. The archived measurements use revision 626225b with single-product fixtures. The regression results below cover the updated application.

### Upgrading an existing database

Before starting the updated API, back up the database and check for duplicated assignments.

```sql
SELECT manufacturing_order_id, count(*) AS products
FROM product
GROUP BY manufacturing_order_id
HAVING count(*) > 1;
```

If this returns rows, review the affected orders and their histories before migrating. The migration fails on duplicates and never reassigns or deletes production data. With writes stopped, run the migration from the project root using the connection string for the target database.

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 --single-transaction -f scripts/execution.sql
```

The unique index prevents two products sharing a manufacturing order. The existing required foreign key ties every product to an order. An order can temporarily have no product during creation. Duplicate assignments via the product creation endpoint return HTTP 409.

## Run the multi-order tests

Use a disposable local PostgreSQL database with permission to create schemas, .NET 8, Python 3 and Node.js. Start in the repository root in a clean shell without a production .env file. Each run creates a randomly named schema and drops that schema on exit. The test starts its own API on a loopback port, registers an isolated test user, signs in and posts simulated Orion callbacks and quality results. No Docker or external authentication is needed for this test path.

```bash
dotnet build api
python -m pip install psycopg2-binary requests bcrypt python-dotenv
python tests/workstation_agent.py
export WIP_TEST_DSN="host=127.0.0.1 port=5432 dbname=wip_test user=wip_test"
# Use local PostgreSQL authentication or a .pgpass file for this test account.
mkdir -p results
export WIP_METRICS="$PWD/results"
for mode in RFID_ONLY RFID_START RFID_START_END; do
  WIP_MODE="$mode" python tests/execution.py || exit 1
done
(cd dashboard && npm ci && npm run build)
```

[Recorded test scope and results](tests/RESULTS.md). The optional CSV files contain callback HTTP response times. Each mode exercises different event counts, including deliberate errors and retries. Do not compare these raw times as a controlled performance benchmark.

## Execution rules

Choose one WIP_MODE per clean run. Finish or archive existing open visits before changing modes. Historical rows retain null execution fields.

| Mode | Arrival | Start | End |
|---|---|---|---|
| RFID_ONLY | Opens the legacy phase | Inferred from detection | Next accepted arrival or manual close |
| RFID_START | Opens a waiting visit | Workstation event | Next accepted arrival or manual close with passing quality ID and result passed. EndInferred marks that boundary |
| RFID_START_END (default) | Opens a waiting visit | Workstation event | Matching workstation completion |

The legacy datetime_ini and datetime_end fields describe the phase record. Use arrivalTime, processingStartTime and processingEndTime for measured intervals. A completed operation can stay visible at its workstation until the next arrival. No departure time is inferred. The Vue timeline, production-line view and WIP dashboard display execution badges. Hover over the badge for timestamps.

In full mode each visit requires a passing quality check, which can arrive before or after processing completion. A failed or missing check blocks the next phase. An attempted early transfer records an execution_conflict alert and preserves the previous visit. Resend the arrival after resolving the cause. The last required operation and a passing check close the product route. The associated manufacturing order closes independently of other units in the customer order. Routes use distinct phase IDs. Rework visits require fresh checks. Flexible routes, automatic reconciliation of delayed observations and physical reader validation remain outside this implementation.

## Connect FIWARE

1. Copy .env.example to .env and supply local credentials. Export the needed values for scripts. Use a strong JWT secret. For the existing seed scripts the default database username is drivolution. Run the stack in an isolated development network. The existing FIWARE callback trusts its sender, so restrict access to the broker and never expose it publicly.
2. Use docker compose up --build for the service stack. For existing databases follow the upgrade procedure above. Fresh installs include these changes in init-drivolution-schema.sql. The bundled ML model is stored as base64 and decoded during its Docker build.
3. Set up the models, routes, workstations, products and skid assignments as in [the original setup notes](scripts/readme.md). Run the existing FIWARE setup first on a dedicated test stack. It resets subscriptions. Then provision the participating workstation IDs and emit events as shown below. The old factory orchestrator assumes movement-driven closure and is intended for RFID_ONLY.
4. Use the existing RFID agent to report the assigned skid at the workstation. Wait for the visit to appear. Send start and end for the same operation, then submit quality in the product timeline. Repeat for subsequent stations. Use a unique operation ID per visit and keep clocks synchronised.

```bash
python agent/drivolution_workstation_agent.py setup 1 2 3
# Example after RFID arrival of support ID 42 at station 1
python agent/drivolution_workstation_agent.py start 1 --skid 42 --operation run42-step1
python agent/drivolution_workstation_agent.py end 1 --skid 42 --operation run42-step1
```

The workstation JSON IoT Agent device uses ws-<station> and emits eventId, eventType, eventTimestamp (UTC with Z), skidId (numeric support ID), workstationId and operationId. Keep the same event ID and timestamp when retrying a message. The API accepts normalized NGSI-LD properties or plain values. Missing visits, mismatched operations and invalid chronology return HTTP 409. A batch can partially succeed. Recheck state before replay. Unmatched signals are rejected, with no automatic buffering. The API uses arrival receipt time, so clock skew and transport delays affect waiting-time estimates.
