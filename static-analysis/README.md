# Offline Java style analysis

`run_checkstyle.py` supplies evidence for the existing Rule Coverage Report;
it is not another reviewer or coverage system. Python standard library, local
Git, Java 21+ and the pinned standalone distribution are required. It does not
invoke Maven, Docker, target scripts, fixes or network clients.

## Installation and updates (setup only)

Pinned distribution: **Checkstyle 14.4.0**, `checkstyle-14.4.0-all.jar`.
The all-in-one dependency is installed at `checkstyle/jar/checkstyle.jar`.
Its locally computed SHA-256 is recorded in `distribution.json`:
`c0a521e54eabd1ece4ff7bd84cf231b012615745ed3aa4fb27ab0ca73097250c`.
This records the installed bytes; it is not an independent publisher-provenance
verification. The Maven artifact without bundled dependencies is unsuitable.

A maintainer must obtain the all-in-one release asset from the URL recorded in
`checkstyle/distribution.json` using an authorized setup process, not an MR
review. Verify its provenance and SHA-256 against a trusted independent release
record before installation. Place the verified file at
`static-analysis/checkstyle/jar/checkstyle.jar`, and record the actual 64-character
lowercase SHA-256 in `checkstyle/distribution.json`. Do not use CHECKSTYLE_JAR or
search target repositories/home for installations. No installer or review command
downloads or replaces the binary. SHA-256 proves integrity relative to the
reviewed pin, not publisher authenticity.

For example, after obtaining a trusted asset outside the target repository:

