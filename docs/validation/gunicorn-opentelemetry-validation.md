# Gunicorn and OpenTelemetry Validation

## 1. Validation Overview

| Property | Value |
|---|---|
| Validation date | 2026-11-27 |
| Environment | Local production-like environment |
| Application server | Gunicorn 27.0.1 |
| Worker configuration | 2 synchronous workers |
| OpenTelemetry SDK | 1.45.2 |
| Reverse proxy | Caddy 2 |
| Observability backend | Grafana Cloud Free |
| Service name | `askmydata-gunicorn-validation` |
| Trace sampling ratio | 1.0 |
| Metric export interval | 60 seconds |
| Overall result | Passed within the tested scope |

## 2. Objectives

The validation was conducted to verify that AskMyData's
OpenTelemetry integration operates correctly when deployed
using a multi-process Gunicorn application server.

The objectives were to verify:

- Independent telemetry initialization in each worker.
- Distinct service instance identification.
- Successful trace and metric export from multiple workers.
- Correct application span hierarchy.
- Correct aggregation of operational metrics.
- Application availability behind an HTTPS reverse proxy.
- Graceful Gunicorn shutdown.
- Operational behavior of the direct OTLP export architecture.

This validation complements the automated test suite and the
previous privacy-oriented telemetry validation.

## 3. Validation Environment

The application was executed using the production Docker image
and the production Gunicorn configuration.

The validation environment included:

- Two synchronous Gunicorn workers.
- The existing application PostgreSQL database.
- The existing Public Demo PostgreSQL instance.
- A dedicated Caddy validation container.
- Local HTTPS using a Caddy-generated certificate.
- Direct OTLP export to Grafana Cloud.

A dedicated OpenTelemetry service name isolated validation
telemetry from other application environments.

No OpenTelemetry Collector was introduced.

The environment reproduced the main application runtime
characteristics of the planned production deployment without
requiring a publicly accessible server.

## 4. Worker Initialization

Both Gunicorn workers started successfully.

OpenTelemetry was initialized independently within each worker.

The OpenTelemetry SDK automatically assigned distinct
`service.instance.id` resource attributes to the workers.

The exported telemetry confirmed that both workers were
represented as independent service instances.

No custom worker identification mechanism was required.

## 5. Application Availability

The application was accessed through a dedicated Caddy reverse
proxy using local HTTPS.

The following endpoints returned HTTP 200:

| Endpoint | Result |
|---|---|
| `/health/live/` | Passed |
| `/health/ready/` | Passed |

The application was accessible through the browser and supported
project creation, catalog generation and natural-language
question execution.

The validation used a locally generated TLS certificate rather
than a publicly trusted production certificate.

## 6. Trace Validation

Four QuestionRuns were executed using the Badminton demo dataset.

| QuestionRun outcome | Count |
|---|---:|
| Completed | 3 |
| Clarification required | 1 |
| Total | 4 |

Both Gunicorn workers exported traces.

| Worker | Exported traces |
|---|---:|
| Worker A | 3 |
| Worker B | 1 |
| Total | 4 |

The inspected traces confirmed the expected application
span hierarchy.

A completed QuestionRun included the following structure:

```text
question_run
├── sql_generation
│   └── llm_call
├── sql_validation
├── query_execution
├── result_validation
└── answer_generation
    └── llm_call
```

A QuestionRun requiring clarification terminated after the
SQL generation stage:

```text
question_run
└── sql_generation
    └── llm_call
```

The observed traces were consistent with the corresponding
application execution paths.

## 7. Operational Metric Validation

All four application metrics were available in Grafana Cloud.

| Metric | Result |
|---|---|
| `askmydata.question_runs` | Passed |
| `askmydata.question_run.duration` | Passed |
| `askmydata.llm.tokens` | Passed |
| `askmydata.pipeline_step.duration` | Passed |

### 7.1. QuestionRun Counter

The aggregated counter values matched the four executed
QuestionRuns.

| Status | Count |
|---|---:|
| Completed | 3 |
| Clarification | 1 |
| Total | 4 |

No duplicate QuestionRun counting was observed in the
validation sample.

### 7.2. QuestionRun Duration

Histogram counts and sums were aggregated across both workers.

