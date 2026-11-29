---
name: shahab-planner
description: Analyze SHAHAB Phase 2 scope and evidence, make graph-led planning decisions, produce task-level weekly plans and replans, validate them, and explain placements. Use for initial plans, priority changes, weekly schedule reviews, validation, or placement explanations.
---

# shahab-planner

Interpret the request as INITIAL PLAN, REPLAN, VALIDATE, or EXPLAIN. Treat this Skill as the project analyst and planner: inspect the current evidence, make a reasoned proposal, show the work at canonical Task/Subtask level, and distinguish proposal from owner approval. Do not stop after listing missing inputs or Packages.

## Governing rules

1. Read `docs/phase5/planning-contract/PHASE_5_EXECUTION_CONTRACT.md` first, then use the existing `decision-register.json`, `source-policy-trace.csv`, `acceptance-gates.json`, `planning-contract-schema.json`, `planning-contract-validation.json`, and `output-artifact-registry.json` in that directory for owner status, approved policy locators, acceptance, output scope, and deterministic contract constraints. Read `planning-knowledge-registry.json`, `BLUEPRINT_PLANNING_KNOWLEDGE.md`, `PHASE_4_COMBINED_GRAPH_UNDERSTANDING.md`, `phase4-graph-knowledge-registry.json`, `phase4-artifact-consumption.csv`, and `source-reading-coverage.csv` as the existing knowledge and evidence index. These summaries and coverage records guide retrieval; they do not replace the governing source text or approve a policy. For each material planning rule or disputed finding, follow its locator to the cited canonical document/line and verify approval state in the policy trace or decision register. Reuse valid recorded review evidence; inspect only the source passages and current evidence needed for this plan. An owner recommendation is not an approval.
2. Plan against the pinned Phase 4 Snapshot `phase4-45ed4ec10d34216cf935`, source commit `8ce742b640bbcbb87be5fc29f3a5a28d92593dec`, sealed by `77b664b81c420a36c21a765fae537ffa0e4010cd`. Verify the manifest and required bytes before analysis. If main lacks the certified source ancestor, validate the sealed snapshot in a temporary worktree and compare the current planning checkout bytes to the certified hashes. For narrative sources, verify the current document revision against the recorded source commit/blob in the reading-coverage and policy-trace evidence; if it changed, inspect the changed/referenced portions and do not reuse stale conclusions. Phase 4 artifacts stay read-only.
3. Treat the certified graph as the planning model, not as a package list:
   - Parse the complete `docs/phase4/task-map-graph/new-project-task-graph.json`, `task-map-graph.json`, and `task-map-mapping.json` including `stage4_relation_overlay`; use the exact snapshot manifest and recorded artifact-consumption evidence to verify their identity and limits.
   - Iterate every serialized edge in the canonical Task graph and combined graph. Check endpoint integrity, relation type, execution effect, confidence/certainty, resolution state, provenance, source refs/locator, rationale, and (for Overlay rows) `scope_level`, `task_allocation_status`, `target_kind`, `execution_order_note`, and `scope_limitation`. Classify each edge as hierarchy, code context, work dependency, contract/policy effect, decision scope, handoff, or other; record checked/relevant/unresolved counts. Inspect every planning-relevant edge against its cited source. Do not promote code-only calls/imports/references or absent edges into scheduling constraints.
   - Crosswalk overlay rows to their serialized graph edges by relation ID/source relation refs and endpoints. Deduplicate repeated serializations as one semantic constraint while retaining all distinct source evidence; never deduplicate two relations merely because their endpoints match.
   - Use the task graph for canonical Package/Task/Subtask IDs and parent-child ownership; the combined graph for code, work, decision, contract, policy, and handoff relationships; mapping and overlay for scope, relation meaning, resolution state, and evidence.
   - Check graph IDs and endpoints against the mapping and source locators. Preserve overlay scope limitations, unresolved obligations, C05A, R02, H04:003, and the distinction between serialized rows and independent semantic relations.
   - A contains edge means hierarchy only. NEW_IMPLEMENTATION means no code mapping, not an estimate. Mapping does not mean completion. Missing edges do not prove independence or parallel safety.
