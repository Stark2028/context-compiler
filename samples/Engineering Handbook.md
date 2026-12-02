# Northstar Engineering Handbook

This fictional handbook describes how the Northstar engineering team builds, ships, and operates customer-facing services. Each procedure has an accountable owner and a review interval. Teams can link to the relevant section from a change request.

## Architecture and ownership

Product services are deployed in independent runtime pools. Every service lists an owning team, repository, dependency inventory, runtime identity, and alert destination in the service catalog. Teams assign a primary and secondary responder for each critical service. When a service changes owners, the receiving team confirms dashboard access, read access to service logs, and publishing permissions before the catalog entry changes.

### Service boundaries

An API contract should describe consistency guarantees, resource identifiers, and capacity assumptions. Keep domain identifiers stable when backing stores change. Put asynchronous operations behind a durable queue, and keep idempotent consumers on the processing side so a retry cannot duplicate a customer-visible action.

## Onboarding and local development

Request workspaces from the internal portal. Use individual development accounts and a disposable test tenant. Local fixtures contain synthetic records. During the first week, pair with the on-call engineer, read the service catalog, and practice the routine for restoring a development snapshot. Record onboarding friction in the engineering operations board.

### Code review

Pull requests link a change ticket and explain observed behavior, failure cases, and the validation method. Reviewers ask whether a change can be observed in production and how an operator can reverse it. Split schema migrations from behavioral changes where possible. Use focused commits so a later engineer can identify the origin of a regression.

## Production API deployment security checks

Before deploying a production API, complete all four mandatory security gates. Run the dependency and container vulnerability scans and resolve every critical finding. Pass the automated secret scan. Obtain API authentication and authorization sign-off from the service owner, including tests for cross-tenant access denial. Verify encryption in transit and record approval in the release ticket. A failed or missing gate blocks the rollout.

## Deployment failure and rollback

If a deployment fails its canary health checks, stop the rollout immediately. Roll back to the last known-good immutable artifact and confirm that the error rate and latency return to their pre-release baselines. Page the on-call engineer, open an incident record, and preserve the failed deployment logs. Resume only after the incident commander approves a new release.

## Rollout configuration

| Service tier | Canary dwell | Error-rate ceiling |
| --- | --- | --- |
| Gold | 30 minutes | 0.5 percent |
| Silver | 15 minutes | 1.0 percent |
| Bronze | 10 minutes | 2.0 percent |

A release dashboard shows request count, duration, saturation, and health. A short traffic burst can make percentiles noisy. Verify the sample size before treating a flat chart as evidence of health.

## Incident communications

The incident commander publishes a timeline with detection, acknowledgment, mitigation, and recovery timestamps. The communications lead updates internal stakeholders every 30 minutes. Write in plain language and record customer-facing symptoms without copying customer records into the incident channel.

### Post-incident reviews

Within five business days, the service owner documents the timeline, contributing factors, and follow-up items. Give every action an owner and a due date. Prefer concrete changes in monitoring, tests, or release design over reminders to be more careful. Discuss recovery checkpoints and what evidence supported each decision.

## Database operations

The ledger stores production backups for 35 days. Run a recovery drill every quarter and record elapsed time from initiating restore through the first successful integrity check. Use ephemeral restore environments and destroy them after validation. Backup retention differs from analytics snapshot retention, which is 14 days.

### Migrations and capacity

Run migration preflight against an anonymized representative data set. Use expand-and-contract changes for columns with active writers. Verify pool saturation during load tests and set explicit timeouts on transaction acquisition. Publish table-growth forecasts before requesting additional capacity.

## HTTP API engineering

Write request schemas before adding endpoints. Use idempotency keys for operations that create side effects. Mutating operations return the stable identifier of the affected resource. Clients may retry timeouts and explicit retryable responses using bounded exponential backoff and jitter. Version fields before changing their meaning.

### Error contracts

A client-facing error carries a stable code, human-readable message, and request identifier. Use response headers to communicate retry timing. Include input field names for schema errors. Server logs should correlate requests with traces without including request payloads.

## Data lifecycle

Operational metrics are retained for 90 days. Raw trace storage expires after 14 days, while alert history is retained for 180 days. Explain gaps in dashboards when a service changes metric names so historical comparisons remain interpretable.

## Build and artifact provenance

Builds emit a content digest and a dependency manifest. Generate artifacts from a clean branch revision. The artifact registry keeps immutable digests, while descriptive tags help people browse releases. Include the digest in the change record so the operations team can reproduce a running build.

## Documentation and glossary

Use the service catalog for ownership, this handbook for procedures, and architecture decisions for design history. Draft proposals should state the decision under review, the alternatives considered, and the observable conditions that would justify revisiting the choice. Each team reviews its glossary quarterly so operational terms have a single shared meaning.

## Event streams and schema evolution

An event envelope carries the schema revision, producer name, correlation identifier, partition key, and publication timestamp. Send application data in the payload. Keep the envelope stable across producers so stream routers can inspect common attributes without deserializing the entire event. Consumers declare the minimum and maximum revisions they understand and isolate unknown message types in a quarantine stream with a retention period of seven days.

Additive schema changes may proceed after representative readers pass their compatibility tests. A field rename uses dual publication for one release cycle. Record the authors and timing of the transition in the schema registry. Producers own validation at the write boundary. Consumers must remain resilient to late arrival and out-of-order delivery across partitions.

### Capacity for bursty streams

Size partitions using the busiest observed key distribution and mean payload size. Replay traffic can be twice the normal sustained volume. Confirm that retention, checkpoint cadence, and disk headroom allow a consumer to catch up after a prolonged outage. Review dead-letter volume weekly and label every replay job with the source window, parser revision, and expected output count.

## Frontend conventions

