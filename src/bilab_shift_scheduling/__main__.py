from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config, load_limited_employee_ids
from .scheduler import optimize_schedule
from .xlsx_output import export_schedule_xlsx
from .xlsx_input import parse_availability_xlsx


def main() -> None:
    parser = argparse.ArgumentParser(description="BILAB shift scheduling tool")
    subparsers = parser.add_subparsers(dest="command")

    parse_parser = subparsers.add_parser("parse", help="Parse availability input")
    parse_parser.add_argument("xlsx_path")

    schedule_parser = subparsers.add_parser("schedule", help="Generate schedule and export xlsx")
    schedule_parser.add_argument("xlsx_path")
    schedule_parser.add_argument("--config", default=None)
    schedule_parser.add_argument("--output", default=None)

    args = parser.parse_args()

    if args.command == "schedule":
        _run_schedule(args.xlsx_path, args.config, args.output)
        return

    if args.command == "parse":
        _run_parse(args.xlsx_path)
        return

    parser.print_help()


def _run_parse(xlsx_path: str) -> None:
    parsed = parse_availability_xlsx(xlsx_path)
    print(
        json.dumps(
            {
                "sheet": parsed.sheet_name,
                "employees": parsed.employee_count(),
                "cells": len(parsed.cells),
                "status_counts": parsed.count_by_status(),
                "warnings": [warning.__dict__ for warning in parsed.warnings],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def _run_schedule(xlsx_path: str, config_path: str | None, output_path: str | None) -> None:
    config = load_config(config_path)
    parsed = parse_availability_xlsx(
        xlsx_path,
        sheet_name=config.input_sheet,
        employee_id_col=config.employee_id_column,
        first_shift_col=config.first_shift_column,
        first_data_row=config.first_data_row,
        last_data_row=config.last_data_row,
        days=list(config.input_days),
        shifts_per_day=config.shifts_per_day,
    )
    limited_employee_ids = load_limited_employee_ids(xlsx_path, config)
    candidate, trials, logs = optimize_schedule(
        parsed,
        config.demand,
        config.weights,
        config.solver,
        limited_employee_ids,
        config.limited_preferred_max_weekly_shifts,
    )
    destination = Path(output_path or config.output_filename)
    export_schedule_xlsx(destination, candidate, parsed, config.demand, limited_employee_ids, logs)
    print(
        json.dumps(
            {
                "output": str(destination),
                "selected_trial": candidate.trial_name,
                "solver_status": candidate.solver_status,
                "evaluation_score": candidate.score.evaluation_score,
                "uncovered_shifts": candidate.score.uncovered_shifts,
                "understaffed_shifts": candidate.score.understaffed_shifts,
                "used_employees": candidate.score.used_employees,
                "unused_employees": candidate.score.unused_employees,
                "warnings": len(candidate.warnings),
                "trials": len(trials),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
