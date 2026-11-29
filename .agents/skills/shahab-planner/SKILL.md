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

Read the current project and contract evidence; reconcile canonical Task/Subtask scope as assigned, completed with evidence, blocked, decision-dependent, future/unplanned, or explicitly out of scope with evidence. Before creating any week, run the scheduling-readiness gate below. If it passes, produce an actual week-by-week, Task/Subtask-level plan. If it fails, do not manufacture an empty week, a guessed week count, or a package-level roll-up and label it a plan. Return the blocker report specified below, then ask only for owner inputs that can unblock the requested schedule. Never infer that a user’s request to make a plan approves an open planning decision.

#### Scheduling-readiness gate

An actual weekly allocation is allowed only when all of the following are evidenced for the work being placed:

1. `P5-D09` is APPROVED with Option A (`manual owner-approved`). Build a proposed task/week arrangement from evidenced inputs, run the existing validator, and leave approval of the exact arrangement to the owner before commitment. Do not build or use a heuristic scheduler, constraint solver, or separate scheduling engine.
2. The work unit has a valid estimate with unit, range or value, basis/source, and uncertainty; UNKNOWN is not zero and a `NEW_IMPLEMENTATION` mapping is not an estimate.
3. Available team capacity and the calendar for the proposed cycle are supplied or approved by the owner; do not invent people, hours, holidays, or a start date.
4. Required contracts, dependencies, hard-order constraints, acceptance evidence, decision blockers, and release gates are checked for that exact work unit.

If any item is missing, do not assign any work to a week and do not emit an `UNSCHEDULED-PLACEHOLDER` week. Do not create or update `weekly-plan.json` unless the owner explicitly asked for the file and the scheduling-readiness gate passes. A validator result with zero structural errors is not a substitute for this gate.

#### Required output when scheduling is ready

- Begin with a human-readable week-by-week table; each work row must identify the outcome deliverable and its exact canonical `TASK:` or `SUBTASK:` references, in execution order, with prerequisite links, effort, capacity, acceptance, status, and evidence. A deliverable may combine nodes across packages, but every allocated node must remain visible.
- Do not substitute a list of the 36 Packages, package-level candidate outcomes, strategic waves, the 509-unit roll-up, or a large JSON dump for the task/week schedule. Package summaries may appear only as a short scope note after the week tables.
- State the total number of proposed weeks only when every included week has real, validated work and a supported calendar range. Never count an empty placeholder as a week. `P5-D09` approval is approval of the scheduling method, not approval of a specific plan.
- Show the schedule first in readable tables; link or summarize the JSON after that. Do not make the owner parse JSON to find weekly Task assignments.

#### Required output when scheduling is blocked

- State plainly: `WEEKLY SCHEDULE NOT PRODUCED` and give the exact reason; never describe a package inventory, empty-week JSON, or proposal placeholder as the requested plan.
- Give a compact owner-action table: blocker ID, exact unresolved decision/input, affected work scope, evidence/source locator, and the specific answer/data needed to continue. For this project, check the current status and scope of `P5-D09`; do not call it open or closed from memory.
- Show task-level information for affected work, not only package totals: canonical Task/Subtask ID, work outcome, confirmed prerequisite or `UNKNOWN`, current evidence/status, and the missing scheduling input. Keep unrelated unaffected scope summarized.
- Separate work that can be ordered by certified HARD_ORDER from work whose order is unknown; never turn graph containment or missing edges into sequence or parallel permission.
- Ask the owner only for decision/data inputs needed to unblock a credible schedule. Do not ask them to re-approve decisions already recorded as approved. Do not create an empty plan file, PR, or commit while the schedule is blocked.
- After the readiness gate passes, keep the plan `PROPOSED`; only the owner may approve the exact weekly placement and authorize commitment. Never infer that approval from D09, a priority request, or a successful validator run.

When the owner later supplies the missing approval and operational inputs, resume from the existing source/coverage evidence and build the task-week plan; do not repeat completed source study.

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
