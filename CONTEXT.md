# Scheduling Context

## Input format chosen

Primary input format: `.xlsx`.

Reason:

- Availability is encoded by cell background color, not by text.
- `.csv` / `.tsv` lose background color, so they cannot represent rảnh/bận correctly unless a separate export convention is added.
- `.pdf` is worse for structured extraction and would make color/table parsing fragile.
- `.html` may preserve color but depends heavily on export style and class names.
- `.ods` can preserve color, but Python support is less direct here than reading `.xlsx` XML.

Therefore, `.xlsx` is the safest format for the current data source.

## Confirmed input structure

- Sheet: `Khảo sát`
- Range: `A4:AJ32`
- `A4:A32`: `employee_id`; keep the whole cell value as ID, do not split name/phone.
- `B4:AJ32`: availability matrix.
- `B:AJ` = `7 days × 5 shifts`.
- Days: `T2, T3, T4, T5, T6, T7, CN`.
- Column mapping:

```python
relative_col = excel_col_index - col_index("B")
day = DAYS[relative_col // 5]
shift = relative_col % 5 + 1
```

## Color rules

- Green = available: `FF00FF00` / `00FF00`
- Red = busy: `FFFF0000` / `FF0000`
- Workbook theme colors must be resolved. In the sample file, `theme:5` resolves to `FF0000`, therefore it is busy.
- Unknown colors should produce warnings and default to busy/unavailable.

## Scheduler MVP subset

The parser keeps all 7 days and 5 shifts. The scheduler MVP should only consume:

- Days: `T2` to `T7`
- Shifts: `1` to `4`

That gives `6 × 4 = 24` required shift slots.
