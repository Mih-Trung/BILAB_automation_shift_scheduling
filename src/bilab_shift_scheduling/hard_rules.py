from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable

from .models import Assignment, ParsedAvailability, RuleViolation, ScheduleDemand, ValidationReport


def validate_hard_rules(
    assignments: Iterable[Assignment],
    parsed_availability: ParsedAvailability,
    demand: ScheduleDemand | None = None,
) -> ValidationReport:
    demand = demand or ScheduleDemand()
    assignment_list = list(assignments)
    violations: list[RuleViolation] = []

    violations.extend(validate_assignment_scope(assignment_list, demand))
    violations.extend(validate_no_busy_assignments(assignment_list, parsed_availability))
    violations.extend(validate_no_duplicate_employee_per_shift(assignment_list))
    violations.extend(validate_min_people_per_shift(assignment_list, demand))
    violations.extend(validate_max_people_per_shift(assignment_list, demand))

    return ValidationReport(violations)


def validate_assignment_scope(assignments: Iterable[Assignment], demand: ScheduleDemand) -> list[RuleViolation]:
    valid_days = set(demand.days)
    valid_shifts = set(demand.shifts)
    violations: list[RuleViolation] = []

    for assignment in assignments:
        if assignment.day not in valid_days:
            violations.append(
                RuleViolation(
                    rule="assignment_scope_day",
                    message=f"Assignment uses unsupported day {assignment.day}; allowed days are {sorted(valid_days)}",
                    employee_id=assignment.employee_id,
                    day=assignment.day,
                    shift=assignment.shift,
                )
            )
        if assignment.shift not in valid_shifts:
            violations.append(
                RuleViolation(
                    rule="assignment_scope_shift",
                    message=f"Assignment uses unsupported shift {assignment.shift}; allowed shifts are {sorted(valid_shifts)}",
                    employee_id=assignment.employee_id,
                    day=assignment.day,
                    shift=assignment.shift,
                )
            )

    return violations


def validate_no_busy_assignments(
    assignments: Iterable[Assignment], parsed_availability: ParsedAvailability
) -> list[RuleViolation]:
    lookup = parsed_availability.availability_lookup()
    violations: list[RuleViolation] = []

    for assignment in assignments:
        availability_cell = lookup.get((assignment.employee_id, assignment.day, assignment.shift))
        if availability_cell is None:
            violations.append(
                RuleViolation(
                    rule="known_availability",
                    message="Assignment has no matching availability cell in parsed input",
                    employee_id=assignment.employee_id,
                    day=assignment.day,
                    shift=assignment.shift,
                )
            )
        elif not availability_cell.available:
            violations.append(
                RuleViolation(
                    rule="no_busy_assignment",
                    message=f"Employee is not available for {assignment.day} shift {assignment.shift} ({availability_cell.cell_ref})",
                    employee_id=assignment.employee_id,
                    day=assignment.day,
                    shift=assignment.shift,
                )
            )

    return violations


def validate_no_duplicate_employee_per_shift(assignments: Iterable[Assignment]) -> list[RuleViolation]:
    counts = Counter((assignment.employee_id, assignment.day, assignment.shift) for assignment in assignments)
    violations: list[RuleViolation] = []

    for (employee_id, day, shift), count in counts.items():
        if count > 1:
            violations.append(
                RuleViolation(
                    rule="no_duplicate_employee_per_shift",
                    message=f"Employee appears {count} times in the same shift",
                    employee_id=employee_id,
                    day=day,
                    shift=shift,
                )
            )

    return violations


def validate_min_people_per_shift(assignments: Iterable[Assignment], demand: ScheduleDemand) -> list[RuleViolation]:
    assignments_by_shift = _group_assignments_by_shift(assignments)
    violations: list[RuleViolation] = []

    for day, shift in demand.required_slots():
        assigned_people = len(assignments_by_shift[(day, shift)])
        if assigned_people < demand.min_people_per_shift:
            violations.append(
                RuleViolation(
                    rule="min_people_per_shift",
                    message=(
                        f"{day} shift {shift} has {assigned_people} people; "
                        f"minimum is {demand.min_people_per_shift}"
                    ),
                    day=day,
                    shift=shift,
                )
            )

    return violations


def validate_max_people_per_shift(assignments: Iterable[Assignment], demand: ScheduleDemand) -> list[RuleViolation]:
    assignments_by_shift = _group_assignments_by_shift(assignments)
    violations: list[RuleViolation] = []

    for day, shift in demand.required_slots():
        assigned_people = len(assignments_by_shift[(day, shift)])
        if assigned_people > demand.max_people_per_shift:
            violations.append(
                RuleViolation(
                    rule="max_people_per_shift",
                    message=(
                        f"{day} shift {shift} has {assigned_people} people; "
                        f"maximum is {demand.max_people_per_shift}"
                    ),
                    day=day,
                    shift=shift,
                )
            )

    return violations


def _group_assignments_by_shift(assignments: Iterable[Assignment]) -> dict[tuple[str, int], list[Assignment]]:
    grouped: dict[tuple[str, int], list[Assignment]] = defaultdict(list)
    for assignment in assignments:
        grouped[(assignment.day, assignment.shift)].append(assignment)
    return grouped
