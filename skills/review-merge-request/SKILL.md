---
name: review-merge-request
description: Review a requested merge request, pull request, branch diff, commit, staged change, or uncommitted change in a source-read-only manner using high-confidence engineering rules.
---

# Merge Request Review

## Goal

Find actionable defects introduced or exposed by the requested change without
modifying tracked repository content or Git state.

Prefer a small number of high-confidence findings over a large number of
speculative observations.

## Inputs

The review target may be:

- uncommitted changes;
- staged changes;
- a commit;
- a branch diff;
- a merge request or pull request diff.

The caller or harness is responsible for identifying the requested target.

## Review procedure

1. Determine the exact requested change set.
2. Prepare the requested diff once; inspect it before surrounding code. Read relevant
   files with line numbers on first inspection and reuse those excerpts. Revisit
   only targeted ranges needed to establish a defect, never solely for PASS entries.
3. Inspect surrounding code only when needed to understand the changed behavior.
4. Identify the affected technologies and load only applicable references and
   rules.
5. Review in this priority order:
   - compilation and API correctness;
   - logical and functional correctness;
   - runtime exceptions and null handling;
   - regressions and backward compatibility;
   - Spring configuration and dependency injection;
   - transaction boundaries;
   - concurrency and thread safety;
   - authentication and authorization;
   - validation and error handling;
   - database consistency and Flyway migrations;
   - inefficient database access and resource leaks;
   - changed-behavior test coverage;
   - Maven/build configuration;
   - CI/CD behavior when CI/CD files are in scope;
   - maintainability.
6. Run validation only when permitted by harness policy and the Maven environment
   contract.
7. Separate source defects from environment limitations.
8. Prepare the mandatory Rule Coverage Audit and run the separate judge agent
   using the instructions below.
9. Reconcile the judge's assessment and validate the final report.
10. Produce output using `assets/output-format.md`.

## Mandatory judge execution

For every invocation of this skill, spawn one separate judge sub-agent after
the first-pass review and before finalizing the report, including when there
are no candidate findings. Use `collaboration.spawn_agent` with
`task_name: "judge"` and the default inherited context. Give it this task,
replacing the placeholders with the actual review inputs:

> Act as the independent judge. Read agents/judge/README.md. Assess candidate
> findings and every rule declaration for review <review-id>, repository
> <target-repository>, and committed or working-tree scope <scope>. Use the
> reviewer decisions at <decisions-path> and any supplied deterministic
> results and validation evidence. Review only the requested scope. Keep the
> repository and review artifacts read-only. Return your disposition and
> reasoning for each finding and each rule declaration, with evidence for any
> requested correction.

Wait for the judge's final assessment before report finalization. Preserve it
separately from the original reviewer declarations. When the host exposes an
execution reference, record the assessment using the `judge_result` audit
contract in `validators/README.md`. Reconcile findings, rule evaluations and
evidence references, then validate the reconciled report. If delegation is
unavailable or the judge cannot complete, disclose the specific limitation and
publish the available review evidence.

## Finding threshold

Report a finding only when all of the following are true:

- the issue is visible in the change or is a direct consequence of it;
- there is a plausible concrete failure or maintenance scenario;
- the evidence can be tied to a specific file and minimal relevant line range;
- the claim is not based only on an unavailable external dependency or service.

Do not produce large numbers of speculative findings.

## Scope discipline

Use `references/scope.md`.

In particular:

- do not present unrelated pre-existing issues as introduced by the patch;
- unfinished or placeholder code is a finding only under the conditions defined
  in the scope reference;
- environment limitations must not be converted into source-code defects.

## Maven validation

Use `references/maven-validation.md`.

Never run Maven without the external settings argument.

Prefer Maven Wrapper when present.

Permitted validation commands are limited to:

    ./mvnw -s "$MAVEN_SETTINGS" compile
    ./mvnw -s "$MAVEN_SETTINGS" test
    ./mvnw -s "$MAVEN_SETTINGS" verify

or, when no wrapper exists:

    mvn -s "$MAVEN_SETTINGS" compile
    mvn -s "$MAVEN_SETTINGS" test
    mvn -s "$MAVEN_SETTINGS" verify

Do not run deploy, release, version-update, formatter, repair, or dependency
purge commands.

## Docker

Do not use Docker for ordinary source validation.

Review Dockerfile or GitLab CI/CD only when the requested scope warrants it.

Do not run Docker commands unless explicitly authorized for the current review.

## Validation failure handling

When compilation or tests fail:

1. preserve the exact command from the harness command log;
2. summarize the relevant error;
3. determine whether the failure was introduced by the reviewed change;
4. distinguish source-code defects from environment limitations;
5. continue static analysis when possible;
6. do not modify files to make the build pass.

