# Cloud-Native Log Anomaly Detection & Auto-Remediation Platform
**DevSecOps + AIOps on AWS** · B.Sc. Computer Science & Cloud Computing capstone

**Phase 3 of 5 is complete.** A Python engine detects abnormal workload behavior, correlates metrics with logs and sends alerts. A control service runs Ansible for confirmed local simulations and tracks verified recovery in a persistent incident dashboard. The default demo uses no AWS resources. Infrastructure and delivery automation are planned for Phase 4.

## Prepare the local environment

Use a Linux, macOS or Windows with WSL2 terminal at the repository root. Use Python 3.11 or 3.12 for host tools and tests. A laptop with 8 GB RAM and at least 4 GB available to Docker is a starting estimate for the full stack.

| When | Tools and access | Check |
| --- | --- | --- |
| Phase 1 | Git, Python 3.11+ with its standard library | `git --version` and `python3 --version` |
| Phases 2–3 | Docker Engine or Docker Desktop with Compose v2, curl, browser, network access for first image pulls | `docker info`, `docker compose version`, `curl --version` |
| Phase 4 only | AWS CLI v2 with a short-lived profile, Terraform 1.6+, kubectl matching k3s, Session Manager plugin, GitHub repository with Actions and container registry access | `aws sts get-caller-identity`, `terraform version`, `kubectl version --client`, `session-manager-plugin --version` |

Ansible, monitoring tools and application dependencies run in containers. Local mode needs no AWS account, SNS subscription or paid service.

## Run Phase 3 locally

Start Docker and open a terminal in the extracted project folder. Keep an existing Phase 1 or Phase 2 `.env` so Grafana keeps its original credentials. A fresh ZIP needs the initializer once. Rebuild the app as well as the new services because the detector needs the two new workload freshness metrics.

```sh
test -f .env || python3 init_env.py
docker compose config --quiet
docker compose build app engine control
docker compose up -d
docker compose ps
docker compose logs -f engine control
```

The full stack runs eight services. The independent probe keeps traffic flowing even if the detector restarts. The app and probe share one image. The control API and dashboard share another. Ansible runs inside the control container. All service ports published to the host bind to loopback. Keep the demo local.

