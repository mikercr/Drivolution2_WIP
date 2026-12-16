# Research supplement

## Study scope

These records were generated in software using one product per manufacturing order. They are separate from the smaller integration tests. Timing measurements belong to the archived implementation and shared host.

| Study | Measured scope | Result |
|---|---|---|
| E1 | 100 orders per mode across three models | 500 closed visits per mode |
| E2 | First arrivals only | 17,190 burst and 3,000 measured sustained arrivals persisted |
| E3 | 140 extra orders and 30 simulation seeds per scenario | At 5% loss of one signal type, 77.23% of five-visit traces retained all required reports |
| E4 | Six active orders per completed run, three runs | 270 verified browser updates after controlled reload, median 307.63 ms and p95 1,021 ms |

For a single signal type with k losses selected uniformly among N planned visits, the probability of retaining all L reports for one order is C(N−L,k) / C(N,k), where C denotes the binomial coefficient. With N = 500, L = 5 and k = 25 this gives 77.30%. Trace coverage measures available evidence. Quality release is a separate condition for closure.

## Recompute from supplied records

From the studies directory with Python 3, NumPy and pandas installed, run

    OUTPUT="$PWD/results" python report.py

Compare with [summary.txt](summary.txt). Each manufacturing order has one product. The scripts use the same integer for the product and manufacturing order in a fresh schema. One customer order groups the units. E1 processes 100 of 240 provisioned orders per mode. F uses the remaining 140 for E3. E4 processes six of 100 per launch. Runs share host resources. Do not compare timings causally with earlier fixtures.

* E1 and E3 use visits-R/S/F (one row per visit), challenge (one row per product) and matched5/10 (per-seed scenario aggregates). Simulated times are seconds. Matched rows are reproducible by seed. The paired_duration_mae column restricts errors to eligible adjacent visits. Under faults eligibility varies by mode. Use clean rows for matched comparisons. Order coverage in matched rows is a model output. In S and R it assumes terminal release. LateA levels are seconds added to every arrival. Other nonzero levels are fractions.
* E2 uses requests and load files by mode. Timings are milliseconds. Scheduled time includes dispatch lag. Trial 0 in sustained files is warm-up. CPU percentage uses one core as 100%. RSS is the largest API process sample in decimal MB. The inclusive percentiles in the burst table are computed per profile before taking medians across blocks.
* E4 uses e4-1 through e4-3, one row per verified update. All times are milliseconds. callback_ms is cumulative to callback ingress and confirmed_ms is cumulative through the API response. visible_ms includes the reload. Two other launches failed on the first connection to the agent and yielded no timing records. Three completed trials are included.

## Re-run on a disposable local test installation

Use https://github.com/mikercr/Drivolution2_WIP/tree/626225bd94435eae8fe06ec2c29b9a2aa0a290fe with a copy of this studies directory in its root to reproduce the archived measurements. The current branch additionally enforces product uniqueness. Start a dedicated local PostgreSQL database with permission to create schemas. Use a fresh output directory to preserve the original records. Run from the repository root in Bash with .NET 8 SDK, Python 3 and Node.js.

    set -e
    dotnet build api
    python -m pip install numpy pandas psycopg2-binary requests bcrypt python-dotenv psutil playwright
    (cd dashboard && npm ci)
    export OUTPUT="$PWD/rerun"
    mkdir -p "$OUTPUT"
    export WIP_TEST_DSN="host=127.0.0.1 port=5432 dbname=wip_test user=wip_test"
    # Configure the test user's password in .pgpass if needed.
    for mode in RFID_START_END RFID_START RFID_ONLY; do
      WIP_MODE=$mode python studies/integration.py actual
      WIP_MODE=$mode python studies/integration.py load
    done
    WIP_MODE=RFID_START_END python studies/integration.py sustain
    PHASES=5 python studies/matched.py
    PHASES=10 python studies/matched.py

The fixture creates a temporary schema per invocation and removes it on exit. The API runs from the Debug build on a local ephemeral port. Use a clean test shell without production configuration. The actual command in full mode also runs the challenge probes. The numerical model can run independently without the API.

## E4 native service example

Use an isolated machine or network namespace. Install mongod 7.0.14, Orion-LD reporting post-v1.14.0 (image manifest sha256:8a3aa81d868b6239f7a950c84813ed76b1318e4eacdc873e6a21e2b528483e82), JSON IoT Agent 3.14.0-next (telefonicaid/iotagent-json db84e900d932a73c7fac9f9b92e4966c972ab3ea with dependencies installed), and Chromium. The runs used Node 24.24.0, headless Chromium from @sparticuz/chromium, PostgreSQL 19 and .NET SDK 8.0.428. Supply absolute paths to the installed agent, broker context directory and browser. Ensure ports 1026, 1027, 4041, 5173, 7896 and 27017 are free. The observer on 1027 starts inside fiware.py. Wait for services to be ready and use a fresh database and fresh services per run.

    export IOT_DIR=/path/to/iotagent-json CONTEXT_DIR=/path/to/ldcontexts CHROMIUM=/path/to/chromium
    for t in 1 2 3; do TRIAL=$t bash studies/start-fiware.sh; done
    python studies/report.py

The startup example adapts local binary paths for a standard installation. The software dependencies and binaries are external. Timings are host-dependent. The measurements do not include a physical reader, industrial machine, MES, production network or autonomous screen refresh.