Unavailable Maven settings, Nexus, network, databases, Redis, Kafka, Docker,
credentials, certificates, or provider services are validation limitations
unless the reviewed change specifically broke their configuration.

## References

Load as applicable:

- `references/scope.md`
- `references/java.md`
- `references/spring.md`
- `references/database.md`
- `references/security.md`
- `references/testing.md`
- `references/severity.md`
- `references/maven-validation.md`

Concrete reusable rules live under:

- `rules/generic.md`
- `rules/team-review-rules.md`

Apply applicable rules only to changed code and honor the explicit
exceptions and false-positive guards in each rule.

## Final verification

Before finalizing:

- remove duplicate findings;
- remove speculative findings;
- confirm each finding is attributable to the reviewed change or clearly marked
  as pre-existing;
- confirm file and line evidence is minimal and accurate;
- verify severity against `references/severity.md`;
- preserve environment limitations separately from findings;
- include harness-provided command history and working-tree verification when
  available.

The final review must not claim that files were unchanged unless the
working-tree verification supports that claim.

## Hook lifecycle

Initialize baseline at review start with `hooks/init-review/hook.py`, independent
of Maven availability. Before each validation, call `before-validation`; after
each attempted validation, always call `after-validation` (including nonzero
exit status). Run final `verify-working-tree` even if Maven is skipped.
Use unique external `REVIEW_STATE_DIR` per review. Preserve Maven exit status.


## Mandatory Rule Coverage Audit

Use `validators/README.md` for commands, storage, provenance and exit codes.
The configured rule registry is `rules/rule-files.json`; enumerate **all** IDs
with `validators/rule_registry.py`. Preserve IDs, severities, scope restrictions,
exceptions and false-positive guards. The registry is not a substitute for reading
rules. Load applicable rule files and record the supplied manifest and hashes.
Classify every registered rule, including rules outside the changed technologies.

Record decisions incrementally as JSONL data using the permanent
`validators/report_builder.py` contract in `validators/README.md`. Do not generate
Python assembly scripts during reviews. Finalization produces one evaluation per
rule; compact v2 references are expanded internally into the existing
`assets/rule-coverage.schema.json` semantics:

- `PASS`: applicable and evaluated with sufficient evidence; record inspected
  files/ranges, what was checked in `reason`, and supporting `evidence`.
  Absence of findings, registry membership or successful JSON validation never
  implies PASS.
- `FAIL`: a concrete violation; record file/line ranges, supporting evidence and
  at least one stable finding ID. Multiple findings per rule are allowed. Apply
  the existing finding threshold; do not invent violations to fill coverage.
- `NOT_APPLICABLE`: explain why the rule does not apply using concrete diff
  context in `reason`; lack of a finding does not establish non-applicability.
- `UNVERIFIED`: applies or may apply but verification is unfinished; explain the
  limitation and list additional evidence/checks in `needed`. Missing context,
  inaccessible dependencies, unavailable execution or insufficient analysis
  coverage must remain explicit. Do not default these cases to PASS.

Include all final findings with stable IDs and P0–P3 priorities in `findings`.
Findings outside registered rules remain allowed; do not force an unrelated rule
association. Deduplicate/reconcile findings and FAIL references after judging.
`summary.applicable` conservatively includes PASS, FAIL and UNVERIFIED (including
possible applicability); its completion is structural, not semantic assurance.

Store JSON only in the external `REVIEW_STATE_DIR` initialized by the existing
integrity hook; never in the reviewed repository. Run `validate_coverage.py`
against the live configured rules. Correct invalid declarations yourself; the
validator never repairs reports. A valid report with UNVERIFIED is
`VALID_INCOMPLETE`; report this honestly. `VALID_COMPLETE` can contain FAILs and
means every registered rule has a structurally supported final declaration,
not that the code is defect-free or every violation was detected.

Use registry supply and validator artifact commands to log registered rules,
files supplied to the process, reviewer declarations and validator outcomes.
Confirmed reads require actual tool/harness event references; do not infer them
from supply, registry or declarations. The Python harness has no tool-call
interceptor or built-in judge runner. The skill launches the judge through
host delegation. Report whether the judge completed and whether observed-read
evidence was available. Only log a judge result when the executing host can
provide an actual execution reference and the judge's assessment.

The main final report includes coverage totals and every FAIL/UNVERIFIED rule.
Link the complete coverage artifact (all IDs/statuses); keep full PASS and
NOT_APPLICABLE evidence in compact structured JSON rather than repeating paths. If artifact creation is unavailable,
include coverage in the response and explicitly report the artifact/validator
limitation; do not claim successful machine validation.

## Efficient Rule Coverage

