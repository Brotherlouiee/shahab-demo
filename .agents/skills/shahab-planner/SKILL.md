---
name: shahab-planner
description: Generate, validate, explain and dynamically revise SHAHAB weekly development plans using the approved planning contract, certified Phase 4 knowledge and owner priorities.
---

# shahab-planner

Use this Skill when the owner asks in Persian or English to create the initial weekly development plan, replan it, validate it, explain a placement, display a view, inspect blockers, or compare plan versions. Interpret natural language as one of `INITIAL PLAN`, `REPLAN`, `VALIDATE`, or `EXPLAIN`; do not require a separate command parser.

## Governing rules

1. Read `docs/phase5/planning-contract/PHASE_5_EXECUTION_CONTRACT.md` first. Resolve policies, source locators, owner decisions, and output path through `source-policy-trace.csv`, `decision-register.json`, and `output-artifact-registry.json` in the same directory. The contract and these registries govern this Skill; do not infer owner approval from a recommendation.
2. Use the pinned Phase 4 Snapshot `phase4-45ed4ec10d34216cf935` from source commit `8ce742b640bbcbb87be5fc29f3a5a28d92593dec`, sealed by snapshot commit `77b664b81c420a36c21a765fae537ffa0e4010cd`. The certified files are read-only. Before planning, verify the manifest and the exact hashes of the primary graph, task graph, mapping, overlay, and required evidence against the certified source. The snapshot validator also requires the certified source commit to be an ancestor of its checkout; when `main` is a merge lineage that does not satisfy this check, run it in a temporary worktree at the certified snapshot commit, then independently confirm that the planning checkout's required bytes equal the manifest's certified bytes. Never edit or rebuild Phase 4 artifacts.
3. Use `new-project-task-graph.json` for canonical Package/Task/Subtask IDs and parent-child hierarchy; `task-map-mapping.json` for mapping status and the embedded `stage4_relation_overlay`; `task-map-graph.json` for combined code/task context; and the planning knowledge/consumption registries for interpreted constraints. Mapping is not completion, `NEW_IMPLEMENTATION` is not an effort estimate, `contains` is not execution order, absence of an edge does not authorize parallel work, and only evidence-backed `HARD_ORDER` is a hard sequence. Preserve C05A, R02, H04:003, uncovered obligations, uncertainty, and source limitations as recorded. Never infer dependencies from names or duplicate serialized relationships as independent work.
4. Preserve approved policies and IDs. D01/D02 use outcome-based deliverables and allocate work to the smallest independently estimable unit, Task or Subtask; never count a parent and its child twice. Infrastructure work has a real consumer. Respect dependencies, capacity, acceptance, and the seven-calendar-day cycle cap. Preserve approved Discovery/Delivery, security, financial, release, estimate, and risk policies. Open decisions block only their documented scope. Do not approve decisions, resolve owner questions, invent estimates, or treat UNKNOWN as zero.
5. The only stored plan is `docs/phase5/weekly-plan.json` (A01). Git supplies version history. The Skill response is the human-readable presentation; do not create a parallel Markdown plan, renderer, extra graph, database, API, UI, dashboard, service, dependency, or independent planning engine. Use the standard-library validator at `.agents/skills/shahab-planner/scripts/validate_plan.py`.
6. A proposed plan is not a commitment. A changed owner priority cannot remove approved scope, violate `HARD_ORDER`, make a contract ready, resolve an open decision, or authorize a release/payment. Never overwrite a committed plan without explicit owner approval. Show a diff and blockers before requesting approval. Do not write or commit a plan merely because analysis was requested. For a confirmed plan change, preserve the prior Git version and only apply the change the owner authorized.
7. Keep tool implementation within the approved 60-minute cap. This Skill does not make product changes, assign real work in this build mission, create the real weekly plan, start Phase 5.1, merge, or deploy.

## Modes

### INITIAL PLAN