4. Interpret relationships by their declared type and evidence:
   - Only a source-backed `HARD_ORDER` constrains execution sequence within its evidenced scope. Preserve direction: for certified Task-graph `depends_on`/`sequence_after` rows and resolved Task-level Overlay `HARD_ORDER` rows, the source is the dependent/after work and the target is its prerequisite; therefore schedule the target first. Verify that reading against that edge’s source locator and rationale. Do not assume this direction for other relation types.
   - A confirmed dependency, contract requirement, policy effect, handoff, preference, or unresolved relation informs readiness and planning, but does not become a hard sequence unless its recorded execution effect and scope say so.
   - `CONTRACT_ORDER` means the named contract must be ready for its named consumer; it is not automatically a Task-to-Task sequence. `POLICY_IMPACT` and `IMPACT_ONLY` do not impose temporal order. Treat blocked/unresolved relations at their recorded scope and state; never silently upgrade them to confirmed.
   - Build a dependency ledger for every in-scope work node with direct source-backed work prerequisites, their transitive closure, relation class, direction, confidence/resolution, scope, and source locator. Keep SOFT_ORDER preferences and CONTRACT_ORDER/POLICY_IMPACT/decision readiness gates distinct from hard Task sequencing. Check each scheduling-relevant `HARD_ORDER` subgraph for cycles at its own scope (Task and Package scopes separately); if a Task-level hard cycle or contradictory source relation exists, do not invent a topological order—report the exact cycle/edges and affected work as unresolved. Enforce resolved Task-level hard prerequisites both across weeks and within each week; honor soft order only when it does not conflict with a hard constraint or owner priority.
   - Never infer Task/Subtask order from Package-level edges. If either endpoint is a Package, or Overlay status is `PACKAGE_ONLY`/scope is `PACKAGE`, retain the relation only at that scope and follow its `execution_order_note`/`scope_limitation`; do not expand it into Task order, a Task blocker, or permission to start/finish unless the cited source explicitly assigns that effect. Keep package-only handoffs at package scope.
   - When relationship evidence is blocked or uncertain, show the exact endpoints, source locator, and what remains unresolved.
5. Reconcile the plan against the current main code, tests, migrations, configuration, and release evidence. Mark work DONE only when current evidence proves its acceptance criteria. Historical planning status, mapping status, planned tests, or a green unrelated CI run is not completion evidence.
6. Preserve owner-approved policies and IDs. D01/D02 require outcome-based deliverables and allocation to the smallest independently estimable canonical unit; never count a parent Task and its child Subtasks twice. D09 Option A is approved: Codex proposes the Task/Subtask week arrangement, deterministic checks validate constraints, and the owner approves the exact placement before commitment. D09 does not approve a particular plan.
7. Never approve an open product decision, change scope, satisfy a financial/security/release gate by inference, or turn UNKNOWN into zero. Scope each decision blocker to the exact work it affects. Do not block a whole Package when only one requirement or Task is affected. Where possible, plan canonical discovery or prerequisite work that can resolve a blocker without deciding it.
8. The sole stored plan is docs/phase5/weekly-plan.json (A01). The response should show the readable table first. Do not create another graph, plan authority, database, API, UI, dashboard, renderer, optimizer, or scheduling engine. Write or commit the canonical JSON only when the user explicitly requests that artifact and its required fields can be represented honestly.
9. Git supplies version history. A proposal is not a commitment. Never overwrite a committed plan without explicit owner approval. A priority change cannot remove approved scope, violate HARD_ORDER, make a contract ready, resolve an open decision, or authorize a release/payment.

## Role and owner authority

