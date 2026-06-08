# BILAB_automation_shift_scheduling
This repo is a custom automation shift scheduling for BILAB center in Faculty of Infomation System.

## Current scope

Step 1 implemented: parse and model the availability input from `.xlsx`.

`.xlsx` is the primary input format because the source data encodes availability by cell background color:

- green cell = available
- red cell = busy

CSV/TSV would lose that color data, while PDF/HTML/ODS would be less reliable for the current workbook structure.

## Parse availability input

Expected workbook structure:

- Sheet: `Khảo sát`
- Range: `A4:AJ32`
- Column `A`: employee ID, kept as the whole cell value
- Columns `B:AJ`: `7 days × 5 shifts`
- Days: `T2, T3, T4, T5, T6, T7, CN`

Run parser summary:

```bash
python -m bilab_shift_scheduling parse "path/to/(KHẢO SÁT) LỊCH TRỰC CTV.xlsx"
```

Use in Python:

```python
from bilab_shift_scheduling import parse_availability_xlsx

parsed = parse_availability_xlsx("(KHẢO SÁT) LỊCH TRỰC CTV.xlsx")
print(parsed.employee_count())
print(parsed.count_by_status())
```

The parser preserves all 7 days and 5 shifts. The scheduling MVP should later consume only `T2`-`T7`, shifts `1`-`4`.

## Generate schedule MVP

The MVP scheduler uses OR-Tools CP-SAT with multi-trial weight profiles. It exports a new workbook named `Shift_scheduled.xlsx` by default.

```bash
python -m bilab_shift_scheduling schedule "path/to/(KHẢO SÁT) LỊCH TRỰC CTV.xlsx"
```

Optional config/output:

```bash
python -m bilab_shift_scheduling schedule input.xlsx --config config/default.yaml --output Shift_scheduled.xlsx
```

Output sheets:

1. `Lịch trực`
2. `Thống kê`
3. `Warnings`
4. `Log`

Default behavior:

- Uses `T2`-`T7`, shifts `1`-`4`.
- Does not assign employees to busy cells.
- Allows uncovered shifts if no one is available, but heavily penalizes them.
- Penalizes shifts with only 1 person; preferred target is 2 people/shift.
- Allows up to 3 people/shift.
- Tries to maximize employee participation before protecting the limited group quota.
- If limited group sheet/range is missing, limited group is treated as empty.

## Hard rule validation

Implemented hard rules:

1. Assignment must be inside scheduler scope: `T2`-`T7`, shifts `1`-`4` by default.
2. Assignment must match a known availability cell.
3. Employee must not be assigned to a busy/unavailable shift.
4. Employee must not appear twice in the same day/shift.
5. Every required day/shift must have at least `min_people_per_shift` people.
6. Every required day/shift must not exceed `max_people_per_shift` people.

Example:

```python
from bilab_shift_scheduling import Assignment, ScheduleDemand, parse_availability_xlsx, validate_hard_rules

parsed = parse_availability_xlsx("(KHẢO SÁT) LỊCH TRỰC CTV.xlsx")
demand = ScheduleDemand()
assignments = [
    Assignment(employee_id="Quỳnh Như\n0974200606", day="T4", shift=3),
]

report = validate_hard_rules(assignments, parsed, demand)
print(report.is_valid)
for violation in report.errors():
    print(violation.rule, violation.message)
```