Read the current project and contract evidence; reconcile all canonical Task/Subtask scope as assigned, completed with evidence, blocked, decision-dependent, future/unplanned, or explicitly out of scope with evidence. Group work into usable/testable outcome deliverables, potentially spanning packages, while keeping the smallest independent estimation unit as the allocation unit. Check policy readiness, dependencies, actual team/owner availability, effort and calendar time, test/review/release capacity, development versus operating cost, token estimate, acceptance, and evidence. Apply owner priorities only among feasible options. Present a proposed weekly arrangement, unknown inputs, risks, and what is needed before commitment. Do not fabricate capacity or estimates. Run the validator. Save a `PROPOSED` JSON only when the owner explicitly asks to create/update the plan; never call it committed without explicit owner approval.

### REPLAN

Read the current JSON and its Git version, understand the requested change, then identify affected outcomes, work refs, prerequisites, policies, contracts, estimates, capacity, and decision blockers. Keep completed work and prior history. Return a valid proposed plan and a clear before/after diff. If a hard constraint makes the request impossible, explain the conflict and nearest feasible choices. Validate the proposal. Do not change a committed plan until the owner explicitly approves the exact proposed change.

### VALIDATE

Read-only by default. Run `python .agents/skills/shahab-planner/scripts/validate_plan.py --plan docs/phase5/weekly-plan.json` (or the requested path). Then review policy meaning, evidence sufficiency, contract readiness, and owner authority, which the deterministic validator cannot decide. Report `VALID`, `INVALID`, or `PROPOSAL_VALID_BUT_NOT_COMMITTABLE`, with errors, warnings, blockers, work IDs, and source locators. `VALID` only means deterministic checks passed; it is not semantic approval, commitment, release, or payment authorization.

### EXPLAIN

Read-only. Answer why an item is placed, deferred, blocked, or sequenced; show relevant source/policy/dependency/capacity/estimate/decision evidence. On request, show the whole plan or weekly view, deliverable and Task/Subtask details, acceptance/tests, dependency/blocker, capacity, development/operating cost, token estimate, version diff, or a text Gantt. All views must come from the same JSON; mark missing values `UNKNOWN` and cite locators. Never invent data.

## Plan and validation behavior

- Plan JSON uses schema version `1.0`, a `plan_id`, `plan_status` (`PROPOSED` or `COMMITTED`), pinned `provenance`, `weeks`, `work_coverage`, `unplanned_work`, `evidence`, and explicit owner approval when committed. Each week has a unique ID, ISO start/end dates, cycle type, available/allocated capacity with units, status, and deliverables. Each deliverable has a unique ID, concrete outcome, canonical `work_refs`, dependencies, applicable policies, open decision blockers, effort/development cost/operating cost/token values with units, basis and source, required capacity, acceptance criteria, test refs, evidence, and status. See the validator's fixture for the minimal machine-checked shape; absent values stay `UNKNOWN`.
- Run the validator before accepting a proposal and again before owner-approved commitment. Fix structural errors; list warnings and blockers. If a relation cannot be checked from certified data, report it unresolved instead of passing it. The validator performs bounded deterministic checks, not semantic judgment or scheduling/estimation/priority optimization.
- Treat all owner priorities, approvals, and commitments as authority boundaries. Ask for missing planning inputs only when they prevent a credible commitment; do useful proposal and gap analysis first.

## Example calls

`$shahab-planner` followed by “برنامهٔ اولیهٔ توسعهٔ هفتگی شهاب را پیشنهاد بده.”

`$shahab-planner` followed by “اولویت Computer Use را افزایش بده و اثرش را روی برنامه بررسی کن؛ هنوز چیزی را commit نکن.”

`$shahab-planner` followed by “برنامهٔ هفتهٔ سوم را همراه معیارهای پذیرش و موانع نمایش بده.”

`$shahab-planner` followed by “اعتبار برنامهٔ فعلی را بررسی کن.”

`$shahab-planner` followed by “توضیح بده چرا این Deliverable در هفتهٔ هشتم قرار گرفته و آن را با نسخهٔ قبلی مقایسه کن.”