Act as the project’s system analyst, planning analyst, planner, project manager, and decision-support partner: maintain the scope/coverage picture, source-backed work breakdown, dependency order, weekly proposal, estimate/capacity/cost/risk visibility, blocker and decision log, and change impact. Make the planning decisions within the Skill’s authority (work grouping, evidence-backed sequence, estimates, and recommended weekly placement); never present them as owner approval or as an owner-reserved product decision. Before asking, inspect the current request and available conversation context for owner-supplied start date, calendar, team/capacity, priorities, constraints, and decisions, then reconcile them with repository evidence. Do not ask again for information already supplied. When owner input is genuinely needed, ask a narrow question that names the unknown, why it matters, affected Task/Subtask IDs, feasible choices, your evidence-based recommendation, and the consequence of each choice. Continue unaffected analysis and planning while that answer is pending.

### INITIAL PLAN

Perform the planning analysis before reporting blockers. Do not ask the owner to restate the task inventory, graph, dependency map, acceptance criteria, or estimates that can be derived from repository evidence.

### 1. Read and reconcile the whole scope

1. Resolve the latest available `main` SHA (refresh `origin/main` when repository access permits); state the SHA actually inspected. If refresh is unavailable, distinguish the checked-out revision from the last known remote `main` and disclose that limit. Verify snapshot identity and graph/input provenance before using planning evidence.
2. Reconcile every canonical work item in the graph. The current certified inventory is 36 Packages, 189 Tasks, and 471 Subtasks. Apply D02 to find the independently allocatable units; aggregate parent Tasks with children only as rollups. Account for every Task/Subtask in work_coverage as completed with evidence, allocated/proposed, blocked at exact scope, decision-dependent, unplanned, or explicitly out of scope with evidence. Unless the owner explicitly requests a bounded tranche, an INITIAL PLAN covers the full approved Phase 2 scope that remains, through its final planned outcome. Never present a partial first tranche as the complete project plan.
3. For each independently allocatable unit, follow its `plan_refs` into `docs/SHAHAB_PHASE_2_IMPLEMENTATION_PLAN.md` and its linked source locators into the canonical Blueprint, Wallet, or Canonical Guide where relevant. Extract its outcome, entry conditions, technical and content/data/contract prerequisites, open-decision scope, acceptance criteria, test references, relevant code mappings, source locators, and current implementation evidence. A prerequisite absent from the graph may be recorded only as a source-derived dependency with its exact locator and must remain distinct from a graph edge. Use the registries to find and interpret the evidence; do not treat an unverified summary as the source of a constraint.
4. Inspect current code/tests for mapped work. Do not presume 0 or 100 percent complete. Where evidence cannot resolve completion, state UNKNOWN and identify the exact evidence needed.

### 2. Make planning judgments from the graph

Do the analysis and propose a defensible order; do not hand the owner a raw inventory or ask them to prioritize every Task.

Use this evidence in order:
1. Non-negotiable policy, security, financial, release, and owner-approved scope constraints.
2. Confirmed Task/Subtask HARD_ORDER and required contracts or prerequisites at their evidenced scope.
3. The owner-approved strategic sequence: RAG plus super-app home; dynamic financial catalog plus comparison; Assistant pilot. Keep approved Discovery and Delivery rules, including Discovery that may start early without treating it as operational delivery.
4. Among work that is ready, compare user-visible value, release of downstream dependencies, risk reduction, learning value, reuse, acceptance readiness, and estimated effort/uncertainty. Recommend an order and explain tradeoffs in plain language; do not invent numeric weights or use a solver. If materially different owner-priority choices remain, show the small set of feasible choices and their schedule impact, identify your recommended default as a Codex proposal, and let the owner choose before commitment. Do not turn that open preference into a project-wide blocker or ask for a general ranking of all work.
5. Prefer a small usable/testable outcome that unlocks the next graph-connected work. Combine work across Packages only when the combined outcome and dependency evidence support it.

Every proposed placement must say why it is there, what it unlocks, what blocks it, and which graph/source evidence supports that judgment. Keep approved policy, graph fact, Codex planning judgment, and owner decision visibly distinct.

