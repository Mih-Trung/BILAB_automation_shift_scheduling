from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from ortools.sat.python import cp_model

from .identity import normalize_employee_id
from .models import (
    Assignment,
    ParsedAvailability,
    ScheduleCandidate,
    ScheduleDemand,
    ScheduleWarning,
    ScoreBreakdown,
    SchedulerWeights,
    SolverConfig,
    TrialLog,
)


def optimize_schedule(
    parsed: ParsedAvailability,
    demand: ScheduleDemand,
    base_weights: SchedulerWeights,
    solver_config: SolverConfig,
    limited_employee_ids: set[str] | None = None,
    limited_preferred_max_weekly_shifts: int = 2,
) -> tuple[ScheduleCandidate, list[ScheduleCandidate], list[TrialLog]]:
    limited_employee_ids = limited_employee_ids or set()
    profiles = _build_weight_profiles(base_weights)[: solver_config.trial_count]
    trials: list[ScheduleCandidate] = []
    logs: list[TrialLog] = []

    for index, (name, weights) in enumerate(profiles):
        candidate = generate_schedule(
            parsed,
            demand,
            weights,
            solver_config,
            limited_employee_ids,
            limited_preferred_max_weekly_shifts,
            trial_name=name,
            seed_offset=index,
        )
        normalized_score = evaluate_schedule(
            candidate.assignments,
            parsed,
            demand,
            base_weights,
            limited_employee_ids,
            limited_preferred_max_weekly_shifts,
        )
        candidate = replace(candidate, score=normalized_score)
        trials.append(candidate)
        logs.append(
            TrialLog(
                trial=name,
                solver_status=candidate.solver_status,
                objective_value=candidate.objective_value,
                score=candidate.score,
                weights=weights,
            )
        )

    best = max(trials, key=lambda candidate: candidate.score.evaluation_score)
    return best, trials, logs


