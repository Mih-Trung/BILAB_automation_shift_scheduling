# MVP Test Files

This folder contains manual fixtures for testing the full MVP flow:

```text
parse xlsx -> generate schedule -> export xlsx with 4 sheets
```

## Folder layout

```text
test_files/
  input/
    sample_original.xlsx
    sample_with_limited_group.xlsx
    sample_sparse_availability.xlsx
  outputs/
  expected/
```

## Test inputs

- `sample_original.xlsx`: copy of the real sample workbook.
- `sample_with_limited_group.xlsx`: same sample plus a `Limited` sheet with 6 employee IDs in `A4:A9`. The shared config reads `Limited!A4:A19`.
- `sample_sparse_availability.xlsx`: intentionally sparse availability to test uncovered/understaffed warnings.

All tests use the same shared config as the real module:

```text
config/default.yaml
```

## Run parse test

```bash
cd /home/grunt/personalProject/IEC_BILAB_calendar/BILAB_automation_shift_scheduling
.venv/bin/python -m bilab_shift_scheduling parse test_files/input/sample_original.xlsx
```

Expected summary:

```text
employees = 29
cells = 1015
unknown = 0
```

## Run full schedule test

```bash
.venv/bin/python -m bilab_shift_scheduling schedule test_files/input/sample_original.xlsx \
  --config config/default.yaml \
  --output test_files/outputs/Shift_scheduled_original.xlsx
```

Expected:

- Output file is created.
- Workbook has 4 sheets: `Lịch trực`, `Thống kê`, `Warnings`, `Log`.
- `Lịch trực` has shape `13 x 7`.
- `Log` has one header row plus trial rows.
- No assignment is placed on a busy cell.
- No shift has more than 3 people.

## Run limited group test

```bash
.venv/bin/python -m bilab_shift_scheduling schedule test_files/input/sample_with_limited_group.xlsx \
  --config config/default.yaml \
  --output test_files/outputs/Shift_scheduled_limited.xlsx
```

Expected:

- Output is created.
- Sheet `Thống kê` marks some employees as `is_limited = TRUE`.
- `limited_ids_configured = 6` and `limited_ids_matched = 6`.

## Run sparse availability test

```bash
.venv/bin/python -m bilab_shift_scheduling schedule test_files/input/sample_sparse_availability.xlsx \
  --config config/default.yaml \
  --output test_files/outputs/Shift_scheduled_sparse.xlsx
```

Expected:

- Output is still created.
- Sheet `Warnings` contains `uncovered_shift` and/or `understaffed_shift` rows.
