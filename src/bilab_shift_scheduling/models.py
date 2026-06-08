from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


AvailabilityStatus = Literal["available", "busy", "unknown"]
ViolationSeverity = Literal["error", "warning"]


@dataclass(frozen=True)
class AvailabilityCell:
    employee_id: str
    day: str
    shift: int
    available: bool
    status: AvailabilityStatus
    cell_ref: str
    raw_color: str | None = None
    resolved_color: str | None = None


@dataclass
class EmployeeAvailability:
    employee_id: str
    availability: dict[str, dict[int, AvailabilityCell]] = field(default_factory=dict)

    def is_available(self, day: str, shift: int) -> bool:
        return self.availability[day][shift].available


@dataclass(frozen=True)
class ParseWarning:
    cell_ref: str
    message: str
    raw_color: str | None = None
    resolved_color: str | None = None


@dataclass
class ParsedAvailability:
    sheet_name: str
    employees: list[EmployeeAvailability]
    cells: list[AvailabilityCell]
    warnings: list[ParseWarning]
    days: list[str]
    shifts_per_day: int

    def employee_count(self) -> int:
        return len(self.employees)

    def count_by_status(self) -> dict[str, int]:
        counts = {"available": 0, "busy": 0, "unknown": 0}
        for cell in self.cells:
            counts[cell.status] += 1
        return counts

    def availability_lookup(self) -> dict[tuple[str, str, int], AvailabilityCell]:
        return {(cell.employee_id, cell.day, cell.shift): cell for cell in self.cells}


@dataclass(frozen=True)
class Assignment:
    employee_id: str
    day: str
    shift: int
    slot_index: int | None = None


@dataclass(frozen=True)
class ScheduleDemand:
    days: tuple[str, ...] = ("T2", "T3", "T4", "T5", "T6", "T7")
    shifts: tuple[int, ...] = (1, 2, 3, 4)
    min_people_per_shift: int = 0
    preferred_min_people_per_shift: int = 2
    max_people_per_shift: int = 3

    def required_slots(self) -> list[tuple[str, int]]:
        return [(day, shift) for day in self.days for shift in self.shifts]


@dataclass(frozen=True)
class RuleViolation:
    rule: str
    message: str
    severity: ViolationSeverity = "error"
    employee_id: str | None = None
    day: str | None = None
    shift: int | None = None


@dataclass
class ValidationReport:
    violations: list[RuleViolation] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not any(violation.severity == "error" for violation in self.violations)

    def errors(self) -> list[RuleViolation]:
        return [violation for violation in self.violations if violation.severity == "error"]

    def warnings(self) -> list[RuleViolation]:
        return [violation for violation in self.violations if violation.severity == "warning"]


@dataclass(frozen=True)
class SchedulerWeights:
    uncovered_shift_penalty: int = 10000
    understaffed_shift_penalty: int = 500
    unused_employee_penalty: int = 120
    fairness_range_penalty: int = 80
    limited_over_quota_penalty: int = 50
    over_five_base_penalty: int = 40
    over_five_multiplier: int = 2
    contiguous_shift_reward: int = 15
    same_day_multi_shift_reward: int = 8


@dataclass(frozen=True)
class SolverConfig:
    trial_count: int = 10
    max_time_seconds_per_trial: int = 5
    random_seed: int = 42


@dataclass(frozen=True)
class AppConfig:
    input_sheet: str = "Khảo sát"
    employee_id_column: str = "A"
    first_shift_column: str = "B"
    first_data_row: int = 4
    last_data_row: int = 32
    input_days: tuple[str, ...] = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
    shifts_per_day: int = 5
    limited_group_sheet: str = "Limited"
    limited_group_range: str = "A1:A10"
    limited_preferred_max_weekly_shifts: int = 2
    demand: ScheduleDemand = field(default_factory=ScheduleDemand)
    solver: SolverConfig = field(default_factory=SolverConfig)
    weights: SchedulerWeights = field(default_factory=SchedulerWeights)
    output_filename: str = "Shift_scheduled.xlsx"
    output_overwrite: bool = True


@dataclass(frozen=True)
class ScoreBreakdown:
    uncovered_shifts: int
    understaffed_shifts: int
    used_employees: int
    unused_employees: int
    fairness_min: int
    fairness_max: int
    fairness_range: int
    limited_over_quota_total: int
    over_five_penalty: int
    contiguous_pairs: int
    same_day_multi_shift_days: int
    evaluation_score: int


@dataclass(frozen=True)
class ScheduleWarning:
    type: str
    message: str
    day: str | None = None
    shift: int | None = None
    employee_id: str | None = None


@dataclass(frozen=True)
class TrialLog:
    trial: str
    solver_status: str
    objective_value: int | None
    score: ScoreBreakdown
    weights: SchedulerWeights


@dataclass(frozen=True)
class ScheduleCandidate:
    assignments: list[Assignment]
    score: ScoreBreakdown
    warnings: list[ScheduleWarning]
    trial_name: str
    solver_status: str
    objective_value: int | None
    weights: SchedulerWeights


@dataclass(frozen=True)
class OptimizationResult:
    candidate: ScheduleCandidate
    trials: list[ScheduleCandidate]
    logs: list[TrialLog]
    output_path: Path | None = None