| Status | Count | Total duration (ms) | Mean duration (ms) |
|---|---:|---:|---:|
| Completed | 3 | 86009 | 28669.67 |
| Clarification | 1 | 8136 | 8136.00 |
| Total | 4 | 94145 | 23536.25 |

The histogram observation counts matched the QuestionRun
counter values.

### 7.3. LLM Token Usage

Token counters were aggregated across both workers.

| Token type | Count |
|---|---:|
| Prompt | 13391 |
| Completion | 7178 |
| Total | 20569 |

The exported model dimension was:

`gpt-5-mini-2025-08-07`

Token usage was successfully aggregated by token type and model.

The exported values were not independently reconciled against
the LLM provider's billing or usage records.

### 7.4. Pipeline Step Duration

| Pipeline step | Count | Total duration (ms) |
|---|---:|---:|
| SQL generation | 4 | 53676 |
| SQL validation | 3 | 16 |
| Query execution | 3 | 157 |
| Result validation | 3 | 0 |
| Answer generation | 3 | 40175 |
| Total | 16 | 94024 |

The observed execution counts were consistent with three
completed QuestionRuns and one clarification.

The zero-millisecond result validation measurements are
consistent with the application's millisecond measurement
precision for very short operations.

The sum of pipeline step durations represented approximately
99.87% of the total recorded QuestionRun duration.

SQL generation and answer generation accounted for approximately
99.68% of the total recorded QuestionRun duration.

These measurements illustrate the relative contribution of LLM
operations within this validation sample. They are not intended
to represent a general application performance benchmark.

## 8. Telemetry Export and Resource Usage

The application successfully exported traces and metrics
directly to Grafana Cloud using OTLP over HTTPS.

Two transient HTTP 429 responses were observed during metric
export.

The exporter initiated automatic retries.

The inspected application metrics remained available and
their aggregated values matched the expected QuestionRun counts.

Grafana Cloud usage metrics were inspected to investigate
potential ingestion limits.

| Indicator | Observed value |
|---|---:|
| Peak metric ingestion rate | Approximately 5.8 samples/s |
| Configured ingestion rate limit | 1500 samples/s |
| Configured ingestion burst size | 15000 samples |
| Configured global series limit per user | 15000 |

No sustained ingestion saturation was observed.

The exact cause of the HTTP 429 responses was not established.

The observations did not justify changing the default metric
export interval or introducing an OpenTelemetry Collector.

## 9. Graceful Shutdown

Gunicorn was stopped using Docker with a 30-second shutdown
timeout.

The application server received SIGTERM and both workers
terminated normally.

| Verification | Result |
|---|---|
| SIGTERM received | Passed |
| Worker termination | Passed |
| Master process termination | Passed |
| Container exit code | 0 |
| Out-of-memory termination | No |
| Shutdown errors in inspected logs | None |

The application server completed its shutdown without
requiring forced termination.

The delivery of telemetry still pending at shutdown was not
independently verified.

## 10. Operational Findings

### 10.1. Demo Database Availability

During validation, the Public Demo PostgreSQL container failed
to start because of a Docker/WSL bind-mount error.

Recreating the affected container restored normal operation
while preserving the existing PostgreSQL data volume.

The underlying cause of the bind-mount failure was not
established.

### 10.2. Readiness Coverage

The application readiness endpoint remained healthy while the
Public Demo PostgreSQL instance was unavailable.

This identified a gap in readiness coverage for Public Demo
dependencies.

#### Follow-up Improvement — 2026-11-30

A dedicated readiness improvement was subsequently implemented.

In Public Demo mode, the readiness endpoint now verifies
connectivity to the demonstration database server using Pagila
as a reference dataset and its configured read-only credentials.

The standard application mode remains independent of the
demonstration database.

The improvement was validated in the local Docker Compose
environments by stopping and restarting the demonstration
database container.

| Validation criterion | Result |
|---|---|
| Standard mode liveness during demo database outage | HTTP 200 |
| Standard mode readiness during demo database outage | HTTP 200 |
| Public Demo liveness during demo database outage | HTTP 200 |
| Public Demo readiness during demo database outage | HTTP 503 |
| Public Demo web container health during outage | Unhealthy |
| Standard environment health during outage | Healthy |
| Automatic health recovery after database restart | Passed |
| Web container restart required for recovery | No |

The readiness response contained only the generic unavailable
status, without exposing connection details or internal errors.

