from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .identity import normalize_employee_id
from .models import Assignment, ParsedAvailability, ScheduleCandidate, ScheduleDemand, TrialLog


def export_schedule_xlsx(
    output_path: str | Path,
    candidate: ScheduleCandidate,
    parsed: ParsedAvailability,
    demand: ScheduleDemand,
    limited_employee_ids: set[str],
    logs: list[TrialLog],
) -> Path:
    path = Path(output_path)
    wb = Workbook()
    schedule_ws = wb.active
    if schedule_ws is None:
        schedule_ws = wb.create_sheet("Lịch trực")
    schedule_ws.title = "Lịch trực"
    stats_ws = wb.create_sheet("Thống kê")
    warnings_ws = wb.create_sheet("Warnings")
    log_ws = wb.create_sheet("Log")

    _write_schedule_sheet(schedule_ws, candidate.assignments, demand)
    _write_stats_sheet(stats_ws, candidate, parsed, demand, limited_employee_ids)
    _write_warnings_sheet(warnings_ws, candidate)
    _write_log_sheet(log_ws, logs)

    for ws in wb.worksheets:
        _autosize(ws)
        ws.freeze_panes = "A2"

    wb.save(path)
    return path


def _write_schedule_sheet(ws, assignments: list[Assignment], demand: ScheduleDemand) -> None:
    headers = ["Ca", *demand.days]
    ws.append(headers)
    labels = []
    for shift in demand.shifts:
        for person_index in range(1, demand.max_people_per_shift + 1):
            labels.append(f"Ca {shift} - Người {person_index}")
    for label in labels:
        ws.append([label, *[""] * len(demand.days)])

    grouped: dict[tuple[str, int], list[str]] = defaultdict(list)
    for assignment in assignments:
        grouped[(assignment.day, assignment.shift)].append(assignment.employee_id)

    for day_index, day in enumerate(demand.days, start=2):
        for shift_index, shift in enumerate(demand.shifts):
            names = sorted(grouped[(day, shift)])[: demand.max_people_per_shift]
            start_row = 2 + shift_index * demand.max_people_per_shift
            for offset, employee_id in enumerate(names):
                ws.cell(start_row + offset, day_index, employee_id)

    _style_header(ws, 1)
    for row in range(2, 2 + len(labels)):
        ws.cell(row, 1).font = Font(bold=True)
        ws.cell(row, 1).fill = PatternFill("solid", fgColor="FFF2CC")
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="center")


def _write_stats_sheet(ws, candidate: ScheduleCandidate, parsed: ParsedAvailability, demand: ScheduleDemand, limited_employee_ids: set[str]) -> None:
    headers = [
        "employee_id",
        "available_shifts_in_scope",
        "assigned_shifts",
        "is_limited",
        "limited_over_quota",
        "over_five_penalty",
        "assigned_slots",
    ]
    ws.append(headers)
    _style_header(ws, 1)

    availability = parsed.availability_lookup()
    assigned_by_employee: dict[str, list[Assignment]] = defaultdict(list)
    for assignment in candidate.assignments:
        assigned_by_employee[assignment.employee_id].append(assignment)

    employees_without_available: list[str] = []
    for employee in parsed.employees:
        available_count = sum(
            1
            for day in demand.days
            for shift in demand.shifts
            if availability.get((employee.employee_id, day, shift)) is not None
            and availability[(employee.employee_id, day, shift)].available
        )
        assigned = assigned_by_employee.get(employee.employee_id, [])
        assigned_count = len(assigned)
        if available_count == 0:
            employees_without_available.append(employee.employee_id)
        over_five_penalty = _over_five_penalty(assigned_count)
        ws.append(
            [
                employee.employee_id,
                available_count,
                assigned_count,
                normalize_employee_id(employee.employee_id) in limited_employee_ids,
                max(0, assigned_count - 2) if normalize_employee_id(employee.employee_id) in limited_employee_ids else 0,
                over_five_penalty,
                "; ".join(f"{item.day}-Ca{item.shift}" for item in sorted(assigned, key=lambda a: (a.day, a.shift))),
            ]
        )

    ws.append([])
    ws.append(["metric", "value"])
    _style_header(ws, ws.max_row)
    ws.append(["employees_without_available_slots", "; ".join(employees_without_available)])
    normalized_employee_ids = {normalize_employee_id(employee.employee_id) for employee in parsed.employees}
    unmatched_limited_ids = sorted(limited_employee_ids - normalized_employee_ids)
    ws.append(["limited_ids_configured", len(limited_employee_ids)])
    ws.append(["limited_ids_matched", len(limited_employee_ids & normalized_employee_ids)])
    ws.append(["limited_ids_unmatched", "; ".join(unmatched_limited_ids)])
    ws.append(["selected_trial", candidate.trial_name])
    ws.append(["evaluation_score", candidate.score.evaluation_score])
    ws.append(["uncovered_shifts", candidate.score.uncovered_shifts])
    ws.append(["understaffed_shifts", candidate.score.understaffed_shifts])


def _write_warnings_sheet(ws, candidate: ScheduleCandidate) -> None:
    ws.append(["type", "day", "shift", "employee_id", "message"])
    _style_header(ws, 1)
    for warning in candidate.warnings:
        ws.append([warning.type, warning.day or "", warning.shift or "", warning.employee_id or "", warning.message])


def _write_log_sheet(ws, logs: list[TrialLog]) -> None:
    ws.append(
        [
            "trial",
            "solver_status",
            "objective_value",
            "evaluation_score",
            "uncovered_shifts",
            "understaffed_shifts",
            "used_employees",
            "unused_employees",
            "fairness_range",
            "limited_over_quota_total",
            "over_five_penalty",
            "contiguous_pairs",
            "same_day_multi_shift_days",
            "weights_json",
        ]
    )
    _style_header(ws, 1)
    for log in logs:
        score = log.score
        ws.append(
            [
                log.trial,
                log.solver_status,
                log.objective_value if log.objective_value is not None else "",
                score.evaluation_score,
                score.uncovered_shifts,
                score.understaffed_shifts,
                score.used_employees,
                score.unused_employees,
                score.fairness_range,
                score.limited_over_quota_total,
                score.over_five_penalty,
                score.contiguous_pairs,
                score.same_day_multi_shift_days,
                json.dumps(log.weights.__dict__, ensure_ascii=False),
            ]
        )


def _style_header(ws, row: int) -> None:
    for cell in ws[row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _autosize(ws) -> None:
    for col_idx, column in enumerate(ws.columns, start=1):
        width = min(60, max(10, max(len(str(cell.value or "")) for cell in column) + 2))
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _over_five_penalty(count: int, base: int = 40, multiplier: int = 2) -> int:
    penalty = 0
    for threshold in range(6, count + 1):
        penalty += base * (multiplier ** (threshold - 6))
    return penalty