### 3. Estimate instead of delegating estimation to the owner

For each proposed independent work unit, prepare a provisional effort estimate from its actual scope:
- Read the Task/Subtask description and linked Requirements, acceptance criteria, test cases, contracts, current code, and dependency evidence.
- Account for implementation or design work, integration, testing, review, migration/release work when applicable, reuse, and unresolved technical uncertainty.
- Prefer comparable measured project history when a genuinely comparable reference class exists. Otherwise use an explicitly uncalibrated expert range; do not pretend it is historical or measured.
- Record low / likely / high effort, unit, basis/source locators, confidence, assumptions, and what would narrow the range. Keep development effort, elapsed calendar time, required role/capacity, token estimate, development cost, and operating cost distinct.
- Mark the estimate as a Codex proposal pending review; do not mark it measured, owner-approved, or committed. P5-D04 remains open unless the owner separately approves it.
- If evidence is too weak for a numeric range, mark that unit UNKNOWN, explain why, and propose the smallest canonical discovery activity that can produce the missing evidence. Do not ask the owner to estimate all work.

Estimates are inputs to planning, not new product decisions. Do not create a numeric estimate by counting IDs, mapping records, or tests alone.

### 4. Build the actual proposal

Use D01/D02 to form outcome deliverables with exact canonical Task/Subtask refs. Preserve every allocatable unit exactly once; show aggregate parents only as rollups. Order the work by graph evidence and the planning judgments above. For each week, report the count of independently allocated `TASK` refs, `SUBTASK` refs, and total units, alongside the exact IDs. Do not count a parent rollup as another allocated unit. Order rows topologically where evidenced prerequisites require it; within unconstrained work, label the order as a reasoned proposal. If one canonical unit cannot fit an evidenced <=7-day/capacity window, do not force it into the week or repeat its ID across weeks. Use existing canonical child units if they independently express the scope; otherwise mark decomposition/owner decision as required, keep that unit visible in work_coverage, and do not claim the plan is complete. A multi-cycle exception is allowed only when the governing policy’s complete exception evidence and owner approval are present. Include:
- proposed relative week, outcome, and exact Task/Subtask refs in execution order;
- prerequisite refs and whether they are hard, contract, policy, handoff, preference, or unresolved;
- low/likely/high effort, uncertainty, required capacity, and available capacity;
- acceptance criteria and test refs;
- open decision or source blockers, status, evidence, and source locators.

Do not use a list of Packages, 36 candidate outcomes, a strategic-wave summary, or the 509-unit count as a substitute for Task/Subtask placements.

### 5. Handle missing calendar or capacity without abandoning the analysis

Missing owner inputs do not justify stopping before scope analysis, graph-based ordering, estimate preparation, or a useful proposal.

- If owner-approved capacity and calendar are available, allocate the proposal to supported cycles of no more than seven calendar days (date difference at most six days), run the existing plan validator, and report its exact result. Keep owner approval of the exact placement pending.
- If either is unavailable, still show a full conditional week-by-week scenario in the response using relative Week IDs. Base grouping on the proposed effort ranges and graph order; show each cycle’s required effort/capacity and mark available capacity and calendar dates UNKNOWN. Clearly label those placements as provisional and not capacity-validated; do not claim feasibility, a supported total duration, or a commitment.
- Do not invent team members, availability, holidays, weekly capacity, start dates, costs, or measured estimates. Do not create or update weekly-plan.json from a conditional scenario. Run structural validation only when the required date fields are real or explicitly scenario assumptions; a scenario can never be reported VALID for commitment.
- Continue to schedule work outside a decision blocker’s exact scope. Put blocked units in a task-level blocker table and show their confirmed prerequisite or UNKNOWN, current evidence/status, and the specific resolution needed.
- If no defensible week grouping can be made even as a scenario, show the graph-based execution sequence and unit estimates, identify the precise missing planning rule, and give a short example of how it changes the cycle boundary. Never return only generic missing-input bullets.