#### DNS Resolution Findings

The outage test identified additional latency caused by DNS
resolution failures when the demonstration database container
was stopped.

The PostgreSQL connection timeout did not bound this latency.

Restrictive resolver options were evaluated experimentally
using:

```text
RES_OPTIONS="timeout:1 attempts:1"
```

| Measurement | Default DNS configuration | Experimental DNS configuration |
|---|---:|---:|
| Mean failed DNS resolution duration | 3.949 s | 1.005 s |
| Mean failed demo database check duration | 5.282 s | 1.005 s |
| Maximum observed demo database check duration | 8.013 s | 1.010 s |
| Number of measurements per check | 3 | 5 |

With the experimental configuration:

- OpenAI hostname resolution succeeded in all five attempts;
- Grafana Cloud hostname resolution succeeded in all five attempts;
- demonstration database connectivity succeeded in all five
  attempts after database recovery;
- successful demonstration database checks took between
  5 and 14 milliseconds.

The default DNS configuration was retained because restrictive
resolver options could affect unrelated application connections
during transient network failures.

These measurements do not establish DNS reliability under
degraded network conditions.

Some Docker healthchecks failed through HTTP request timeouts
rather than receiving HTTP 503 responses. The web container
was nevertheless correctly marked as unhealthy.

#### Regression Validation

| Validation | Result |
|---|---|
| Ruff linting | Passed |
| Ruff formatting | 218 files compliant |
| Django system checks | Passed |
| Pending model migrations | None |
| Standard test suite | 622/622 passed |
| Public Demo test suite | 51/51 passed |

#### Gunicorn Validation — 2026-11-30

The updated readiness implementation was subsequently
validated using a dedicated production-like Gunicorn container.

The production image was rebuilt to include the updated
implementation.

| Configuration | Value |
|---|---|
| Gunicorn version | 27.0.1 |
| Worker class | sync |
| Number of workers | 2 |
| Worker timeout | 120 seconds |
| Django DEBUG | False |
| Public Demo mode | Enabled |
| OpenTelemetry | Disabled |
| HTTPS redirection | Enabled |

The production healthcheck configuration was verified directly
from the running container.

The validation used internal HTTP requests with the production
Host and forwarded protocol headers. Caddy was not required
for this targeted validation.

##### Normal Operation

Five sequential requests were issued to each health endpoint.

| Metric | Liveness | Readiness |
|---|---:|---:|
| Successful HTTP 200 responses | 5/5 | 5/5 |
| Minimum duration | 1 ms | 13 ms |
| Maximum duration | 14 ms | 22 ms |
| Mean duration | 3.8 ms | 16.2 ms |
| Median duration | 1 ms | 14 ms |

##### Demonstration Database Outage

The demonstration database container was stopped while the
Gunicorn validation container remained running.

Three sequential requests were issued to each health endpoint.

| Metric | Liveness | Readiness |
|---|---:|---:|
| Expected HTTP status | 200 | 503 |
| Expected responses received | 3/3 | 3/3 |
| Minimum duration | 4 ms | 8.023 s |
| Maximum duration | 15 ms | 8.029 s |
| Mean duration | 9 ms | 8.025 s |

Both the local Public Demo web container and the Gunicorn
validation container became unhealthy.

The standard application environment remained healthy.

The five most recent Gunicorn container healthchecks failed
through HTTP request timeouts.

Django logs confirmed that the readiness endpoint generated
HTTP 503 responses.

No Gunicorn worker timeout or unexpected worker restart was
observed.

##### Concurrent Health Requests

Two readiness requests were issued concurrently while the
demonstration database remained unavailable.

A liveness request was issued approximately 500 milliseconds
later.

| Request | Relative start time | HTTP status | Duration |
|---|---:|---:|---:|
| Readiness 1 | 0.001 s | 503 | 8.035 s |
| Readiness 2 | 0.002 s | 503 | 8.034 s |
| Liveness | 0.507 s | 200 | 7.531 s |

The liveness request completed at approximately the same time
as the two readiness requests.

This result is consistent with temporary saturation of both
synchronous Gunicorn workers.

The liveness endpoint remained functionally independent of
database connectivity, but its responsiveness was affected
by worker availability.

Both workers remained active after the test.

The automatic Docker healthcheck remained enabled during
the experiment and could also contribute to worker occupancy.

