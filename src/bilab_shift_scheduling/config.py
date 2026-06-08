from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Any

import yaml

from .models import AppConfig, ScheduleDemand, SchedulerWeights, SolverConfig
from .xlsx_input import read_xlsx_range_values
from .identity import normalize_employee_id


def load_config(path: str | Path | None = None) -> AppConfig:
    config_path = Path(path) if path else Path(__file__).resolve().parents[2] / "config" / "default.yaml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    input_data = data.get("input", {})
    limited_data = data.get("limited_group", {})
    schedule_data = data.get("schedule", {})
    solver_data = data.get("solver", {})
    weights_data = data.get("weights", {})
    output_data = data.get("output", {})

    return AppConfig(
        input_sheet=input_data.get("sheet", "Khảo sát"),
        employee_id_column=input_data.get("employee_id_column", "A"),
        first_shift_column=input_data.get("first_shift_column", "B"),
        first_data_row=int(input_data.get("first_data_row", 4)),
        last_data_row=int(input_data.get("last_data_row", 32)),
        input_days=tuple(input_data.get("days", ["T2", "T3", "T4", "T5", "T6", "T7", "CN"])),
        shifts_per_day=int(input_data.get("shifts_per_day", 5)),
        limited_group_sheet=limited_data.get("sheet", "Limited"),
        limited_group_range=limited_data.get("range", "A1:A10"),
        limited_preferred_max_weekly_shifts=int(limited_data.get("preferred_max_weekly_shifts", 2)),
        demand=ScheduleDemand(
            days=tuple(schedule_data.get("days", ["T2", "T3", "T4", "T5", "T6", "T7"])),
            shifts=tuple(int(shift) for shift in schedule_data.get("shifts", [1, 2, 3, 4])),
            min_people_per_shift=int(schedule_data.get("min_people_per_shift", 0)),
            preferred_min_people_per_shift=int(schedule_data.get("preferred_min_people_per_shift", 2)),
            max_people_per_shift=int(schedule_data.get("max_people_per_shift", 3)),
        ),
        solver=SolverConfig(
            trial_count=int(solver_data.get("trial_count", 10)),
            max_time_seconds_per_trial=int(solver_data.get("max_time_seconds_per_trial", 5)),
            random_seed=int(solver_data.get("random_seed", 42)),
        ),
        weights=_weights_from_dict(weights_data),
        output_filename=output_data.get("filename", "Shift_scheduled.xlsx"),
        output_overwrite=bool(output_data.get("overwrite", True)),
    )


def load_limited_employee_ids(workbook_path: str | Path, config: AppConfig) -> set[str]:
    try:
        values = read_xlsx_range_values(workbook_path, config.limited_group_sheet, config.limited_group_range)
    except Exception:
        return set()
    return {normalize_employee_id(value) for value in values if normalize_employee_id(value)}


def _weights_from_dict(data: dict[str, Any]) -> SchedulerWeights:
    defaults = SchedulerWeights()
    names = {field.name for field in fields(SchedulerWeights)}
    values = {name: int(data.get(name, getattr(defaults, name))) for name in names}
    return SchedulerWeights(**values)