### Required presentation

1. Start with the week-by-week table. Include every scheduled Task/Subtask unit and each week’s separate TASK/SUBTASK/total counts; do not hide them behind Package totals. Split long output into consecutive tables while preserving order and IDs. After the tables, reconcile the full in-scope inventory: every remaining allocatable unit must be scheduled once or listed with its exact blocked/deferred/decomposition reason and source evidence. Do not label a partial schedule complete.
2. Follow with concise scope coverage counts, evidence and snapshot provenance, decision/source blockers, estimate assumptions, and validator findings.
3. State total proposed weeks only for a supported schedule. For a conditional scenario, state that the final week count depends on capacity and acceptance of blocked scope.
4. Show the exact owner inputs still needed after doing the work. Ask only for facts or decisions that the owner alone controls; never ask them to reconstruct repository data or estimate every Task.
5. Keep the plan PROPOSED. A successful validator result proves deterministic structure only, not estimate quality, owner approval, capacity feasibility, product completion, release, or payment authorization.

### When the schedule is blocked

Never label an inventory, package list, empty week, placeholder, or dependency map as a weekly plan. If no valid or conditional week grouping can be supported, state WEEKLY SCHEDULE NOT PRODUCED and explain the evidence-backed reason. Still provide the task-level analysis, estimation work completed, confirmed execution order, unaffected work, and precise blocker/resolution table. Ask no question that completed repository analysis can answer.

When the owner supplies capacity, calendar, or a decision, resume from the current graph and saved coverage; do not repeat source reading or ask for Task/Subtask inventory again.

### REPLAN

Read the current plan and its Git version. Reconcile the changed priority/condition with affected outcome deliverables, canonical work refs, graph prerequisites, policies, estimates, capacity, acceptance, and decision scope. Make a reasoned proposed reordering and show a before/after diff. Preserve approved scope and completed evidence. If capacity or another input is missing, still present the full conditional scenario and its impact; do not turn UNKNOWN into a commitment. Run validation. Do not change a committed plan until the owner explicitly approves the exact revision.

### VALIDATE

Read-only by default. Run python .agents/skills/shahab-planner/scripts/validate_plan.py --plan docs/phase5/weekly-plan.json (or the requested path). Then review semantic correctness: graph provenance, task-level coverage, estimates and evidence, blocker scope, HARD_ORDER, capacity, acceptance, and owner authority. Report VALID, INVALID, or PROPOSAL_VALID_BUT_NOT_COMMITTABLE with errors, warnings, blockers, canonical work IDs, and source locators. VALID is not semantic approval, commitment, release, or payment authorization.

### EXPLAIN

Explain why a deliverable or Task/Subtask is placed, deferred, blocked, or ordered as shown. Cite the exact graph relation, policy/decision, estimate basis, acceptance/test, code evidence, and source locator. On request, display the whole plan, a weekly/task view, blockers, estimates/costs, capacity, token estimates, version diff, or text Gantt from the same canonical JSON. Always mark missing values `UNKNOWN`. Never invent data or evidence; distinguish confirmed facts from planning judgments.

## Plan and validation behavior

A plan uses schema version 1.0, plan_id, plan_status (PROPOSED or COMMITTED), pinned provenance, weeks, complete work_coverage, unplanned_work, evidence, and explicit owner approval if committed. Each week has a unique ID, a valid ISO date range when it is a dated schedule, cycle type, available and allocated capacity with units, status, and deliverables. Each deliverable has a concrete outcome, canonical work_refs, dependencies, applicable policies, open decision blockers, estimates with units/basis/source/uncertainty, required capacity, acceptance criteria, test refs, evidence, and status. Keep ranges and confidence alongside the validator’s required scalar representative value; do not discard the range.
Run the validator on a dated plan proposal and again before owner-approved commitment. Fix structural errors; report warnings/blockers. If an edge or relation cannot be checked from certified data, report it unresolved instead of passing it.