This was a targeted concurrency experiment rather than an
isolated concurrency benchmark or a sustained load test.

##### Automatic Recovery

The demonstration database container was restarted without
restarting either web container.

| Validation criterion | Result |
|---|---|
| Gunicorn container health restored | Passed |
| Local Public Demo container health restored | Passed |
| Standard environment remained healthy | Passed |
| Healthcheck failure streak after recovery | 0 |
| Web container restart count | 0 |
| Manual web restart required | No |

Five additional sequential requests were issued to each
health endpoint after recovery.

| Metric | Liveness | Readiness |
|---|---:|---:|
| Successful HTTP 200 responses | 5/5 | 5/5 |
| Minimum duration | 1 ms | 13 ms |
| Maximum duration | 17 ms | 23 ms |
| Mean duration | 4.4 ms | 15.8 ms |
| Median duration | 1 ms | 14 ms |

Response times returned to the observed nominal range.

No persistent performance degradation was observed in the
post-recovery sample.

##### Shutdown and Cleanup

The dedicated Gunicorn validation container was stopped
gracefully and removed.

| Validation criterion | Result |
|---|---|
| SIGTERM handled | Yes |
| Both workers exited | Yes |
| Gunicorn master shutdown | Completed |
| Container exit code | 0 |
| Out-of-memory termination | No |
| Validation container removed | Yes |
| Remaining application containers | 5 healthy |
| Persistent database volumes retained | 3 |
| Dangling volumes | 0 |

#### Final Assessment

The readiness coverage gap has been addressed and validated
in both the local Docker Compose environments and the
production-like Gunicorn environment.

The updated implementation correctly detects demonstration
database unavailability and supports automatic health recovery.

The following limitations remain:

- PostgreSQL connection timeouts do not strictly bound DNS
  resolution latency;
- synchronous Gunicorn workers can become temporarily
  saturated during slow dependency checks;
- the reference dataset check does not independently verify
  every demonstration dataset;
- repeated requests to the public readiness endpoint may
  contribute to worker saturation;
- sustained traffic and application capacity have not been
  evaluated;
- validation on the target production server remains required.

The initial two-worker Gunicorn configuration, healthcheck
timeouts and default DNS resolver settings were retained.

No additional application code changes were introduced
following the Gunicorn validation.

The current healthcheck configuration and its operational
limitations are documented in the
[Deployment Guide](../deployment.md#10-health-checks-and-validation).

### 10.3. Environment Isolation

Local development and Public Demo containers initially shared
the same OpenTelemetry service name and activation settings.

This increased the risk of mixing telemetry from independent
application environments.

Environment-specific service names were subsequently introduced:

| Environment | Service name |
|---|---|
| Local development | `askmydata-dev` |
| Local Public Demo | `askmydata-demo-local` |
| Production | `askmydata` |
| Dedicated validation | `askmydata-gunicorn-validation` |

OpenTelemetry remains disabled by default during routine local
development.

## 11. Validation Limitations

This validation was performed in a local production-like
environment rather than on the target production server.

The following aspects remain outside the validated scope:

- Public DNS resolution and publicly trusted TLS certificates.
- Telemetry export from the target production server.
- Sustained traffic and concurrent workload testing.
- Histogram bucket aggregation and percentile accuracy.
- Independent reconciliation of LLM token usage.
- Complete delivery of pending telemetry during shutdown.
- Exhaustive investigation of transient HTTP 429 responses.
- Independent revalidation of log-to-trace correlation under
  Gunicorn.
- Revalidation of the complete telemetry privacy allowlist.

The validation sample was limited to four QuestionRuns.

## 12. Conclusion

The validation demonstrated that AskMyData's existing
OpenTelemetry integration operates with a two-worker Gunicorn
configuration.

Both workers independently exported traces and operational
metrics to Grafana Cloud.

The observed QuestionRun counters, histogram counts and
aggregated metric values were consistent with the tested
application execution paths.

No application instrumentation changes were required to support
the tested multi-process configuration.

The direct OTLP export architecture remains appropriate for the
initial Public Demo workload.

Final operational validation must be repeated on the target
production deployment.

## 13. Related Documents

- [Deployment Guide](../deployment.md)
- [ADR-0005 — OpenTelemetry Observability](../adrs/0005-opentelemetry-observability.md)