1. Open [Service overview](http://127.0.0.1:3000/). Allow 30–60 seconds for the first workload samples. Check that **Healthy**, **Loki** and **Auto-remediation Enabled** appear. Select a metric to view its chart and threshold.
2. Open [Workload console](http://127.0.0.1:8100/). Choose HTTP 500, set **180 seconds**, paste `FAULT_TOKEN` from your private `.env` and start the simulation. Leave the reset button alone. The long expiry gives the engine time to act first.
3. Watch the error rate rise on the incident dashboard or in [Grafana](http://127.0.0.1:3001/). The engine prints a JSON alert after confirmation. The control service runs the reset playbook. Open the incident row to compare the evidence, action, and recovery timestamps.
4. New HTTP 200 responses should appear before the incident closes. Allow the rolling window to clear and three healthy observations to arrive. Verify **Resolved**, **Fault reset succeeded** and a measured recovery time. A timeout or manual reset alone is not evidence of successful automation.
5. Try latency next. For a repeat of the same signal allow 120 seconds from the previous action. CPU load varies with available resources. Memory pressure is monitored without deliberately exhausting machine memory.

Press Ctrl+C to leave log streaming. Run `docker compose down` to stop services and keep the local records. No cloud account or remote alert service is needed.

### Detection and recovery rules

- Every five seconds the engine queries Prometheus, reads recent structured Loki events and checks the app's active simulation. The target is one workload process. A higher replica count needs per-instance correlation before enabling automated resets.
- Prometheus estimates traffic and 5xx fraction with counter increases over 30 seconds. It estimates p95 using the duration histogram. The demo requires an estimated eight requests before evaluating either traffic signal. CPU and memory are process measurements divided by the configured budgets.
- Default thresholds are 20% errors, 1 s p95, 85% CPU and 85% memory. Each signal also uses a one-sided Z-score once 60 healthy samples exist. A score of at least 3 requires a value of at least half the fixed threshold to limit false positives on very quiet baselines. Constant baselines skip statistical scoring. An engine restart resets the in-memory baseline and polling streaks.
- Three consecutive abnormal observations of the same signal open one incident. Only distinct scrapes with newer workload data count. A stale target, missing measurements or stopped probe prevents verified recovery. A gap in reporting eventually displays unknown health.
- Local automatic action requires a matching fault type and ID in both the active app state and a recent workload log. Missing evidence produces an alert without a reset. Fresh corroboration can still authorize a reset on a later abnormal observation. The app checks the ID again at reset time. Other causes stay alert-only.
- The control service atomically reserves one action at a time per incident. Each incident has at most one automatic attempt. A cooldown per signal applies across incidents. An active incident in cooldown can be retried automatically after the cooldown if it has never attempted an action. A failed or interrupted attempt requires an explicit operator retry after cooldown.
- Recovery requires three consecutive healthy observations of the service, recent workload successes, no active simulation, all four metrics available and no running playbook. Historical logs support diagnosis. They cannot prove recovery. The dashboard shows current values, the latest 720 observations, the most recent 200 incidents with open incidents first, and lifetime counts and MTTR across the SQLite records. Sample history is retained for one day. Timestamps are stored as Unix seconds and shown in browser local time.

### Operator API and credentials

`GET /api/overview` and `GET /api/incidents/{id}` on the control service are read-only. An incident detail includes all action attempts. `POST /api/samples` and `POST /api/incidents/{id}/alert` are engine-only writes. `POST /api/incidents/{id}/remediate` accepts an allowlisted action for a currently confirmed incident. All three write routes require the private `CONTROL_TOKEN` as a Bearer credential. The dashboard never receives that token. Only the app and control service share the reset credential.

To demonstrate operator approval, set `AUTO_REMEDIATE=false` in `.env`, run `docker compose up -d control`, then inject a fresh failure and wait for confirmation. Replace the incident number below with the open ID. The command uses the default host port and reads the authorization header from standard input.

```sh
ID=1
sed -n 's/^CONTROL_TOKEN=/Authorization: Bearer /p' .env | \
  curl -fsS -H @- -H 'Content-Type: application/json' --data '{"action":"reset"}' \
  "http://127.0.0.1:3000/api/incidents/$ID/remediate"
```

HTTP 202 means accepted. Read the incident detail for the actual playbook result and subsequent health verification. HTTP 409 means the incident or requested action is ineligible. Restore `AUTO_REMEDIATE=true` and recreate the control service after the exercise.

Console alerts are always logged. Optional `ALERT_BACKEND=webhook` expects a private HTTPS `ALERT_WEBHOOK_URL`. The endpoint must accept JSON. `ALERT_BACKEND=sns` expects `SNS_TOPIC_ARN`, `AWS_REGION` and a runtime AWS role with publish permission. No AWS secrets are bundled. Remote alert failures are recorded separately from the playbook result.

The local demo uses `REMEDIATION_MODE=local`. The supplied Kubernetes playbooks are for the later k3s deployment. In `k3s` mode, operator-only `restart` requests patch the pod template of deployment `workload` in the service account namespace. The `scale` action additionally requires `ALLOW_SCALE=true` and `WORKLOAD_DB=postgresql` inside the controller. It sets the deployment to two replicas. Both require the appropriate service account permissions. A successful API patch only records that the cluster accepted the request. No cluster is created in this phase.

### Test Phase 3

Use Python 3.11 or 3.12 on Linux, macOS or WSL2. All dependencies for the local deployment already run inside Docker. To run the full isolated test suite on the host, use a virtual environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r app/requirements-test.txt -r engine/requirements.txt -r remediation/requirements.txt
python -m pytest -q app/tests engine/tests remediation/tests
for play in remediation/*.yml; do ansible-playbook -i remediation/inventory.ini --syntax-check "$play"; done
```

With the default Compose stack running, these opt-in smoke tests inject real faults. Run them one at a time, with no existing simulation or open incident. The script waits for matching Loki evidence, automatic Ansible success, a recorded alert, verified recovery and a fresh successful request. A CPU-constrained host may keep the CPU test below threshold. If a test stops prematurely, use the workload console's recovery control or allow the configured expiry to clear the simulation.

```sh
python3 remediation/tests/smoke.py error
python3 remediation/tests/smoke.py latency
python3 remediation/tests/smoke.py cpu
```

### Reference run

The Phase 3 validation used real Prometheus and Loki data from the containerized workload, probe and collectors. The detector and control service ran as local Python processes in this three-incident measurement. Each scenario used the default thresholds, console alerts and the actual Ansible reset playbook. The dashboard measured from confirmation through verification, including the window during which earlier failures still influenced the metrics.

| Simulation | Playbook duration | Verified recovery |
| --- | ---: | ---: |
| HTTP 500 | 3.9 s | 40.1 s |
| Added latency | 2.5 s | 45.0 s |
| CPU load | 3.7 s | 19.7 s |

These three resolved incidents produced **34.9 seconds MTTR**. They are measurements from a single demo run. A fresh install starts without incident records. Hardware, polling alignment and competing workloads affect subsequent results. The isolated suite covered all four signals, stale telemetry, duplicate actions, API authorization and persistence. Webhook and SNS tests used mocks. The Kubernetes playbooks were syntax-checked only.

A separate eight-container check confirmed the HTTP 500 recovery path in 40.2 seconds, including an authenticated reset and new successful requests. Grafana also returned the corresponding metrics and logs. The Cloud test host uses a space-intensive Docker VFS driver. That check used temporary flattened images and read-only mounts for runtime files to fit its disk. The repository uses standard images and builds, without those host-specific overrides.

## Phase 2 workload and monitoring reference

To reproduce the six-service manual demonstration independently, use a stopped stack and start just the Phase 2 services.

```sh
test -f .env || python3 init_env.py
docker compose build app
docker compose up -d app probe prometheus promtail loki grafana
```

1. Open [the workload console](http://127.0.0.1:8100/). The probe sends a database-backed request every two seconds. Look for green HTTP 200 rows. Use **Run request** to add one immediately.
2. Open [Grafana](http://127.0.0.1:3001/) and sign in with `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` from `.env`. The home dashboard is **Cloudline · Workload overview**. Allow 30 seconds for scrapes and log ingestion. Grafana initializes the admin password only on first use of a new volume.
3. In the workload console, choose **HTTP 500 error**, set 45 seconds, paste `FAULT_TOKEN` and select **Start simulation**. Watch the 5xx rate rise in Grafana. In **Explore → Loki**, query `{job="workload",event="work"} | json | status="500"`. Use `{job="workload",event="fault_started"}` to see when the fault began.
4. Paste `RECOVERY_TOKEN` into the console and select **Reset simulation**, or let the timer expire. Watch new HTTP 200 responses arrive. Grafana uses a rolling 30-second window, so the error rate takes time to fall. The console summarizes up to 60 recent requests and uses exact recorded durations. Grafana estimates p95 from histogram buckets.
5. Try the latency and CPU options separately. Latency adds 1.5 seconds to each workload request. CPU starts one busy thread. CPU readings depend on the scheduler and available cores. Use the error or latency scenario for the most repeatable demo on a busy laptop.

The app serves one process with one active simulation. Injection and reset tokens are submitted as Bearer credentials and cleared from the input. Changing `ENABLE_FAULTS=false` and recreating the app disables both controls. Do not expose this demo to a public network. The application resets on restart, while completed transaction counts and telemetry remain in named volumes. Monitoring retention is 24 hours, subject to storage limits and compaction.

### REST API

| Method and path | Behavior |
| --- | --- |
| `GET /health` | Liveness, independent of the database |
| `GET /ready` | Reads the durable count, returns 503 on a database outage |
| `GET /work` | Atomically increments the count on success, returns 500 on a simulated error |
| `GET /status` | Current fault ID, remaining time and up to 60 recent requests |
| `GET /metrics` | Prometheus counters, duration histogram, process CPU and resident memory ratios |
| `POST /simulate-error`, `/simulate-latency`, `/simulate-cpu` | Require `FAULT_TOKEN`. Optional `?seconds=45` from 1 to `FAULT_TTL_SECONDS` (default 180, maximum 300) |
| `POST /reset/{fault_id}` | Requires `RECOVERY_TOKEN`. An old ID returns 409 without stopping a newer fault |

For a command-line check, use the generated local configuration. These commands read only the two generated tokens and host port. Avoid running them with shell tracing enabled.

```sh
BASE="http://127.0.0.1:$(sed -n 's/^APP_PORT=//p' .env)"
curl -fsS "$BASE/ready"
curl -fsS "$BASE/work"
ID=$(curl -fsS -X POST -H "Authorization: Bearer $(sed -n 's/^FAULT_TOKEN=//p' .env)" \
  "$BASE/simulate-error?seconds=45" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -i "$BASE/work"
curl -fsS -X POST -H "Authorization: Bearer $(sed -n 's/^RECOVERY_TOKEN=//p' .env)" "$BASE/reset/$ID"
curl -fsS "$BASE/work"
```

The middle workload request should return HTTP 500. The last should return HTTP 200. A second simultaneous simulation returns 409. Invalid credentials return 401, disabled controls return 403, and an invalid duration returns 422.

### Tests and diagnostics

For Phase 2 alone, run the workload tests without Docker. The test dependency file includes the application dependencies.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r app/requirements-test.txt
python -m pytest -q app/tests
```

With Compose running and no simulation active, run `python3 app/tests/smoke.py`. This optional integration test uses the generated `.env`, injects one short error, resets it, and verifies the counter and the same fault ID in Loki through Grafana. It requires the demo controls to be enabled.

- **App only** — After installing the dependencies above, run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8100 --no-access-log`. Direct host execution uses a local SQLite file with simulations disabled by default. It does not load `.env` automatically. Run `python -m app.probe` in a second terminal for steady traffic.
- **PostgreSQL** — SQLite works out of the box. To switch, set `DATABASE_URL` to a private `postgresql+psycopg://` connection string reachable from the app container, then recreate the app. Use a dedicated empty database and a role allowed to create the counter table. Use TLS with certificate verification over a network. Existing SQLite records are not copied.
- **Missing data** — Check `docker compose ps`, `docker compose logs --tail=50 app probe promtail loki` and [Prometheus targets](http://127.0.0.1:9090/targets). The target should be UP. Look for `work_requests_total` at [the metrics endpoint](http://127.0.0.1:8100/metrics).
- **Port conflict** — Edit the affected host port in `.env`, run `docker compose up -d` and use the new URL. Container-to-container ports stay unchanged.
- **Shutdown** — Run `docker compose down` to keep the data. Only use `docker compose down -v` when you intend to erase all local project volumes, including SQLite and Grafana state.

### Local access

| Component | Browser URL | Purpose |
| --- | --- | --- |
| FastAPI | http://127.0.0.1:8100/docs | REST API, health and fault controls |
| Grafana | http://127.0.0.1:3001 | Metrics and log exploration |
| Prometheus | http://127.0.0.1:9090 | Scrape targets and queries |
| Incident dashboard | http://127.0.0.1:3000 | Live health, evidence, actions and MTTR |

The four `*_PORT` values in [.env.example](.env.example) change host ports. Compose binds published ports to loopback. Internal clients use service names and fixed container ports. Loki and the collectors need no published ports.

## Complete target repository tree

Files for Phases 1 through 3 are included. Later phases show the implementation plan. Git tracks files, so planned directories may be absent in a fresh clone. Root files are shared setup and documentation, not additional modules.

```text
cloud-log-platform/
├── README.md                              [1] design and setup
├── .env.example                           [1] local settings
├── .gitignore                             [1] credentials, state, runtime data
├── init_env.py                            [1] local credential initialization
├── docker-compose.yml                     [2] local stack, extended in Phase 3
├── VIVA.md                                [5] demo and troubleshooting
├── REPORT.md                              [5] OU diagrams, algorithms and results
├── infra/                                 Module 1 · Phase 4
│   ├── main.tf
│   ├── vpc.tf
│   ├── ec2.tf
│   ├── rds.tf
│   ├── variables.tf
│   ├── outputs.tf
│   ├── destroy.sh
│   └── modules/
│       ├── network/
│       │   ├── main.tf
│       │   ├── variables.tf
│       │   └── outputs.tf
│       ├── compute/
│       │   ├── main.tf
│       │   ├── variables.tf
│       │   ├── outputs.tf
│       │   └── bootstrap.sh.tftpl
│       └── database/
│           ├── main.tf
│           ├── variables.tf
│           └── outputs.tf
├── app/                                   Module 2 · Phase 2
│   ├── __init__.py
│   ├── main.py
│   ├── routes.py
│   ├── faults.py
│   ├── database.py
│   ├── metrics.py
│   ├── probe.py
│   ├── static/
│   │   ├── index.html
│   │   ├── style.css
│   │   └── console.js
│   ├── requirements.in
│   ├── requirements-test.in
│   ├── requirements-test.txt
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .dockerignore
│   └── tests/
│       ├── smoke.py
│       ├── conftest.py
│       ├── test_routes.py
│       ├── test_faults.py
│       └── test_metrics.py
├── .github/
│   └── workflows/                         Module 3 · Phase 4
│       └── pipeline.yml
├── k8s/                                   Module 3 · Phase 4
│   ├── base/
│   │   ├── kustomization.yaml
│   │   ├── namespace.yaml
│   │   ├── app.yaml
│   │   ├── engine.yaml
│   │   ├── control.yaml
│   │   ├── rbac.yaml
│   │   ├── storage.yaml
│   │   ├── monitoring.yaml
│   │   └── network-policies.yaml
│   └── overlays/
│       └── aws/
│           ├── kustomization.yaml
│           └── config.yaml
├── monitoring/                            Module 4 · Phase 2
│   ├── prometheus/
│   │   └── prometheus.yml
│   ├── loki/
│   │   └── loki.yml
│   ├── promtail/
│   │   └── promtail.yml
│   └── grafana/
│       ├── provisioning/
│       │   ├── datasources/
│       │   │   └── sources.yml
│       │   └── dashboards/
│       │       └── provider.yml
│       └── dashboards/
│           └── application.json
├── engine/                                Module 5 · Phase 3
│   ├── __init__.py
│   ├── detector.py
│   ├── config.py
│   ├── telemetry.py
│   ├── root_cause.py
│   ├── alerter.py
│   ├── requirements.in
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .dockerignore
│   └── tests/
│       ├── test_detector.py
│       └── test_alerts.py
├── remediation/                           Module 6 · Phase 3
│   ├── __init__.py
│   ├── api.py
│   ├── incidents.py
│   ├── runner.py
│   ├── inventory.ini
│   ├── reset_fault.yml
│   ├── restart_service.yml
│   ├── scale_deployment.yml
│   ├── requirements.in
│   ├── Dockerfile.dockerignore
│   ├── requirements.txt
│   ├── Dockerfile
│   └── tests/
│       ├── conftest.py
│       ├── smoke.py
│       ├── test_api.py
│       └── test_incidents.py
└── dashboard/                             Module 6 · Phase 3
    ├── index.html
    └── static/
        ├── styles.css
        └── dashboard.js
```

## High-level data flow

An independent probe keeps generating traffic during detector restarts. The local path ends at the workload reset API. The k3s deployment is planned for Phase 4.

```mermaid
flowchart LR
    Student["Student"] -->|request or bounded fault| App["FastAPI"]
    Probe["Traffic probe"] -->|synthetic requests| App
    Engine["Detection engine"] -->|check active simulation| App
    App -->|application data| DB[("SQLite or PostgreSQL")]
    Prom["Prometheus"] -->|scrape /metrics| App
    App -->|JSON log file| Tail["Promtail"]
    Tail --> Loki["Loki"]
    Prom -->|query results| Grafana["Grafana"]
    Loki -->|query results| Grafana
    Prom -->|metrics| Engine
    Loki -->|supporting evidence| Engine
    Engine -->|confirmed alert| Alerts["Console, webhook or SNS"]
    Engine -->|open or resolve| Control["Remediation API"]
    Control --> History[("Incident history")]
    Control -->|approved action| Runner["Ansible"]
    Runner -->|reset demo fault| App
    Runner -->|restricted rollout or scaling| K3s["k3s"]
    Control -->|health, actions and MTTR| UI["Incident dashboard"]
```

### One incident from start to recovery

1. **Observe.** The probe requests `GET /work` every two seconds. The app serves a small database-backed workload and records request counts, latency histograms and resource utilization. Prometheus scrapes every five seconds. Promtail forwards structured app logs from a shared volume to Loki. Grafana reads both sources. Health checks, metrics scrapes and administrative routes stay outside workload statistics.
2. **Inject.** An authenticated `POST /simulate-error`, `POST /simulate-latency` or `POST /simulate-cpu` starts a bounded fault. It affects subsequent work until reset or expiry. The default expiry is 180 seconds, so a failed demo cannot leave the workload in fault mode indefinitely. Liveness and recovery endpoints remain available.
3. **Detect.** Every five seconds, evaluate a rolling 30-second window. Start with 5xx fraction ≥ 20%, p95 latency ≥ 1 second, or CPU or memory ≥ 85% of the configured container limit. Require at least eight workload requests for traffic-based signals. Supplement these fixed thresholds with one-sided Z-scores against 60 healthy samples. Skip statistical scoring during warm-up or for a constant baseline. Missing or stale telemetry means unknown health.
4. **Explain and alert.** Require three consecutive abnormal polls for the same signal. Correlate metrics with recent Loki entries, record a probable cause with evidence and open one incident per active condition. Use console alerts locally. Webhook and SNS are optional. Missing logs lower confidence. They must never be treated as proof of recovery.
5. **Act.** The engine authenticates to the control API. That service owns incident history and serves the dashboard. It maps approved actions to fixed Ansible playbooks. In local mode, clear only the matching injected fault through an authenticated reset endpoint. This requires no Docker socket or privileged container. In k3s, a restricted service account can restart the target deployment. Scaling is opt-in and requires a shared PostgreSQL database. Unknown causes generate alerts only. Record each action result and enforce a 120-second cooldown.
6. **Verify.** Require three consecutive healthy polls with fresh workload data before closing an incident. A successful playbook alone cannot close it. Store timestamps in UTC. Show unresolved incidents separately and record whether the fault expired or was reset.

**MTTR** is the arithmetic mean of `recovered_at − detected_at` for resolved incidents only. Detection time is the confirmation timestamp. Recovery time is the final healthy confirmation. This includes the observation window and verification delay. With no resolved incidents, the dashboard displays a dash. For example, two resolved incidents lasting 30 and 50 seconds yield 40 seconds, even if a third remains open.

## Deployment and security decisions

| Concern | Local Compose | AWS with k3s |
| --- | --- | --- |
| Runtime | Non-root services on a private Compose network | Single EC2 instance, default t3.medium, with resource limits and short telemetry retention |
| Persistence | Separate SQLite volumes for app and incident history | Persistent volumes on the node, optional private RDS PostgreSQL for app data |
| Access | Loopback-only published ports, authenticated mutations | Session Manager port forwarding, private cluster services, no public Kubernetes API or database |
| Fault safety | Enabled for the isolated demo, time-limited and token-protected | Disabled by default, explicitly enabled for a controlled viva |
| Secrets | Generated `.env`, scoped to each service | Runtime secrets, instance role and short-lived GitHub OIDC credentials |
| Alerts | Console by default | Optional SNS publish permission scoped to one topic |
| Cost | Existing laptop, no cloud resources | EC2, public IPv4, EBS, S3, data transfer and optional managed services can incur charges |

- **Credential boundaries.** `FAULT_TOKEN` authorizes injection, `CONTROL_TOKEN` authorizes engine writes, and `RECOVERY_TOKEN` authorizes the reset playbook. Keep tokens out of URLs, dashboard JavaScript and logs. The Grafana password is separate.
- **Network and storage.** Terraform will create a VPC with public and private subnets across two Availability Zones. The node uses a public subnet for outbound access without a NAT gateway. Security groups restrict ingress. Optional RDS accepts traffic only from the node security group. A private encrypted S3 bucket holds exported incident reports. A single node is a budget choice and a single point of failure.
- **Release path.** GitHub Actions runs pytest, builds the application images and scans each with Trivy. A CRITICAL finding or scan failure blocks release. A trusted main-branch job can publish passing images, update the deployment manifests with immutable image digests and apply them through AWS Systems Manager. Pull requests receive no deployment credentials.
- **Collector lifecycle.** The requested Promtail collector reached [end of life on March 2, 2026](https://grafana.com/docs/loki/latest/send-data/promtail/). Keep it isolated for syllabus compatibility. Use a supported collector such as Grafana Alloy before a long-lived production deployment.
- **Teardown.** Phases 1 through 3 provision no AWS resources. The Phase 4 guide and `infra/destroy.sh` will cover checking account and region, reviewing the destroy plan, preserving needed records, and verifying removal of billable resources.

## README roadmap and approval checkpoints

| Phase | Section to deliver | Acceptance check |
| --- | --- | --- |
| 1 | Repository plan, configuration and prerequisites | Initialize private credentials, verify Git ignores them and preserve existing values on rerun |
| 2 | Local startup, REST examples, tests, monitoring and shutdown | Pass pytest, exercise bounded faults and see app metrics and logs in Grafana |
| 3 | Anomaly detection, alerts, Ansible and dashboard | Observe a confirmed incident, recorded remediation and measured recovery |
| 4 | Terraform, k3s bootstrap, secure delivery and teardown | Validate infrastructure and manifests, check scan gate and document deployment verification |
| 5 | Viva walkthrough, troubleshooting and OU report | Include architecture, DFD levels 0 and 1, use case, class, activity and sequence diagrams, detector pseudocode and actual test results |

Each phase begins after approval of the preceding one.
