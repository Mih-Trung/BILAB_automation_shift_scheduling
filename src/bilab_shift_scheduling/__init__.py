"""BILAB automation shift scheduling."""

from .hard_rules import validate_hard_rules
from .config import load_config, load_limited_employee_ids
from .identity import normalize_employee_id
from .scheduler import generate_schedule, optimize_schedule
from .xlsx_output import export_schedule_xlsx
from .models import (
    Assignment,
    AvailabilityCell,
    EmployeeAvailability,
    ParsedAvailability,
    ParseWarning,
    RuleViolation,
    ScheduleDemand,
    ScheduleCandidate,
    ScheduleWarning,
    ScoreBreakdown,
    SchedulerWeights,
    SolverConfig,
    ValidationReport,
)
from .xlsx_input import parse_availability_xlsx

__all__ = [
    "Assignment",
    "AvailabilityCell",
    "EmployeeAvailability",
    "ParsedAvailability",
    "ParseWarning",
    "RuleViolation",
    "ScheduleDemand",
    "ScheduleCandidate",
    "ScheduleWarning",
    "ScoreBreakdown",
    "SchedulerWeights",
    "SolverConfig",
    "ValidationReport",
    "export_schedule_xlsx",
    "generate_schedule",
    "load_config",
    "load_limited_employee_ids",
    "normalize_employee_id",
    "optimize_schedule",
    "parse_availability_xlsx",
    "validate_hard_rules",
]
