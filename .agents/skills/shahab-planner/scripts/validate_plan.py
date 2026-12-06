#!/usr/bin/env python3
"""Deterministic, bounded checks for a SHAHAB weekly-plan JSON document."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import subprocess
import sys
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SNAPSHOT_ID = "phase4-45ed4ec10d34216cf935"
SOURCE_COMMIT = "8ce742b640bbcbb87be5fc29f3a5a28d92593dec"
SNAPSHOT_COMMIT = "77b664b81c420a36c21a765fae537ffa0e4010cd"
MANIFEST = "docs/phase4/task-map-graph/phase4-certified-snapshot.json"
TASK_GRAPH = "docs/phase4/task-map-graph/new-project-task-graph.json"
MAPPING = "docs/phase4/task-map-graph/task-map-mapping.json"
DECISIONS = "docs/phase5/planning-contract/decision-register.json"


@dataclass
class Findings:
    errors: list[dict[str, str]] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)
    blockers: list[dict[str, str]] = field(default_factory=list)

    def add(self, bucket: str, code: str, message: str, locator: str = "") -> None:
        getattr(self, bucket).append({"code": code, "message": message, "locator": locator})


@dataclass
class ReferenceIndex:
    work: dict[str, dict[str, Any]]
    parent: dict[str, str]
    package: dict[str, str]
    hard_order: list[dict[str, Any]]
    uncertain_relations: list[dict[str, Any]]
    decisions: dict[str, str]
    work_blockers: dict[str, list[dict[str, Any]]]
    policy_ids: set[str]
    snapshot_id: str = SNAPSHOT_ID
    source_commit: str = SOURCE_COMMIT


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout


def load_reference_index(root: Path, verify_bytes: bool = True) -> ReferenceIndex:
    """Load only the certified task hierarchy, overlay and decision state."""
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("snapshot_id") != SNAPSHOT_ID or manifest.get("certified_source_commit") != SOURCE_COMMIT:
        raise ValueError("Phase 4 manifest identity does not match the approved snapshot")
    if verify_bytes and _git(root, "show", f"{SNAPSHOT_COMMIT}:{MANIFEST}") != (root / MANIFEST).read_bytes():
        raise ValueError("Phase 4 manifest differs from the certified snapshot revision")
    records = {r["path"]: r for group in ("primary_inputs", "reference_inputs") for r in manifest[group]}
    # The graph and mapping are snapshot inputs. The Phase 5 decision register is
    # a later, owner-maintained contract file and is intentionally not in that manifest.
    paths = (TASK_GRAPH, MAPPING)
    if verify_bytes:
        for path in paths:
            record = records.get(path)
            if not record:
                raise ValueError(f"{path}: missing from the pinned manifest")
            certified = _git(root, "show", f"{SOURCE_COMMIT}:{path}")
            current = (root / path).read_bytes()
            import hashlib
            if current != certified or hashlib.sha256(current).hexdigest() != record["sha256"] or len(current) != record["size_bytes"]:
                raise ValueError(f"{path}: current bytes do not match the certified snapshot")
    graph = json.loads((root / TASK_GRAPH).read_text(encoding="utf-8"))
    mapping = json.loads((root / MAPPING).read_text(encoding="utf-8"))
    decisions = json.loads((root / DECISIONS).read_text(encoding="utf-8"))
    nodes = graph.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError("certified task graph has no node list")
    all_nodes = {n.get("id"): n for n in nodes if isinstance(n, dict) and isinstance(n.get("id"), str)}
    work = {k: n for k, n in all_nodes.items() if n.get("node_type") in {"TASK", "SUBTASK"}}
    mapped_work = {ref for row in mapping.get("mappings", []) if isinstance(row, dict)
                   for ref in (row.get("task_ref"), row.get("subtask_ref")) if isinstance(ref, str)}
    if mapped_work != set(work):
        raise ValueError(f"task graph/mapping ID integrity mismatch: graph={len(work)}, mapping={len(mapped_work)}")
    parent = {k: n["parent_id"] for k, n in work.items() if isinstance(n.get("parent_id"), str)}
    package: dict[str, str] = {}
    for work_id, node in work.items():
        ancestor = node.get("parent_id")
        if node.get("node_type") == "TASK" and ancestor in all_nodes and all_nodes[ancestor].get("node_type") == "PACKAGE":
            package[work_id] = ancestor
        elif node.get("node_type") == "SUBTASK" and ancestor in all_nodes:
            task_parent = all_nodes[ancestor].get("parent_id")
            if task_parent in all_nodes and all_nodes[task_parent].get("node_type") == "PACKAGE":
                package[work_id] = task_parent
    rels = mapping.get("stage4_relation_overlay", {}).get("relations", [])
    hard_order = [r for r in rels if isinstance(r, dict) and r.get("execution_effect") == "HARD_ORDER"]
    uncertain_relations = [r for r in rels if isinstance(r, dict) and r.get("execution_effect") == "UNRESOLVED_SOURCE_GAP"]
    decision_rows = decisions.get("decisions", [])
    decision_states = {d.get("decision_id"): d.get("status") for d in decision_rows if isinstance(d, dict)}
    trace_path=root/"docs/phase5/planning-contract/source-policy-trace.csv"
    with trace_path.open(encoding="utf-8-sig",newline="") as stream:
        policy_ids={row.get("Rule ID","") for row in csv.DictReader(stream) if row.get("Rule ID")}
    policy_ids.update(x.get("decision_id") for x in decisions.get("approved_policy_baseline",[]) if isinstance(x,dict) and x.get("decision_id"))
    blockers: dict[str, list[dict[str, Any]]] = {}
    for row in mapping.get("open_decision_references", []):
        if not isinstance(row, dict) or row.get("mapping_status") != "BLOCKED":
            continue
        for work_id in (row.get("task_refs", []) or []) + (row.get("package_refs", []) or []):
            blockers.setdefault(work_id, []).append(row)
    for package_id, rows in list(blockers.items()):
        if package_id.startswith("PACKAGE:"):
            for work_id, parent_package in package.items():
                if parent_package == package_id:
                    blockers.setdefault(work_id, []).extend(rows)
    return ReferenceIndex(work, parent, package, hard_order, uncertain_relations, decision_states, blockers, policy_ids)


def _unknown(value: Any) -> bool:
    return isinstance(value, str) and value.strip().upper() == "UNKNOWN"


def _valid_measurement(value: Any) -> bool:
    if _unknown(value):
        return True
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _measure(obj: Any, path: str, findings: Findings, mode: str, required: bool = True) -> tuple[Any, str | None]:
    if not isinstance(obj, dict):
        bucket = "errors" if mode == "COMMITTED" else "blockers"
        findings.add(bucket, "MEASURE_MISSING", f"{path} must be an object with value/unit/source/basis")
        return None, None
    value, unit = obj.get("value"), obj.get("unit")
    if value is None or unit is None or not isinstance(unit, str) or not unit.strip():
        bucket = "errors" if mode == "COMMITTED" else "blockers"
        findings.add(bucket, "MEASURE_FIELDS", f"{path} requires value and non-empty unit")
        return value, unit if isinstance(unit, str) else None
    if not _valid_measurement(value):
        findings.add("errors", "MEASURE_VALUE", f"{path}.value must be a non-negative number or UNKNOWN")
    if not isinstance(obj.get("source"), str) or not obj["source"].strip():
        bucket = "errors" if mode == "COMMITTED" else "blockers"
        findings.add(bucket, "MEASURE_SOURCE", f"{path} requires a source or explicit UNKNOWN reason")
    if not isinstance(obj.get("basis"), str) or not obj["basis"].strip():
        bucket = "errors" if mode == "COMMITTED" else "blockers"
        findings.add(bucket, "MEASURE_BASIS", f"{path} requires its estimation basis or explicit UNKNOWN reason")
    if _unknown(value):
        findings.add("blockers", "UNKNOWN_MEASURE", f"{path} is UNKNOWN; it cannot support commitment")
    return value, unit


def validate_plan(plan: Any, refs: ReferenceIndex) -> Findings:
    f = Findings()
    if not isinstance(plan, dict):
        f.add("errors", "ROOT_TYPE", "plan root must be a JSON object")
        return f
    mode = plan.get("plan_status")
    if not isinstance(mode, str) or mode not in {"PROPOSED", "COMMITTED"}:
        f.add("errors", "PLAN_STATUS", "plan_status must be PROPOSED or COMMITTED")
        mode = "PROPOSED"
    if plan.get("schema_version") != "1.0":
        f.add("errors", "SCHEMA_VERSION", "schema_version must be 1.0")
    for key in ("plan_id", "provenance", "weeks", "work_coverage", "unplanned_work", "evidence"):
        if key not in plan:
            f.add("errors", "REQUIRED_FIELD", f"missing required plan field: {key}")
    provenance = plan.get("provenance")
    if not isinstance(provenance, dict) or provenance.get("snapshot_id") != refs.snapshot_id or provenance.get("source_commit") != refs.source_commit:
        f.add("errors", "PROVENANCE", "plan provenance must pin the approved Snapshot and source commit")
    if mode == "COMMITTED":
        approval = plan.get("owner_approval")
        if not isinstance(approval, dict) or approval.get("status") != "APPROVED" or not isinstance(approval.get("evidence"), str) or not approval["evidence"].strip():
            f.add("errors", "OWNER_APPROVAL", "a committed plan requires explicit owner approval evidence")

    weeks = plan.get("weeks")
    if not isinstance(weeks, list) or not weeks:
        f.add("errors", "WEEKS", "weeks must be a non-empty list")
        weeks = []
    week_by_id: dict[str, int] = {}
    allocation: dict[str, tuple[int, str]] = {}
    deliverables: dict[str, tuple[int, int, dict[str, Any]]] = {}
    package_positions: dict[str, list[tuple[int, int]]] = {}
    work_positions: dict[str, list[tuple[int, int]]] = {}
    for wi, week in enumerate(weeks):
        if not isinstance(week, dict):
            f.add("errors", "WEEK_TYPE", f"weeks[{wi}] must be an object")
            continue
        wid = week.get("week_id")
        if not isinstance(week.get("cycle_type"), str) or not week.get("cycle_type", "").strip():
            f.add("errors", "CYCLE_TYPE", f"weeks[{wi}] requires a cycle_type")
        if not isinstance(wid, str) or not wid.strip():
            f.add("errors", "WEEK_ID", f"weeks[{wi}] has no week_id")
        elif wid in week_by_id:
            f.add("errors", "DUP_WEEK_ID", f"duplicate week_id {wid}")
        else:
            week_by_id[wid] = wi
        try:
            start = dt.date.fromisoformat(week.get("start_date", ""))
            end = dt.date.fromisoformat(week.get("end_date", ""))
            if end < start or (end - start).days > 6:
                f.add("errors", "WEEK_RANGE", f"{wid}: week must be a valid cycle of at most 7 calendar days")
        except (TypeError, ValueError):
            f.add("errors", "WEEK_DATE", f"{wid or wi}: start_date and end_date must be ISO dates")
        available, available_unit = _measure(week.get("capacity_available"), f"{wid}.capacity_available", f, mode)
        if not isinstance(week.get("deliverables"), list):
            f.add("errors", "DELIVERABLES", f"{wid}: deliverables must be a list")
            continue
        allocated_total = 0.0
        reported_allocated, reported_allocated_unit = _measure(week.get("capacity_allocated"), f"{wid}.capacity_allocated", f, mode)
        allocation_unit: str | None = None
        effort_unit: str | None = None
        has_unknown_capacity = _unknown(available)
        for di, d in enumerate(week["deliverables"]):
            if not isinstance(d, dict):
                f.add("errors", "DELIVERABLE_TYPE", f"{wid}.deliverables[{di}] must be an object")
                continue
            did = d.get("deliverable_id")
            if not isinstance(did, str) or not did.strip():
                f.add("errors", "DELIVERABLE_ID", f"{wid}.deliverables[{di}] requires deliverable_id")
            elif did in deliverables:
                f.add("errors", "DUP_DELIVERABLE_ID", f"duplicate deliverable_id {did}")
            else:
                deliverables[did] = (wi, di, d)
            if not isinstance(d.get("outcome"), str) or len(d.get("outcome", "").strip()) < 10:
                bucket = "errors" if mode == "COMMITTED" else "blockers"
                f.add(bucket, "OUTCOME", f"{did or wid}: provide a concrete, usable/testable outcome")
            if not isinstance(d.get("status"), str) or d.get("status") not in {"PROPOSED", "COMMITTED", "BLOCKED", "DONE"}:
                f.add("errors", "DELIVERABLE_STATUS", f"{did or wid}: invalid status")
            refs_list = d.get("work_refs")
            if not isinstance(refs_list, list) or not refs_list:
                f.add("errors", "WORK_REFS", f"{did or wid}: work_refs must be a non-empty list")
                refs_list = []
            for work_id in refs_list:
                if not isinstance(work_id, str) or work_id not in refs.work:
                    f.add("errors", "UNKNOWN_WORK_REF", f"{did or wid}: unknown canonical Task/Subtask {work_id!r}")
                    continue
                if work_id in allocation:
                    old_wi, old_did = allocation[work_id]
                    f.add("errors", "DUP_WORK_ALLOCATION", f"{work_id} allocated more than once ({old_did}, {did})")
                else:
                    allocation[work_id] = (wi, did or "")
                parent = refs.parent.get(work_id)
                position = (wi, di)
                work_positions.setdefault(work_id, []).append(position)
                if parent in refs.work:
                    # A Task endpoint is represented by its allocated Subtasks
                    # when D02 makes those the independently allocatable units.
                    work_positions.setdefault(parent, []).append(position)
                if parent in allocation or any(refs.parent.get(other) == work_id for other in allocation):
                    f.add("errors", "PARENT_CHILD_DOUBLE_COUNT", f"{work_id} and its parent/child are both allocated")
                pkg = refs.package.get(work_id)
                if pkg:
                    package_positions.setdefault(pkg, []).append(position)
            for field_name in ("effort", "development_cost", "operating_cost", "token_estimate"):
                value, _ = _measure(d.get("estimates", {}).get(field_name) if isinstance(d.get("estimates"), dict) else None,
                                    f"{did}.{field_name}", f, mode)
                if field_name == "effort":
                    measure = d["estimates"].get(field_name)
                    if isinstance(measure, dict):
                        unit = measure.get("unit")
                        if effort_unit is None:
                            effort_unit = unit
                        elif effort_unit != unit:
                            f.add("errors", "EFFORT_UNIT_MISMATCH", f"{wid}: effort units differ across deliverables")
            required, required_unit = _measure(d.get("required_capacity"), f"{did}.required_capacity", f, mode)
            if _unknown(required):
                has_unknown_capacity = True
            elif isinstance(required, (int, float)) and not isinstance(required, bool):
                if allocation_unit is None:
                    allocation_unit = required_unit
                elif required_unit and allocation_unit != required_unit:
                    f.add("errors", "CAPACITY_UNIT_MISMATCH", f"{wid}: required-capacity units differ across deliverables")
                if available_unit and required_unit and available_unit != required_unit:
                    f.add("errors", "CAPACITY_UNIT_MISMATCH", f"{did}: available and required-capacity units differ")
                allocated_total += float(required)
            if not isinstance(d.get("acceptance_criteria"), list) or not d.get("acceptance_criteria"):
                bucket = "errors" if mode == "COMMITTED" else "blockers"
                f.add(bucket, "ACCEPTANCE", f"{did}: acceptance_criteria must be non-empty")
            for list_field in ("dependencies", "applicable_policies", "open_decision_blockers", "test_refs", "evidence"):
                if not isinstance(d.get(list_field, []), list):
                    f.add("errors", "LIST_FIELD", f"{did}: {list_field} must be a list")
            if mode == "COMMITTED" and not d.get("applicable_policies"):
                f.add("errors", "POLICY_REFS", f"{did}: committed deliverable requires applicable policy references")
            elif mode == "PROPOSED" and not d.get("applicable_policies"):
                f.add("blockers", "POLICY_REFS", f"{did}: applicable policy references are not yet identified")
            for policy_id in d.get("applicable_policies", []) if isinstance(d.get("applicable_policies", []), list) else []:
                if not isinstance(policy_id, str) or (policy_id not in refs.policy_ids and refs.decisions.get(policy_id) != "APPROVED"):
                    f.add("errors", "UNKNOWN_POLICY", f"{did}: {policy_id} is not a known approved policy or decision")
            for decision_id in d.get("open_decision_blockers", []) if isinstance(d.get("open_decision_blockers", []), list) else []:
                if not isinstance(decision_id, str):
                    f.add("errors", "DECISION_REF_TYPE", f"{did}: decision blocker references must be strings")
                elif decision_id in refs.decisions and refs.decisions[decision_id] == "APPROVED":
                    f.add("errors", "STALE_DECISION_BLOCKER", f"{did}: {decision_id} is approved and cannot be listed as open")
                elif decision_id in refs.decisions:
                    bucket = "errors" if mode == "COMMITTED" else "blockers"
                    f.add(bucket, "OPEN_DECISION_BLOCKER", f"{did}: {decision_id} is {refs.decisions[decision_id]} and blocks commitment")
                elif decision_id not in refs.decisions and not any(decision_id == item.get("open_decision_id") for records in refs.work_blockers.values() for item in records):
                    f.add("errors", "UNKNOWN_DECISION", f"{did}: unknown decision {decision_id}")
            for work_id in refs_list:
                for blocker in refs.work_blockers.get(work_id, []):
                    blocker_id = blocker.get("open_decision_id", "UNKNOWN_DECISION")
                    bucket = "errors" if mode == "COMMITTED" else "blockers"
                    f.add(bucket, "CERTIFIED_WORK_BLOCKER", f"{work_id} is blocked by {blocker_id}; package/task scope must not be committed",
                          "; ".join(str(x) for x in blocker.get("source_refs", [])))
            if mode == "COMMITTED" and (not d.get("test_refs") or not d.get("evidence")):
                f.add("errors", "COMMIT_EVIDENCE", f"{did}: committed deliverable needs test_refs and evidence")
            if mode == "COMMITTED" and d.get("status") not in {"COMMITTED", "DONE"}:
                f.add("errors", "COMMIT_STATUS", f"{did}: committed plan contains non-committed deliverable status")
        if isinstance(available, (int, float)) and not isinstance(available, bool):
            if allocated_total > available:
                f.add("errors", "CAPACITY_EXCEEDED", f"{wid}: allocated capacity {allocated_total:g} exceeds available capacity {available:g}")
        elif has_unknown_capacity:
            f.add("blockers", "CAPACITY_UNKNOWN", f"{wid}: capacity cannot be checked while a required value is UNKNOWN")
        if isinstance(reported_allocated, (int,float)) and not isinstance(reported_allocated,bool):
            if reported_allocated_unit != allocation_unit:
                f.add("errors", "ALLOCATED_CAPACITY_UNIT", f"{wid}: reported allocated-capacity unit does not match deliverable capacity units")
            if not has_unknown_capacity and not math.isclose(float(reported_allocated), allocated_total, rel_tol=1e-9, abs_tol=1e-9):
                f.add("errors", "ALLOCATED_CAPACITY_MISMATCH", f"{wid}: reported allocated capacity does not equal deliverable total")
        if not isinstance(week.get("status"), str) or week.get("status") not in {"PROPOSED", "COMMITTED", "DONE"}:
            f.add("errors", "WEEK_STATUS", f"{wid}: invalid week status")
        elif mode == "COMMITTED" and week.get("status") not in {"COMMITTED", "DONE"}:
            f.add("errors", "WEEK_STATUS", f"{wid}: committed plan contains non-committed week")

    for did, (_, _, d) in deliverables.items():
        for dep in d.get("dependencies", []) if isinstance(d.get("dependencies", []), list) else []:
            if not isinstance(dep, str):
                f.add("errors", "DEPENDENCY_REF_TYPE", f"{did}: dependency references must be strings")
            elif dep not in deliverables:
                f.add("errors", "DEPENDENCY_REF", f"{did}: missing deliverable dependency {dep}")
            elif deliverables[dep][:2] >= deliverables[did][:2]:
                f.add("errors", "DEPENDENCY_ORDER", f"{did}: dependency {dep} is scheduled later")
    for edge in refs.hard_order:
        source, target = edge.get("source"), edge.get("target")
        # Certified `depends_on` edges point from the dependent to its
        # prerequisite, so the target must be scheduled before the source.
        if edge.get("relation_type") == "depends_on":
            prerequisite, dependent = target, source
        else:
            prerequisite, dependent = source, target
        prerequisite_positions = package_positions.get(prerequisite, work_positions.get(prerequisite, []))
        dependent_positions = package_positions.get(dependent, work_positions.get(dependent, []))
        if prerequisite_positions and dependent_positions and max(prerequisite_positions) >= min(dependent_positions):
            f.add("errors", "HARD_ORDER", f"{prerequisite} must precede dependent {dependent}", str(edge.get("locator", "")))
    for relation in refs.uncertain_relations:
        endpoints = {relation.get("source"), relation.get("target")}
        if any(pkg in endpoints for pkg in package_positions):
            f.add("blockers", "UNRESOLVED_RELATION", "scheduled work touches an unresolved source relation; do not assume order or parallel safety",
                  str(relation.get("locator", "")))

    coverage = plan.get("work_coverage")
    coverage_index: dict[str, dict[str, Any]] = {}
    if not isinstance(coverage, list):
        f.add("errors", "COVERAGE", "work_coverage must be a list of canonical work items and dispositions")
        coverage = []
    allowed_dispositions = {"ALLOCATED", "COMPLETED", "BLOCKED", "DECISION_DEPENDENT", "UNPLANNED", "OUT_OF_SCOPE"}
    for i, row in enumerate(coverage):
        if not isinstance(row, dict):
            f.add("errors", "COVERAGE_ROW", f"work_coverage[{i}] must be an object")
            continue
        work_id, disposition = row.get("work_ref"), row.get("disposition")
        if not isinstance(work_id, str):
            f.add("errors", "COVERAGE_REF_TYPE", f"work_coverage[{i}].work_ref must be a string")
            continue
        if work_id not in refs.work:
            f.add("errors", "COVERAGE_REF", f"work_coverage contains unknown work_ref {work_id!r}")
        if work_id in coverage_index:
            f.add("errors", "DUP_COVERAGE", f"work_coverage repeats {work_id}")
        coverage_index[work_id] = row
        if not isinstance(disposition, str) or disposition not in allowed_dispositions:
            f.add("errors", "COVERAGE_DISPOSITION", f"{work_id}: invalid work disposition")
        if disposition == "ALLOCATED" and work_id not in allocation:
            f.add("errors", "COVERAGE_ALLOCATION", f"{work_id}: marked allocated but not assigned to a deliverable")
        if disposition == "ALLOCATED" and work_id in allocation and row.get("deliverable_id") != allocation[work_id][1]:
            f.add("errors", "COVERAGE_DELIVERABLE", f"{work_id}: coverage deliverable_id does not match allocation")
        if disposition == "OUT_OF_SCOPE" and not row.get("evidence"):
            f.add("errors", "SCOPE_EVIDENCE", f"{work_id}: out-of-scope requires evidence")
        if disposition == "COMPLETED" and not row.get("evidence"):
            f.add("errors", "COMPLETION_EVIDENCE", f"{work_id}: completion requires evidence")
        if disposition == "DECISION_DEPENDENT":
            refs_list=row.get("open_decision_blockers")
            if not isinstance(refs_list,list) or not refs_list:
                f.add("errors", "DECISION_SCOPE", f"{work_id}: decision-dependent scope requires exact open decision refs")
            else:
                known_graph_ids={item.get("open_decision_id") for group in refs.work_blockers.values() for item in group}
                for decision_id in refs_list:
                    if not isinstance(decision_id,str) or (decision_id not in refs.decisions and decision_id not in known_graph_ids):
                        f.add("errors", "UNKNOWN_DECISION", f"{work_id}: unknown open decision {decision_id}")
    for work_id in allocation:
        row = coverage_index.get(work_id)
        if row and row.get("disposition") != "ALLOCATED":
            f.add("errors", "COVERAGE_CONFLICT", f"{work_id}: allocated work has conflicting coverage disposition")
    if mode == "COMMITTED":
        missing = set(refs.work) - set(coverage_index)
        extra = set(coverage_index) - set(refs.work)
        if missing:
            f.add("errors", "SCOPE_UNACCOUNTED", f"committed plan omits {len(missing)} canonical Task/Subtask items")
        if extra:
            f.add("errors", "SCOPE_UNKNOWN", f"committed plan includes {len(extra)} non-canonical work items")
        for work_id, row in coverage_index.items():
            if row.get("disposition") in {"BLOCKED", "DECISION_DEPENDENT", "UNPLANNED"} and (not isinstance(row.get("reason"),str) or not row.get("reason").strip()):
                f.add("errors", "SCOPE_REASON", f"{work_id}: blocked/unplanned work needs a reason")
    elif set(refs.work) - set(coverage_index):
        f.add("blockers", "SCOPE_INCOMPLETE", f"proposal has {len(set(refs.work)-set(coverage_index))} unaccounted canonical Task/Subtask items")

    unplanned = plan.get("unplanned_work")
    if not isinstance(unplanned, list):
        f.add("errors", "UNPLANNED_TYPE", "unplanned_work must be a list")
        unplanned = []
    unplanned_index: dict[str, dict[str, Any]] = {}
    for row in unplanned:
        if not isinstance(row, dict) or not isinstance(row.get("work_ref"),str) or row.get("work_ref") not in refs.work:
            f.add("errors", "UNPLANNED_REF", "unplanned_work rows require a canonical Task/Subtask work_ref")
            continue
        work_id = row["work_ref"]
        if work_id in unplanned_index:
            f.add("errors", "DUP_UNPLANNED", f"unplanned_work repeats {work_id}")
        unplanned_index[work_id] = row
        if not isinstance(row.get("reason"),str) or not row.get("reason").strip():
            f.add("errors", "UNPLANNED_REASON", f"{work_id}: unplanned/blocked work needs a reason")
    if isinstance(coverage, list):
        for work_id, row in coverage_index.items():
            disposition = row.get("disposition")
            listed = work_id in unplanned_index
            if disposition in {"BLOCKED", "DECISION_DEPENDENT", "UNPLANNED"} and not listed:
                f.add("errors", "UNPLANNED_MISSING", f"{work_id}: disposition requires an unplanned_work record")
            if disposition not in {"BLOCKED", "DECISION_DEPENDENT", "UNPLANNED"} and listed:
                f.add("errors", "UNPLANNED_CONFLICT", f"{work_id}: unplanned_work conflicts with {disposition} coverage")
    if not isinstance(plan.get("evidence"), list):
        f.add("errors", "PLAN_EVIDENCE", "evidence must be a list")
    elif not plan["evidence"]:
        bucket = "errors" if mode == "COMMITTED" else "blockers"
        f.add(bucket, "PLAN_EVIDENCE_EMPTY", "plan-level evidence is required before commitment")
    if mode == "COMMITTED" and (f.blockers or f.warnings):
        f.add("errors", "COMMITTED_BLOCKERS", "committed plan cannot contain unresolved blockers or warnings")
    return f


def result_payload(f: Findings) -> tuple[str, int, dict[str, Any]]:
    if f.errors:
        status, code = "INVALID", 1
    elif f.blockers:
        status, code = "PROPOSAL_VALID_BUT_NOT_COMMITTABLE", 2
    else:
        status, code = "VALID", 0
    return status, code, {"status": status, "errors": f.errors, "warnings": f.warnings, "commitment_blockers": f.blockers}


def _fixture(refs: ReferenceIndex) -> dict[str, Any]:
    task = next((k for k, n in refs.work.items() if n.get("node_type") == "TASK" and k in refs.package
                 and k not in refs.work_blockers and any(refs.parent.get(child) == k for child in refs.work)), None)
    if not task:
        raise ValueError("certified graph has no unblocked Task/Subtask fixture pair")
    return {
        "schema_version": "1.0", "plan_id": "FIXTURE-ONLY", "plan_status": "PROPOSED",
        "provenance": {"snapshot_id": refs.snapshot_id, "source_commit": refs.source_commit},
        "weeks": [{"week_id": "W01", "start_date": "2026-12-01", "end_date": "2026-12-07", "cycle_type": "STANDARD",
                    "capacity_available": {"value": 20, "unit": "person-hour", "basis": "fictional fixture", "source": "TEST FIXTURE"},
                    "capacity_allocated": {"value": 4, "unit": "person-hour", "basis": "sum of fixture deliverable capacity", "source": "TEST FIXTURE"},
                    "status": "PROPOSED", "deliverables": [{"deliverable_id": "DLV-01", "outcome": "A usable and testable result for a defined user need",
                    "work_refs": [task], "dependencies": [], "applicable_policies": ["P5-D01", "P5-D02"], "open_decision_blockers": [],
                    "estimates": {name: {"value": val, "unit": unit, "basis": "fictional fixture", "source": "TEST FIXTURE"}
                                  for name, val, unit in (("effort", 4, "person-hour"), ("development_cost", 0, "IRR"), ("operating_cost", 0, "IRR/month"), ("token_estimate", 100, "token"))},
                    "required_capacity": {"value": 4, "unit": "person-hour", "basis": "fictional fixture", "source": "TEST FIXTURE"},
                    "acceptance_criteria": ["The described user outcome can be tested"], "test_refs": ["FIXTURE-T01"], "evidence": ["FIXTURE ONLY"], "status": "PROPOSED"}]}],
        "work_coverage": [{"work_ref": work_id,
                           "disposition": "ALLOCATED" if work_id == task else "UNPLANNED",
                           **({"deliverable_id": "DLV-01"} if work_id == task else {"reason": "fixture scope accounting only"})}
                          for work_id in refs.work],
        "unplanned_work": [{"work_ref": work_id, "reason": "fixture scope accounting only"} for work_id in refs.work if work_id != task],
        "evidence": ["SYNTHETIC FIXTURE — NOT A SHAHAB PLAN"]}


class ValidatorSelfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.refs = load_reference_index(Path(__file__).resolve().parents[4])
        cls.valid = _fixture(cls.refs)
        cls.task = cls.valid["weeks"][0]["deliverables"][0]["work_refs"][0]

    def check(self, plan: dict[str, Any], expected: str) -> Findings:
        f = validate_plan(plan, self.refs)
        status, _, _ = result_payload(f)
        self.assertEqual(status, expected, f.errors + f.blockers)
        return f

    def test_t01_valid_fixture(self): self.check(json.loads(json.dumps(self.valid)), "VALID")
    def test_t02_bad_structure(self):
        x=json.loads(json.dumps(self.valid)); x.pop("weeks"); self.check(x,"INVALID")
    def test_t03_duplicate_deliverable_id(self):
        x=json.loads(json.dumps(self.valid)); w=x['weeks'][0]['deliverables'][0]; dup=json.loads(json.dumps(w)); x['weeks'][0]['deliverables'].append(dup); self.check(x,"INVALID")
    def test_t04_invalid_work_ref(self):
        x=json.loads(json.dumps(self.valid)); x['weeks'][0]['deliverables'][0]['work_refs']=['TASK:NOT_REAL']; self.check(x,"INVALID")
    def test_t05_duplicate_work_allocation(self):
        x=json.loads(json.dumps(self.valid)); d=x['weeks'][0]['deliverables'][0]; x['weeks'][0]['deliverables'].append({**d,'deliverable_id':'DLV-02'}); self.check(x,"INVALID")
    def test_t06_parent_child_double_count(self):
        child=next((k for k in self.refs.work if self.refs.parent.get(k)==self.task),None)
        if not child: self.skipTest('no certified child for fixture task')
        x=json.loads(json.dumps(self.valid)); d=x['weeks'][0]['deliverables'][0]; d['work_refs'].append(child); self.check(x,'INVALID')
    def test_t07_hard_order_violation(self):
        edge=next((r for r in self.refs.hard_order if r.get('relation_type')=='depends_on' and r.get('source') in self.refs.package.values() and r.get('target') in self.refs.package.values()),None)
        if not edge: self.skipTest('no package-level depends_on HARD_ORDER edge')
        dependent_task=next(k for k,v in self.refs.package.items() if v==edge['source']); prerequisite_task=next(k for k,v in self.refs.package.items() if v==edge['target'])
        dependent=next((k for k in self.refs.work if self.refs.parent.get(k)==dependent_task),dependent_task); prerequisite=next((k for k in self.refs.work if self.refs.parent.get(k)==prerequisite_task),prerequisite_task)
        x=json.loads(json.dumps(self.valid)); w=x['weeks'][0]; d=w['deliverables'][0]; original=d['work_refs'][0]; d['work_refs']=[dependent]; d2=json.loads(json.dumps(d)); d2.update(deliverable_id='DLV-02',work_refs=[prerequisite]); w['deliverables'].insert(0,d2)
        for row in x['work_coverage']:
            if row.get('work_ref') in {original,dependent,prerequisite}:
                row.update(disposition='UNPLANNED',reason='fixture scope')
                row.pop('deliverable_id',None)
        for wid,did in ((prerequisite,'DLV-02'),(dependent,'DLV-01')):
            row=next(r for r in x['work_coverage'] if r.get('work_ref')==wid); row.update(disposition='ALLOCATED',deliverable_id=did); row.pop('reason',None)
        x['unplanned_work'].append({'work_ref':original,'reason':'fixture scope'})
        w['capacity_allocated']['value']=8
        self.check(x,'INVALID')

    def test_t07b_hard_order_prerequisite_first_is_valid(self):
        edge=next((r for r in self.refs.hard_order if r.get('relation_type')=='depends_on' and r.get('source') in self.refs.package.values() and r.get('target') in self.refs.package.values()),None)
        if not edge: self.skipTest('no package-level depends_on HARD_ORDER edge')
        dependent_task=next(k for k,v in self.refs.package.items() if v==edge['source']); prerequisite_task=next(k for k,v in self.refs.package.items() if v==edge['target'])
        dependent=next((k for k in self.refs.work if self.refs.parent.get(k)==dependent_task),dependent_task); prerequisite=next((k for k in self.refs.work if self.refs.parent.get(k)==prerequisite_task),prerequisite_task)
        from dataclasses import replace
        clean_refs=replace(self.refs,work_blockers={}); x=json.loads(json.dumps(_fixture(clean_refs))); w=x['weeks'][0]; d=w['deliverables'][0]; original=d['work_refs'][0]; d['work_refs']=[prerequisite]; d2=json.loads(json.dumps(d)); d2.update(deliverable_id='DLV-02',work_refs=[dependent]); w['deliverables'].append(d2)
        for row in x['work_coverage']:
            if row.get('work_ref') in {original,dependent,prerequisite}:
                row.update(disposition='UNPLANNED',reason='fixture scope'); row.pop('deliverable_id',None)
        for wid,did in ((prerequisite,'DLV-01'),(dependent,'DLV-02')):
            row=next(r for r in x['work_coverage'] if r.get('work_ref')==wid); row.update(disposition='ALLOCATED',deliverable_id=did); row.pop('reason',None)
        x['unplanned_work'].append({'work_ref':original,'reason':'fixture scope'})
        x['unplanned_work']=[r for r in x['unplanned_work'] if r.get('work_ref') not in {prerequisite,dependent}]
        for row in x['work_coverage']:
            if row.get('work_ref') in {prerequisite,dependent}: row['deliverable_id']=next(d['deliverable_id'] for d in w['deliverables'] if row['work_ref'] in d['work_refs'])
        w['capacity_allocated']['value']=8
        self.assertEqual(result_payload(validate_plan(x,clean_refs))[0],'VALID')

    def test_t07c_task_level_hard_order_is_enforced(self):
        edge=next((r for r in self.refs.hard_order if r.get('relation_type')=='depends_on' and r.get('source') in self.refs.work and r.get('target') in self.refs.work),None)
        if not edge: self.skipTest('no task-level depends_on HARD_ORDER edge')
        dependent_task,prerequisite_task=edge['source'],edge['target']
        dependent=next((k for k in self.refs.work if self.refs.parent.get(k)==dependent_task),dependent_task); prerequisite=next((k for k in self.refs.work if self.refs.parent.get(k)==prerequisite_task),prerequisite_task)
        from dataclasses import replace
        clean_refs=replace(self.refs,work_blockers={}); x=json.loads(json.dumps(_fixture(clean_refs))); w=x['weeks'][0]; d=w['deliverables'][0]; original=d['work_refs'][0]; d['work_refs']=[dependent]; d2=json.loads(json.dumps(d)); d2.update(deliverable_id='DLV-02',work_refs=[prerequisite]); w['deliverables'].append(d2)
        for row in x['work_coverage']:
            if row.get('work_ref') in {original,dependent,prerequisite}:
                row.update(disposition='UNPLANNED',reason='fixture scope'); row.pop('deliverable_id',None)
        for wid,did in ((dependent,'DLV-01'),(prerequisite,'DLV-02')):
            row=next(r for r in x['work_coverage'] if r.get('work_ref')==wid); row.update(disposition='ALLOCATED',deliverable_id=did); row.pop('reason',None)
        x['unplanned_work'].append({'work_ref':original,'reason':'fixture scope'})
        x['unplanned_work']=[r for r in x['unplanned_work'] if r.get('work_ref') not in {prerequisite,dependent}]
        for row in x['work_coverage']:
            if row.get('work_ref') in {prerequisite,dependent}: row['deliverable_id']=next(d['deliverable_id'] for d in w['deliverables'] if row['work_ref'] in d['work_refs'])
        w['capacity_allocated']['value']=8
        self.assertTrue(any(e['code']=='HARD_ORDER' for e in validate_plan(x,clean_refs).errors))
    def test_t08_cycle_over_seven_days(self):
        x=json.loads(json.dumps(self.valid)); x['weeks'][0]['end_date']='2026-12-08'; self.check(x,'INVALID')
    def test_t09_capacity_exceeded(self):
        x=json.loads(json.dumps(self.valid)); x['weeks'][0]['capacity_available']['value']=1; self.check(x,'INVALID')
    def test_t10_capacity_unit_mismatch(self):
        x=json.loads(json.dumps(self.valid)); x['weeks'][0]['capacity_available']['unit']='person-day'; self.check(x,'INVALID')
    def test_t11_open_decision_blocks_commit(self):
        x=json.loads(json.dumps(self.valid)); x['plan_status']='COMMITTED'; x['owner_approval']={'status':'APPROVED','evidence':'fictional'}; w=x['weeks'][0]; w['status']='COMMITTED'; d=w['deliverables'][0]; d['status']='COMMITTED'; d['open_decision_blockers']=['P5-D15']; x['work_coverage']=[]; self.check(x,'INVALID')
    def test_t12_unknown_blocks_commit(self):
        x=json.loads(json.dumps(self.valid)); x['plan_status']='COMMITTED'; x['owner_approval']={'status':'APPROVED','evidence':'fictional'}; w=x['weeks'][0]; w['status']='COMMITTED'; d=w['deliverables'][0]; d['status']='COMMITTED'; d['required_capacity']['value']='UNKNOWN'; x['work_coverage']=[]; self.check(x,'INVALID')
    def test_t13_unknown_proposal_is_noncommittable(self):
        x=json.loads(json.dumps(self.valid)); x['weeks'][0]['capacity_available']['value']='UNKNOWN'; self.check(x,'PROPOSAL_VALID_BUT_NOT_COMMITTABLE')
    def test_t14_missing_acceptance_blocks_proposal(self):
        x=json.loads(json.dumps(self.valid)); x['weeks'][0]['deliverables'][0]['acceptance_criteria']=[]; self.check(x,'PROPOSAL_VALID_BUT_NOT_COMMITTABLE')
    def test_t15_unknown_relation_is_not_passed(self):
        from dataclasses import replace
        pkg=self.refs.package[self.task]
        changed=replace(self.refs, uncertain_relations=[{'source':pkg,'target':'PACKAGE:UNRESOLVED','locator':'fixture:unknown'}])
        f=validate_plan(self.valid,changed)
        status,_,_=result_payload(f)
        self.assertEqual(status,'PROPOSAL_VALID_BUT_NOT_COMMITTABLE')
        self.assertTrue(any(x['code']=='UNRESOLVED_RELATION' for x in f.blockers))
    def test_t16_complete_owner_approved_commit_is_structurally_valid(self):
        x=json.loads(json.dumps(self.valid)); x['plan_status']='COMMITTED'; x['owner_approval']={'status':'APPROVED','evidence':'owner approval fixture'}
        x['weeks'][0]['status']='COMMITTED'; x['weeks'][0]['deliverables'][0]['status']='COMMITTED'
        self.check(x,'VALID')


class SkillContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).resolve().parents[4]
        cls.text=(cls.root/'.agents/skills/shahab-planner/SKILL.md').read_text(encoding='utf-8')

    def test_s01_frontmatter(self):
        self.assertTrue(self.text.startswith('---\nname: shahab-planner\ndescription:'))
        self.assertIn('\n---\n',self.text)
    def test_s02_required_resources_exist(self):
        for path in ('docs/phase5/planning-contract/PHASE_5_EXECUTION_CONTRACT.md','docs/phase4/task-map-graph/new-project-task-graph.json','docs/phase4/task-map-graph/task-map-graph.json','docs/phase4/task-map-graph/task-map-mapping.json','docs/phase5/planning-contract/decision-register.json','docs/phase5/planning-contract/source-policy-trace.csv','docs/phase5/planning-contract/planning-knowledge-registry.json','docs/phase5/planning-contract/phase4-graph-knowledge-registry.json','docs/phase5/planning-contract/phase4-artifact-consumption.csv','docs/phase5/planning-contract/BLUEPRINT_PLANNING_KNOWLEDGE.md','docs/phase5/planning-contract/PHASE_4_COMBINED_GRAPH_UNDERSTANDING.md','docs/SHAHAB_PHASE_2_IMPLEMENTATION_PLAN.md','docs/SHAHAB_PHASE_2_DEVELOPMENT_BLUEPRINT.md','docs/SHAHAB_DIGITAL_WALLET.md','docs/SHAHAB_PROJECT_DEVELOPMENT_CANONICAL_GUIDE.md'):
            self.assertTrue((self.root/path).is_file(),path)
    def test_s03_initial_plan_contract(self): self.assertIn('### INITIAL PLAN',self.text)
    def test_s04_replan_preserves_commit(self):
        section=self.text.split('### REPLAN',1)[1].split('### VALIDATE',1)[0]
        self.assertIn('Do not change a committed plan until the owner explicitly approves',section)
        self.assertIn('before/after diff',section)
    def test_s05_hard_constraints_preserved(self):
        self.assertIn('`HARD_ORDER`',self.text)
        self.assertIn('authorize a release/payment',self.text)
    def test_s06_validate_is_read_only_and_runnable(self):
        section=self.text.split('### VALIDATE',1)[1].split('### EXPLAIN',1)[0]
        self.assertIn('Read-only by default',section)
        self.assertIn('validate_plan.py --plan',section)
    def test_s07_explain_has_readable_views(self):
        section=self.text.split('### EXPLAIN',1)[1].split('## Plan and validation behavior',1)[0]
        for phrase in ('text Gantt','version diff','capacity','token estimate'):
            self.assertIn(phrase,section)
    def test_s15_explain_supports_source_backed_architecture_questions(self):
        section=self.text.split('### EXPLAIN',1)[1].split('## Plan and validation behavior',1)[0]
        for phrase in ('numbered list of SHAHAB architecture','Answer every numbered question',
                       'OPEN / UNDECIDED','Do not start a weekly-plan workflow',
                       'mark only the affected answer blocked'):
            self.assertIn(phrase,section)
    def test_s08_unknown_not_invented(self):
        self.assertIn('mark missing values `UNKNOWN`',self.text)
        self.assertIn('Never invent data',self.text)
    def test_s09_git_version_history_and_comparison(self):
        self.assertIn('Git supplies version history',self.text)
        self.assertIn('version diff',self.text)
    def test_s10_committed_plan_requires_permission(self):
        self.assertIn('Never overwrite a committed plan without explicit owner approval',self.text)
    def test_s11_knowledge_indexes_resolve_to_governing_source_text(self):
        self.assertIn('follow its locator to the cited canonical document/line',self.text)
        self.assertIn('These summaries and coverage records guide retrieval; they do not replace the governing source text',self.text)
    def test_s12_graph_is_used_for_task_level_planning(self):
        for phrase in ('Parse the complete `docs/phase4/task-map-graph/new-project-task-graph.json`','task-map-graph.json','stage4_relation_overlay','independently allocatable unit','exact Task/Subtask refs'):
            self.assertIn(phrase,self.text)
    def test_s13_planner_recommends_without_claiming_owner_priority(self):
        self.assertIn('Recommend an order and explain tradeoffs',self.text)
        self.assertIn('let the owner choose before commitment',self.text)
        self.assertIn('Do not turn that open preference into a project-wide blocker',self.text)
    def test_s14_every_graph_edge_is_classified_and_dependency_direction_is_explicit(self):
        self.assertIn('Iterate every serialized edge in the canonical Task graph and combined graph',self.text)
        self.assertIn('Crosswalk overlay rows to their serialized graph edges',self.text)
        self.assertIn('resolved Task-level Overlay `HARD_ORDER` rows',self.text)
        self.assertIn('the source is the dependent/after work and the target is its prerequisite; therefore schedule the target first',self.text)
        self.assertIn('`CONTRACT_ORDER` means the named contract must be ready',self.text)
        self.assertIn('`scope_level`, `task_allocation_status`, `target_kind`, `execution_order_note`, and `scope_limitation`',self.text)
    def test_s15_full_task_level_weekly_coverage_and_counts(self):
        self.assertIn('the full approved Phase 2 scope that remains',self.text)
        self.assertIn('count of independently allocated `TASK` refs, `SUBTASK` refs, and total units',self.text)
        self.assertIn('every remaining allocatable unit must be scheduled once',self.text)
        self.assertIn('do not force it into the week or repeat its ID across weeks',self.text)
    def test_s16_project_manager_role_and_owner_data_requests(self):
        self.assertIn('planner, project manager, and decision-support partner',self.text)
        self.assertIn('Make the planning decisions within the Skill’s authority',self.text)
        self.assertIn('Do not ask again for information already supplied',self.text)
        self.assertIn('names the unknown, why it matters, affected Task/Subtask IDs',self.text)
    def test_s17_dependency_closure_and_cycles(self):
        self.assertIn('direct source-backed work prerequisites, their transitive closure',self.text)
        self.assertIn('Check each scheduling-relevant `HARD_ORDER` subgraph for cycles at its own scope',self.text)
        self.assertIn('Enforce resolved Task-level hard prerequisites both across weeks and within each week',self.text)
    def test_s19_package_scope_is_not_expanded_to_task_order(self):
        self.assertIn('Overlay status is `PACKAGE_ONLY`/scope is `PACKAGE`',self.text)
        self.assertIn('do not expand it into Task order, a Task blocker, or permission to start/finish',self.text)
    def test_s18_initial_plan_defaults_to_full_phase_two_scope(self):
        self.assertIn('Unless the owner explicitly requests a bounded tranche',self.text)
        self.assertIn('the full approved Phase 2 scope that remains',self.text)
        self.assertIn('Never present a partial first tranche as the complete project plan',self.text)
    def test_s20_owner_input_form_precedes_analysis(self):
        section=self.text.split('### Owner input and decision forms',1)[1].split('### INITIAL PLAN',1)[0]
        self.assertIn('Before source analysis or calculation, show one concise **Owner input form**',section)
        self.assertIn('Do not begin source, code, graph, estimate, or schedule analysis until the owner has answered the initial form',section)
        self.assertIn('request_user_input_async',section)
        self.assertIn('A suggested or preselected option is not the owner’s answer',section)
    def test_s21_owner_decision_form_blocks_dependent_analysis(self):
        section=self.text.split('### Owner input and decision forms',1)[1].split('### INITIAL PLAN',1)[0]
        self.assertIn('During analysis, if a new owner-reserved choice, approval, or permission becomes necessary, stop the affected analysis',section)
        self.assertIn('Wait for the owner before continuing dependent analysis or calculation',section)
        self.assertIn('Continue only work independent of that answer',section)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, help="Plan JSON path; relative paths resolve from repository root")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument("--self-test", action="store_true", help="Run synthetic validator fixtures; creates no plan file")
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.TestSuite((unittest.defaultTestLoader.loadTestsFromTestCase(ValidatorSelfTests),
                                   unittest.defaultTestLoader.loadTestsFromTestCase(SkillContractTests)))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    if not args.plan:
        parser.error("--plan is required unless --self-test is used")
    plan_path = args.plan if args.plan.is_absolute() else args.repo_root / args.plan
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        refs = load_reference_index(args.repo_root.resolve())
        findings = validate_plan(plan, refs)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, subprocess.CalledProcessError) as exc:
        findings = Findings(); findings.add("errors", "INPUT_OR_REFERENCE", str(exc))
    status, code, payload = result_payload(findings)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