def generate_schedule(
    parsed: ParsedAvailability,
    demand: ScheduleDemand,
    weights: SchedulerWeights,
    solver_config: SolverConfig,
    limited_employee_ids: set[str],
    limited_preferred_max_weekly_shifts: int,
    *,
    trial_name: str = "balanced",
    seed_offset: int = 0,
) -> ScheduleCandidate:
    employees = [employee.employee_id for employee in parsed.employees]
    availability = parsed.availability_lookup()
    schedulable = {
        employee_id
        for employee_id in employees
        if any(
            availability.get((employee_id, day, shift)) is not None
            and availability[(employee_id, day, shift)].available
            for day in demand.days
            for shift in demand.shifts
        )
    }

    model = cp_model.CpModel()
    x: dict[tuple[str, str, int], cp_model.IntVar] = {}

    for employee_id in employees:
        for day in demand.days:
            for shift in demand.shifts:
                var = model.NewBoolVar(f"x_{_safe(employee_id)}_{day}_{shift}")
                cell = availability.get((employee_id, day, shift))
                if cell is None or not cell.available:
                    model.Add(var == 0)
                x[(employee_id, day, shift)] = var

    shift_counts: dict[tuple[str, int], cp_model.IntVar] = {}
    total_by_employee: dict[str, cp_model.IntVar] = {}
    objective_terms: list[cp_model.LinearExpr] = []

    for day in demand.days:
        for shift in demand.shifts:
            count = model.NewIntVar(0, demand.max_people_per_shift, f"count_{day}_{shift}")
            model.Add(count == sum(x[(employee_id, day, shift)] for employee_id in employees))
            model.Add(count <= demand.max_people_per_shift)
            shift_counts[(day, shift)] = count

            uncovered = _exact_count_bool(model, count, 0, f"uncovered_{day}_{shift}")
            understaffed = _exact_count_bool(model, count, 1, f"understaffed_{day}_{shift}")
            objective_terms.append(uncovered * weights.uncovered_shift_penalty)
            objective_terms.append(understaffed * weights.understaffed_shift_penalty)

    max_possible = len(demand.days) * len(demand.shifts)
    used_vars: dict[str, cp_model.IntVar] = {}
    for employee_id in employees:
        total = model.NewIntVar(0, max_possible, f"total_{_safe(employee_id)}")
        model.Add(total == sum(x[(employee_id, day, shift)] for day in demand.days for shift in demand.shifts))
        total_by_employee[employee_id] = total

        used = model.NewBoolVar(f"used_{_safe(employee_id)}")
        model.Add(total >= 1).OnlyEnforceIf(used)
        model.Add(total == 0).OnlyEnforceIf(used.Not())
        used_vars[employee_id] = used
        if employee_id in schedulable:
            objective_terms.append((1 - used) * weights.unused_employee_penalty)

        if normalize_employee_id(employee_id) in limited_employee_ids:
            for threshold in range(limited_preferred_max_weekly_shifts + 1, max_possible + 1):
                over = _at_least_bool(model, total, threshold, f"limited_over_{_safe(employee_id)}_{threshold}")
                objective_terms.append(over * weights.limited_over_quota_penalty)

        for threshold in range(6, max_possible + 1):
            over_five = _at_least_bool(model, total, threshold, f"over_five_{_safe(employee_id)}_{threshold}")
            penalty = weights.over_five_base_penalty * (weights.over_five_multiplier ** (threshold - 6))
            objective_terms.append(over_five * penalty)

    assignable_totals = [total_by_employee[employee_id] for employee_id in sorted(schedulable)]
    if assignable_totals:
        min_total = model.NewIntVar(0, max_possible, "min_total")
        max_total = model.NewIntVar(0, max_possible, "max_total")
        model.AddMinEquality(min_total, assignable_totals)
        model.AddMaxEquality(max_total, assignable_totals)
        fairness_range = model.NewIntVar(0, max_possible, "fairness_range")
        model.Add(fairness_range == max_total - min_total)
        objective_terms.append(fairness_range * weights.fairness_range_penalty)

    for employee_id in employees:
        for day in demand.days:
            daily_total = model.NewIntVar(0, len(demand.shifts), f"daily_{_safe(employee_id)}_{day}")
            model.Add(daily_total == sum(x[(employee_id, day, shift)] for shift in demand.shifts))
            multi = _at_least_bool(model, daily_total, 2, f"multi_{_safe(employee_id)}_{day}")
            objective_terms.append(multi * -weights.same_day_multi_shift_reward)
            for left, right in zip(demand.shifts, demand.shifts[1:]):
                pair = model.NewBoolVar(f"contig_{_safe(employee_id)}_{day}_{left}_{right}")
                model.AddBoolAnd([x[(employee_id, day, left)], x[(employee_id, day, right)]]).OnlyEnforceIf(pair)
                model.AddBoolOr([x[(employee_id, day, left)].Not(), x[(employee_id, day, right)].Not()]).OnlyEnforceIf(pair.Not())
                objective_terms.append(pair * -weights.contiguous_shift_reward)

    model.Minimize(sum(objective_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = solver_config.max_time_seconds_per_trial
    solver.parameters.random_seed = solver_config.random_seed + seed_offset
    solver.parameters.num_search_workers = 8
    status = solver.Solve(model)
    status_name = solver.StatusName(status)

    assignments: list[Assignment] = []
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for employee_id in employees:
            for day in demand.days:
                for shift in demand.shifts:
                    if solver.BooleanValue(x[(employee_id, day, shift)]):
                        assignments.append(Assignment(employee_id, day, shift))

    score = evaluate_schedule(assignments, parsed, demand, weights, limited_employee_ids, limited_preferred_max_weekly_shifts)
    warnings = build_schedule_warnings(assignments, parsed, demand)
    objective_value = int(solver.ObjectiveValue()) if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None
    return ScheduleCandidate(assignments, score, warnings, trial_name, status_name, objective_value, weights)


def evaluate_schedule(
    assignments: Iterable[Assignment],
    parsed: ParsedAvailability,
    demand: ScheduleDemand,
    weights: SchedulerWeights,
    limited_employee_ids: set[str],
    limited_preferred_max_weekly_shifts: int,
) -> ScoreBreakdown:
    assignment_list = list(assignments)
    counts_by_shift = {(day, shift): 0 for day in demand.days for shift in demand.shifts}
    totals = {employee.employee_id: 0 for employee in parsed.employees}
    by_employee_day: dict[tuple[str, str], set[int]] = {}
    for assignment in assignment_list:
        if (assignment.day, assignment.shift) in counts_by_shift:
            counts_by_shift[(assignment.day, assignment.shift)] += 1
        totals[assignment.employee_id] = totals.get(assignment.employee_id, 0) + 1
        by_employee_day.setdefault((assignment.employee_id, assignment.day), set()).add(assignment.shift)

    availability = parsed.availability_lookup()
    schedulable = {
        employee.employee_id
        for employee in parsed.employees
        if any(
            availability.get((employee.employee_id, day, shift)) is not None
            and availability[(employee.employee_id, day, shift)].available
            for day in demand.days
            for shift in demand.shifts
        )
    }
    used = {employee_id for employee_id in schedulable if totals.get(employee_id, 0) > 0}
    schedulable_totals = [totals.get(employee_id, 0) for employee_id in schedulable]
    fairness_min = min(schedulable_totals) if schedulable_totals else 0
    fairness_max = max(schedulable_totals) if schedulable_totals else 0
    limited_over = sum(
        max(0, totals.get(employee_id, 0) - limited_preferred_max_weekly_shifts)
        for employee_id in totals
        if normalize_employee_id(employee_id) in limited_employee_ids
    )
    over_five_penalty = 0
    for total in totals.values():
        for threshold in range(6, total + 1):
            over_five_penalty += weights.over_five_base_penalty * (weights.over_five_multiplier ** (threshold - 6))

    contiguous_pairs = 0
    same_day_multi = 0
    for shifts in by_employee_day.values():
        if len(shifts) >= 2:
            same_day_multi += 1
        contiguous_pairs += sum(1 for left, right in zip(demand.shifts, demand.shifts[1:]) if left in shifts and right in shifts)

    uncovered = sum(1 for count in counts_by_shift.values() if count == 0)
    understaffed = sum(1 for count in counts_by_shift.values() if count == 1)
    unused = len(schedulable - used)
    fairness_range = fairness_max - fairness_min
    evaluation_score = (
        -uncovered * weights.uncovered_shift_penalty
        -understaffed * weights.understaffed_shift_penalty
        -unused * weights.unused_employee_penalty
        -fairness_range * weights.fairness_range_penalty
        -limited_over * weights.limited_over_quota_penalty
        -over_five_penalty
        +contiguous_pairs * weights.contiguous_shift_reward
        +same_day_multi * weights.same_day_multi_shift_reward
    )
    return ScoreBreakdown(
        uncovered,
        understaffed,
        len(used),
        unused,
        fairness_min,
        fairness_max,
        fairness_range,
        limited_over,
        over_five_penalty,
        contiguous_pairs,
        same_day_multi,
        evaluation_score,
    )


def build_schedule_warnings(assignments: Iterable[Assignment], parsed: ParsedAvailability, demand: ScheduleDemand) -> list[ScheduleWarning]:
    counts = {(day, shift): 0 for day in demand.days for shift in demand.shifts}
    for assignment in assignments:
        if (assignment.day, assignment.shift) in counts:
            counts[(assignment.day, assignment.shift)] += 1
    warnings: list[ScheduleWarning] = []
    for (day, shift), count in counts.items():
        if count == 0:
            warnings.append(ScheduleWarning("uncovered_shift", "Ca không có người trực", day, shift))
        elif count < demand.preferred_min_people_per_shift:
            warnings.append(ScheduleWarning("understaffed_shift", "Ca chỉ có 1 người trực", day, shift))

    availability = parsed.availability_lookup()
    no_available = []
    for employee in parsed.employees:
        if not any(
            availability.get((employee.employee_id, day, shift)) is not None
            and availability[(employee.employee_id, day, shift)].available
            for day in demand.days
            for shift in demand.shifts
        ):
            no_available.append(employee.employee_id)
    if no_available:
        warnings.append(
            ScheduleWarning(
                "employees_without_available_slots",
                "; ".join(no_available),
            )
        )
    return warnings


def _build_weight_profiles(base: SchedulerWeights) -> list[tuple[str, SchedulerWeights]]:
    return [
        ("balanced", base),
        ("coverage_heavy", replace(base, uncovered_shift_penalty=base.uncovered_shift_penalty * 2)),
        ("understaffed_heavy", replace(base, understaffed_shift_penalty=base.understaffed_shift_penalty * 2)),
        ("participation_heavy", replace(base, unused_employee_penalty=base.unused_employee_penalty * 2)),
        ("fairness_heavy", replace(base, fairness_range_penalty=base.fairness_range_penalty * 2)),
        ("limited_protection", replace(base, limited_over_quota_penalty=base.limited_over_quota_penalty * 2)),
        ("over_five_protection", replace(base, over_five_base_penalty=base.over_five_base_penalty * 2)),
        ("contiguous_heavy", replace(base, contiguous_shift_reward=base.contiguous_shift_reward * 2)),
        ("participation_fairness", replace(base, unused_employee_penalty=base.unused_employee_penalty * 2, fairness_range_penalty=base.fairness_range_penalty * 2)),
        ("coverage_participation", replace(base, understaffed_shift_penalty=base.understaffed_shift_penalty * 2, unused_employee_penalty=base.unused_employee_penalty * 2)),
    ]


def _exact_count_bool(model: cp_model.CpModel, count: cp_model.IntVar, value: int, name: str) -> cp_model.IntVar:
    var = model.NewBoolVar(name)
    model.Add(count == value).OnlyEnforceIf(var)
    model.Add(count != value).OnlyEnforceIf(var.Not())
    return var


def _at_least_bool(model: cp_model.CpModel, count: cp_model.IntVar, threshold: int, name: str) -> cp_model.IntVar:
    var = model.NewBoolVar(name)
    model.Add(count >= threshold).OnlyEnforceIf(var)
    model.Add(count < threshold).OnlyEnforceIf(var.Not())
    return var


def _safe(value: str) -> str:
    return "".join(char if char.isalnum() else "_" for char in value)[:80]