```sh
shasum -a 256 /approved/setup/checkstyle-14.4.0-all.jar
# After comparing with the trusted checksum:
mkdir -p static-analysis/checkstyle/jar
cp /approved/setup/checkstyle-14.4.0-all.jar static-analysis/checkstyle/jar/checkstyle.jar
# Record that checksum in checkstyle/distribution.json before verification.
python3 -B -c 'import importlib.util; from pathlib import Path; p=Path("static-analysis/run_checkstyle.py").resolve(); s=importlib.util.spec_from_file_location("sa", p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(m.verify_distribution())'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The verifier checks readability, the recorded hash, ZIP integrity, the executable
manifest, required check/dependency classes and the actual `java -jar --version`
response. Running the real suite also verifies that the bundled configuration,
including targeted XPath coverage guards, executes. A checksum/version match alone is
not a behavior test. If syntax/configuration/runtime support fails, no PASS is
issued. The known Checkstyle configuration DTD is resolved by Checkstyle from
its bundled resources; no target-provided configuration or external DTD is used.
Enforce network denial in the execution harness as well as this no-download code.

To update, review a specific new release and its behavior, replace the binary
and version/hash together **during setup**, run all real integration tests,
and review changed diagnostics/limitations before committing the new pin. Normal
reviews must never perform updates. Preserve Checkstyle's license with any
redistributed binary; see the upstream release's license/distribution materials.

## Review command and storage

Initialize the existing integrity baseline and registry first, as documented in
`../validators/README.md`. Set TARGET_REPO and an external REVIEW_STATE_DIR.
From any working directory (use an absolute adapter path):

```sh
python3 /absolute/review-system/static-analysis/run_checkstyle.py --source HEAD --target staging --review-id review-unique-id
```

The comparison resolves local commit IDs and `target...source` merge base.
Git diff provides added-line ranges; a single ls-tree/cat-file batch reads the
changed files without per-file Git subprocesses. Complete source blobs come from the
resolved source commit, including files whose working copy differs. No checkout,
index update or Git write occurs. Lazy fetching is disabled and Git transports
are denied, including in partial clones with missing local objects. One analysis JVM handles all changed Java
files; a small separate `--version` JVM verifies the executable distribution.
Artifacts, UTF-8 snapshots and JVM working directory are outside the target in
guarded review state. The snapshots are removed after execution. Deleted files,
rename-only changes and deletion-only Java hunks have no introduced lines.
Edited renames use destination coordinates. Symlinks/binary Java and inaccessible
refs produce explicit limitations. Non-branch scopes are not implemented: retain
UNVERIFIED for these rules rather than silently reviewing the wrong scope.

`static-analysis-results.json` records resolved scope, repository, version/hash,
file ranges, diagnostics with line/column/status, existing-format findings and
evaluations, limitations and elapsed wall time (including Git/export/verification).
Execution metadata retains the Java exit code, stdout byte count/hash, raw XML
diagnostic count, normalized/attributed counts, submitted/successful/limited file
counts and sanitized stderr. The stderr summary preserves Checkstyle error-count
lines, exact byte length/hash and the count of withheld arbitrary lines. Raw
source-bearing stderr and XML are not copied into reports or model context.
Known checks receive safe normalized messages, so credentials in source/output
are not copied into reports. Stable finding IDs use the rule and location hash.
Audit uses the existing external JSONL logger with real `static_analysis_started`
and `static_analysis_result` events; these are not model-read or judge receipts.
The adapter checks the existing integrity snapshot before/after even on failure,
independently of Maven settings. A changed tracked/Git state stops artifact
publication; nothing is automatically restored.

Use the permanent `validators/report_builder.py --static-results` workflow;
do not manually recreate findings or generate assembly scripts. Or
pass `--coverage-draft /external/draft.json` to create a separate
`rule-coverage-static-draft.json`, structurally validated with the existing
validator. Target identity must equal the result's absolute repository and
resolved `merge-base..source-commit`, and review IDs must match. Unrelated rules
are retained; finding ID collisions fail rather than overwrite. After judge or
manual revisions, run the normal final coverage validator and Markdown renderer.
V2 evidence references expand into the existing v1 coverage schema. Do not duplicate deterministic findings
in the reviewer pass. Report output links and performance timing normally.

## Coverage and attribution

- PASS: all relevant submitted files were accounted for, the JVM/XML identity
  and exit status are consistent, and no rule-specific gaps or introduced
  violations occurred within the supported check domain.
- FAIL: confirmed violations overlap added lines and have concrete finding IDs.
- NOT_APPLICABLE: no relevant added/modified Java lines. Generated paths are
  excluded for FQCN only; static-import convention retains its existing scope.
- UNVERIFIED: execution/dependency/parser/file coverage failure, known FQCN gap,
  or uncertain unchanged-line FQCN attribution. Incomplete takes precedence over
  FAIL for coverage because the existing UNVERIFIED schema disallows finding
  references; independently confirmed findings remain in Findings. A globally
  invalid execution/XML result cannot supply actionable findings.

Static imports on unchanged lines are classified OUTSIDE_CHANGED_LINES and
excluded. Unchanged-line FQCN diagnostics might reflect legacy code or a removed
naming conflict; they are separately classified and require targeted attribution,
never silently promoted into findings. A diagnostic column is the Checkstyle AST
location, not necessarily the first character of a complete qualified name.
Changed-line intersection is deliberately conservative; do not invent locations
when a multi-line expression or indirectly changed context prevents attribution.

## Pinned check limitations

The bundled 14.4.0 check and Main bytecode were inspected locally with `javap`;
real tests verify the actual installed behavior. The core check covers variable
and method-return declarations, constructor type references and other supported
type contexts. It handles explicit naming collisions (including java.util.Date
versus java.sql.Date). It is not a compiler/classpath symbol resolver.

The former broad guard matched **every annotation**, generic parameter and many
ordinary expression chains. On the representative diff it emitted 7,300 guard
messages across 232 files. The new guard only signals actual package-qualified
annotation names, package-qualified class literals, qualified nested types,
qualified types shadowed by a type parameter, and qualified type candidates in
files with wildcard imports. Simple annotations (`@Test`, `@Mapper`), short
nested annotations (`@EqualsAndHashCode.Include`), ordinary type parameters and
method-call chains are not evidence of a gap. Gap signals only affect changed
reference lines; they do not invalidate unrelated FQCN findings in the same file.

Qualified annotations/class literals are **targeted verification gaps**, not
fabricated style findings. Coverage remains UNVERIFIED until those contexts are
verified. Other independently confirmed diagnostics remain in Findings even
when rule coverage is incomplete. Wildcard dependency resolution, unconventional
uppercase package naming, qualified static expressions and unusual compiler-level
shadowing cannot be proven exhaustively by this syntax-only check. PASS means
completed inspection of the documented check domain, not full symbol resolution.
Do not interpret Checkstyle silence as evidence for JAVA-NAMING-001.

Package/import declarations, comments/Javadoc and string literals do not produce
style findings. Generated directories (`generated`, `generated-sources`,
`generated-test-sources`) are excluded from FQCN. Pass other known generated
locations with repeatable `--generated-path` arguments identified during normal
diff classification. No additional full source scan is required.

## Exit/XML classification

The pinned Main executes `Runtime.exit(Math.min(errorCounter, 255))`; it does
**not** use modulo 256. Only error-severity diagnostics increment that counter.
Real tests exercise more than 255 errors. The adapter checks full XML identity,
submitted file accounting, shape, severity and exit metadata before confirming
findings. A successful run can have nonzero exit status and style violations.

- CLEAN / VIOLATIONS: complete, consistent XML; warnings do not imply failure.
- PARTIAL_PARSER_FAILURE: valid batch metadata with file-level parser errors;
  other successfully analyzed files retain confirmed findings, coverage is U.
- CONFIGURATION_FAILURE, JVM_PROCESS_FAILURE, CLI_OR_PROCESS_FAILURE:
  execution did not produce a usable audit. No PASS or confirmed findings.
- MALFORMED_XML, INVALID_XML_IDENTITY, INCOMPLETE_XML,
  INCONSISTENT_EXECUTION: integrity is insufficient; known diagnostics remain
  available as REQUIRES_VERIFICATION and are not actionable findings.

A failed global audit never becomes PASS; a confirmed diagnostic from an
independently successful file is never erased by a different file's parser error.
The exact stderr stream is deliberately not retained when it might expose source
or credentials; safe lines plus byte count/hash identify it without disclosure.

CLI artifacts use compact evidence version 2. In the CLI file table, omitted
`old` means the same path as `file`; omitted `binary`/`generated` mean false.
These defaults are lossless and avoid repeating hundreds of old/new path pairs.
The Python `analyze()` API retains
its v1 finding/evaluation shape for existing integrations. The permanent report
builder imports compact deterministic decisions and evidence automatically.
See `../validators/README.md` for v2 expansion/migration and incremental JSONL.

## Tests and performance

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Adapter tests use temporary local Git repositories and synthetic XML, explicitly
separate from `RealCheckstyleTests`. Real tests use only the bundled JAR and skip
with an explicit reason if it is absent; an installed but invalid JAR causes
failures, not skips. The real suite covers the requested type-reference forms,
ignored text/import/package contexts, naming conflicts, parser failure, static
imports and execution from a different cwd. Adapter tests cover diffs, renames,
deletions, partial output, statuses, coverage validation, batching and unchanged
source/Git state. Runtime output `elapsed_seconds` measures the actual added
cost. Without a JAR no real analysis timing or syntax-detection success is
claimed; test timings for mocked XML are not a JVM benchmark.

## Naming collisions are a separate review criterion

JAVA-NAMING-001 requires a P3 finding when a demonstrated collision between
same-simple-name types forces a qualified reference in changed code. The core
UnnecessaryFullyQualifiedType check intentionally accepts such qualification;
its silence does not establish PASS for the naming rule. The reviewer evaluates
this additional criterion in the normal change-oriented inspection, using the
competing import/type identities and changed usage as evidence. No extra full
scan is required. The adapter continues to supply only JAVA-STYLE-001/002;
JAVA-NAMING-001 must receive its own evidence-based coverage declaration.

## Performance verification (2026-11-18)

Root latency was predominantly outside tools, not Java execution. The changes
remove the per-review generated Python report program, late coverage assembly,
duplicate evidence rendering and redundant style inspection. Actual host/model
latency and return to the 3–4 minute target require a new end-to-end review;
no full LLM review was run as a benchmark.

A read-only replay used the same local qr-uzb-service comparison (279 Java files).
Before the changes, measured pipeline time was 1.919 s and Java analysis 1.396 s;
raw XML was 1,756,910 bytes with 7,314 diagnostics (7,300 broad guard signals).
The Java exit was 255, but the adapter expected modulo 256 and discarded findings.
The optimized replay retains all 14 confirmed P3 findings, with 24 raw diagnostics
(10 precise unsupported references in two test files). Qualified annotation/class
literal contexts remain UNVERIFIED; they were not hidden or silently passed.

Like-for-like replay of the entire previous coverage document, retaining all
statuses, source evidence, findings and limitations, reduced JSON from 155,910
to 81,991 bytes and coverage Markdown from 79,725 to 7,108 bytes. Compact JSON
uses stable sorted keys and no indentation; shared evidence is interned once.
The benchmark-only final report is about 14 KB, but its semantic evaluations
are explicitly UNVERIFIED, so its size is not a like-for-like full-review claim.

Reproduce Python-stage measurements without Maven, network or an LLM review:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 tests/benchmark_review_pipeline.py /absolute/target --source HEAD --target staging --previous-coverage /external/old-rule-coverage.json
```