Keep critical navigation available with a keyboard and preserve focus when asynchronous updates replace content. Give every form control a visible label, show field-level validation, and leave submitted values intact after recoverable errors. For dense tables, keep headers attached to their columns and provide a readable alternative when the display narrows.

Report page performance on low-cost mobile hardware in the test lab. Capture input delay and the largest contentful element separately. Videos and rich previews load after primary actions become usable. Translate dates and numbers using the viewer's locale while using UTC for machine-readable event records.

## Billing event reconciliation

The billing worker matches incoming events to invoice rows by immutable event identifier. It writes a daily reconciliation report with totals by currency, duplicate deliveries, and events awaiting manual review. Only ledger operators can resolve mismatched settlements. Keep rounding in integer minor units and consult the currency metadata for zero-decimal currencies.

Finance reviews discrepancies over 2,500 minor units before the daily close. For unresolved events, attach an evidence bundle containing the original transaction reference, reconciliation job identifier, and normalized amount. Redact account holder names from analyst exports.

## Feature flag lifecycle

A feature flag has a written owner, a removal milestone, and an expected default. Release flags carry short lifetimes. Operational flags specify the monitoring dashboard and contacts so an on-call engineer can understand what a change will affect. Keep user identifiers out of flag names and annotations.

For tests, freeze the flag set at the start of a run. Assignment by stable cohort keeps behaviour consistent across requests for the same user. Before removing a flag, check that stored preferences and tracking events can still be interpreted after the corresponding code path is gone.

## Observability conventions

Metric labels must come from a bounded enumeration. Account IDs and raw request paths create cardinality spikes and make dashboards unreliable. Measure queue time, work duration, and external dependency time as distinct histograms. Keep percentile charts tied to a volume panel and annotate every change to metric names or labels.

Choose trace sampling by service and operation. Critical low-volume tasks can retain each trace. High-volume edges use a small random sample with a separate error-biased policy. Capture the operation name, status, and duration. Put detailed troubleshooting artifacts in the incident store and use its artifact identifier in the trace.

## Dataset publishing

Analytics jobs write Parquet partitions to a staging prefix and register schema metadata before renaming the version into the readable dataset. Manifest publication is atomic. Consumers follow the latest successful manifest rather than discovering files through listing. The job records the expected rows, late records, and coercion failures for every partition.

Partition by event date for wide time series. Introduce clustering only after query plans show a measurable reduction in reads. Rebuild metadata after deleting a partition and validate that dashboards interpret any resulting gaps. A backfill uses a separate run identifier and records the original source revision for reproducibility.

## Search and indexing

Document indexes keep a write-ahead journal of normalized operations. A periodic compaction job rewrites segments whose deleted document ratio exceeds 20 percent. Reader workers switch to the new segment set only after the index digest and document counts match the published snapshot.

Normalizers must be versioned because small changes affect ranking and deduplication. Reindex a held-out corpus to measure the impact on click-through and recall before rolling a version forward. Track language and field-level distributions, with aggregate metrics limited to groups large enough to protect individual users.

## Storage tiers and archival

Hot storage holds active metadata and the most recent month of measurements. Warm storage keeps monthly aggregates and investigation excerpts. Cold archives are optimized for bulk reads and contain compressed, manifest-backed snapshots. Each tier has a separate budget and owner.

Read operations that cross into an archival tier should return a job handle. Keep the job's progress and the final download location in the operations console. Long-lived archives use an independent integrity job to confirm every segment can be decompressed and matches its recorded digest.

## Performance review

Run performance checks on a representative dataset and publish the hardware profile, cache state, test duration, and sample count. Compare against the current stable build using the same workload. Review read, write, and batch workloads separately so a faster hot path does not conceal a slower maintenance process.

Use an arrival-rate generator when measuring latency under load. A closed-loop client waits after each request and can hide queue buildup. Include both steady and burst profiles. Record resource saturation alongside latency so a maintainer can tell whether a result is constrained by the CPU, storage, or network.

## Dependency ownership

Register each shared library with an owner and supported runtime matrix. A library removes a public method only after callers have migrated from the previous interface. Record library upgrade notes in the repository and keep runnable migration examples alongside interface tests.

A service owner may pin dependencies for reproducibility. Record the reason for a pin, the last upgrade attempt, and the expected removal date. For heavily shared modules, prefer incremental upgrades and keep configuration changes in a separate review.

## Design records

An architecture decision record has a title, affected systems, options considered, observed constraints, chosen proposal, and conditions that would cause it to be revisited. The owner records unresolved disagreements and evidence. Close obsolete records by linking to their successors so incident responders can understand which decision was in effect at a given time.

Technical proposals include a testing and migration plan for existing callers. Document wire contracts, compatibility requirements, and expected effects on tooling. Decisions affecting several teams are reviewed in the architecture forum. Small implementation changes can be captured directly in repository notes.

## Clock and time series data

Store timestamps as UTC instants and preserve the upstream zone alongside user-facing calendar events. Use monotonic clocks for elapsed time and wall clocks for event ordering across service boundaries. A trace should distinguish resource creation, processing start, and completion so each duration can be derived unambiguously.

Batch windows are inclusive at the start and exclusive at the end. Name partitions by UTC date unless an upstream billing contract requires another schedule. Record how daylight saving transitions affect the reporting period and include a test covering a repeated local hour.

## Cost attribution

Infrastructure accounts report costs by service tag, environment, and billing owner. Shared platform expenses are allocated by a published weighted measure such as request volume or total storage. Cost snapshots are stored monthly with the calculation version to preserve comparability.

A forecast includes baseline usage, seasonality, vendor rate assumptions, and expected growth. Document the error range, then review the prior forecast against actual usage before proposing another capacity change. Use the least expensive storage tier consistent with retention and latency targets.