Rule coverage is an audit of the actual review process,
not a separate review pass.

During the normal review, collect evidence for all applicable rules.

Do not re-read already inspected code solely to produce PASS entries.

Use the Rule Registry to generate the complete rule list.

For clearly irrelevant rules, use NOT_APPLICABLE with concise reasons.

Only perform additional targeted inspection when a potentially
applicable rule remains UNVERIFIED and the missing evidence is
reasonably accessible.

Do not perform repeated full-repository searches to resolve
non-critical coverage uncertainty.

## Deterministic Java style analysis

After initializing integrity state and the Rule Registry, run the analyzer once
for the requested committed branch comparison, before/during the normal review:

```sh
python3 static-analysis/run_checkstyle.py --source <source-ref> --target <target-ref> --review-id <review-id>
```

Paths above are relative to review-system; the analyzer resolves its bundled
JAR/config relative to its own location. See `../../static-analysis/README.md`.
It exports only changed committed Java blobs into guarded external state and
batches them in one Checkstyle analysis invocation. It never reads dirty Java
worktree contents or downloads dependencies. Deleted and rename-only files do
not introduce style violations. The analyzer has its own before/after integrity
checks independent of Maven settings; retain final `verify-working-tree`.

Consume `static-analysis-results.json`: include confirmed findings in the normal
Findings section, reuse its existing-schema `findings` and `evaluations` for
JAVA-STYLE-001/002 in the Rule Coverage Report. Do not independently recheck
these rules when complete deterministic evidence exists. Other rules retain the
single-pass, change-oriented review. No additional LLM pass is required.

JAVA-NAMING-001 is a separate naming criterion: Checkstyle's
UnnecessaryFullyQualifiedType intentionally accepts genuine name collisions.
During the normal inspection of changed code, report a demonstrated collision
forcing an FQCN as P3 under JAVA-NAMING-001, even when JAVA-STYLE-002 is PASS.
Do not infer naming-rule coverage from the style analyzer or scan the repository
again for this purpose. Report one naming finding rather than also calling the
required qualification unnecessary.

For known gaps, parser errors, missing/invalid JAR or uncertain attribution,
retain UNVERIFIED and describe the limitation. Targeted inspection may resolve
an uncovered context; record actual evidence and reconcile coverage explicitly.
A confirmed finding may coexist with UNVERIFIED coverage when other code could
not be analyzed: retain the finding without falsely claiming complete coverage.
Do not promote an absence of diagnostics to PASS without completed file coverage.
For non-branch scopes (staged/uncommitted/commit-only), this adapter is not yet
supported: do not substitute a branch comparison; mark the affected rules
UNVERIFIED and use targeted review of the requested scope.

Finalize with the maintained builder, which consumes deterministic results directly:

```sh
python3 validators/report_builder.py --input "$REVIEW_STATE_DIR/review-decisions.jsonl" --static-results "$REVIEW_STATE_DIR/static-analysis-results.json"
```

Do not copy or recreate analyzer findings/evaluations in model output. Do not
supply separate model decisions for JAVA-STYLE-001/002 when using this artifact.
Retain unresolved contexts as UNVERIFIED; confirmed findings from independently
successful files remain actionable. The legacy `--coverage-draft` bridge remains
available for v1 consumers, but it is not the normal report-building workflow.

## Incremental decisions and context budget

Classify changed files and rule applicability once at the start. During the same
source inspection, append evidence, candidate findings and evaluations as JSONL
**data**, with reusable evidence IDs. A later explicit evaluation can revise an
earlier provisional decision. `report_builder.py --input ... --partial` lists
pending rules; it never invents PASS/NOT_APPLICABLE/UNVERIFIED declarations.
Finalization rejects missing IDs, stale rule manifests and missing references.

Reuse evidence IDs for the same inspected ranges across findings/rules. Explain
what was checked once in evidence; keep rule-specific reasons short. Do not copy
hundreds of file paths into multiple evaluations or into the final response.
Record validation command outcomes as data from actual tool calls, not inferred
commands. No second full-diff pass is allowed for coverage consolidation.

Run registry `--write-artifacts --supply` together once; the builder rechecks the
live manifest at finalization. Consume the analyzer's compact status/count summary
and artifact, not raw XML. Read additional diagnostic/evidence ranges only when
applicability needs clarification. All semantic rules and normal finding criteria
remain applicable. A fresh review-specific context is preferred when the host
supports it; never assume a cached excerpt belongs to another commit/diff.

`review-performance.jsonl` records measured Python spans; the builder publishes
`review-performance.json` with nested-span accounting and model time explicitly
NOT_MEASURED. It does not establish a 3–4 minute end-to-end host latency guarantee.