The optional prior document is only serialized/validated with its original
manifest for size comparison; no old semantic evidence is reused as a current
review. The benchmark initializes a fresh external state, runs one batch plus
the version probe, exercises the permanent builder, verifies source/Git integrity
and writes measured timings/counts, artifact sizes and NOT_MEASURED model time.
Individual stage durations are inclusive and must not be added together.

Latest measured sample (inclusive spans; do not sum nested rows):

| Stage | Before | After | Invocations after |
|---|---:|---:|---:|
| Analysis function, including Git/export/JAR/Java | 1.919188 s | 1.822881 s | 1 |
| Checkstyle analysis JVM | 1.396185 s | 1.349150 s | 1 batch / 279 files |
| JAR validation, including version probe | NOT_MEASURED | 0.294139 s | 1 |
| Git diff preparation | NOT_MEASURED | 0.075684 s | 1 |
| XML parsing | NOT_MEASURED | 0.000312 s | 1 |
| Diagnostic normalization | NOT_MEASURED | 0.000120 s | 1 |
| Diff attribution | NOT_MEASURED | 0.000058 s | 1 |
| Coverage validation | NOT_MEASURED | 0.005760 s | 1 |
| Evidence processing | NOT_MEASURED | 0.001356 s | 1 |
| Markdown report rendering/writes | NOT_MEASURED | 0.000496 s | 1 |
| Report builder CLI, including startup/guards | NOT_MEASURED | 0.564430 s | 1 |

Static-analysis JSON decreased from 217,905 to 80,149 bytes. Analysis CLI wall
was 2.497762 s including integrity checks, audit and startup; that is distinct
from analysis-function/JVM durations. Values are individual local samples, not a
controlled multi-run speedup claim. Other stages and invocation counts are in the
performance artifact. It is a snapshot as of report publication; later final-hook
events remain in `review-performance.jsonl`.

The optional skill-creator `quick_validate.py` could not execute in this setup
because PyYAML is not installed; no dependency was downloaded. The workflow's
frontmatter is unchanged. Python unit/integration tests validate the executable
contracts independently of that optional skill metadata checker.
