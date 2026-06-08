from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .models import AvailabilityCell, EmployeeAvailability, ParsedAvailability, ParseWarning

SHEET_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = {"pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
DRAWING_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

DEFAULT_DAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
DEFAULT_AVAILABLE_COLORS = {"FF00FF00", "00FF00"}
DEFAULT_BUSY_COLORS = {"FFFF0000", "FF0000"}


def parse_availability_xlsx(
    path: str | Path,
    *,
    sheet_name: str = "Khảo sát",
    employee_id_col: str = "A",
    first_shift_col: str = "B",
    first_data_row: int = 4,
    last_data_row: int = 32,
    days: list[str] | None = None,
    shifts_per_day: int = 5,
    available_colors: set[str] | None = None,
    busy_colors: set[str] | None = None,
    unknown_default_available: bool = False,
) -> ParsedAvailability:
    days = days or DEFAULT_DAYS
    available_colors = _normalize_colors(available_colors or DEFAULT_AVAILABLE_COLORS)
    busy_colors = _normalize_colors(busy_colors or DEFAULT_BUSY_COLORS)

    workbook = _read_workbook(Path(path))
    target = workbook.sheet_targets[sheet_name]
    cells = _read_sheet_cells(workbook.archive, target, workbook.shared_strings)

    employee_col_idx = col_to_index(employee_id_col)
    first_shift_col_idx = col_to_index(first_shift_col)
    expected_shift_cols = len(days) * shifts_per_day
    last_shift_col_idx = first_shift_col_idx + expected_shift_cols - 1

    parsed_cells: list[AvailabilityCell] = []
    employees: list[EmployeeAvailability] = []
    warnings: list[ParseWarning] = []

    for row_idx in range(first_data_row, last_data_row + 1):
        employee_id = str(cells.get((row_idx, employee_col_idx), {}).get("value", "")).strip()
        if not employee_id:
            warnings.append(ParseWarning(index_to_cell(employee_col_idx, row_idx), "Missing employee_id"))
            continue

        employee = EmployeeAvailability(employee_id=employee_id)

        for col_idx in range(first_shift_col_idx, last_shift_col_idx + 1):
            relative_col = col_idx - first_shift_col_idx
            day = days[relative_col // shifts_per_day]
            shift = relative_col % shifts_per_day + 1
            cell_ref = index_to_cell(col_idx, row_idx)
            style_idx = int(cells.get((row_idx, col_idx), {}).get("style", 0))
            raw_color, resolved_color = workbook.resolve_fill_color(style_idx)
            normalized = normalize_color(resolved_color or raw_color)

            if normalized in available_colors:
                status = "available"
                available = True
            elif normalized in busy_colors:
                status = "busy"
                available = False
            else:
                status = "unknown"
                available = unknown_default_available
                warnings.append(
                    ParseWarning(
                        cell_ref=cell_ref,
                        message="Unknown availability fill color; using default availability",
                        raw_color=raw_color,
                        resolved_color=resolved_color,
                    )
                )

            availability_cell = AvailabilityCell(
                employee_id=employee_id,
                day=day,
                shift=shift,
                available=available,
                status=status,
                cell_ref=cell_ref,
                raw_color=raw_color,
                resolved_color=resolved_color,
            )
            employee.availability.setdefault(day, {})[shift] = availability_cell
            parsed_cells.append(availability_cell)

        employees.append(employee)

    workbook.archive.close()
    return ParsedAvailability(
        sheet_name=sheet_name,
        employees=employees,
        cells=parsed_cells,
        warnings=warnings,
        days=days,
        shifts_per_day=shifts_per_day,
    )


class _WorkbookData:
    def __init__(
        self,
        archive: zipfile.ZipFile,
        sheet_targets: dict[str, str],
        shared_strings: list[str],
        fill_colors: list[tuple[str | None, str | None]],
        style_fill_ids: list[int],
        theme_colors: dict[int, str],
    ) -> None:
        self.archive = archive
        self.sheet_targets = sheet_targets
        self.shared_strings = shared_strings
        self.fill_colors = fill_colors
        self.style_fill_ids = style_fill_ids
        self.theme_colors = theme_colors

    def resolve_fill_color(self, style_idx: int) -> tuple[str | None, str | None]:
        if style_idx >= len(self.style_fill_ids):
            return None, None
        fill_id = self.style_fill_ids[style_idx]
        if fill_id >= len(self.fill_colors):
            return None, None
        raw_type, raw_value = self.fill_colors[fill_id]
        if raw_type == "rgb":
            return raw_value, raw_value
        if raw_type == "theme" and raw_value is not None:
            theme_idx = int(raw_value)
            resolved = self.theme_colors.get(theme_idx)
            return f"theme:{theme_idx}", resolved
        return raw_value, raw_value


def _read_workbook(path: Path) -> _WorkbookData:
    archive = zipfile.ZipFile(path)
    sheet_targets = _read_sheet_targets(archive)
    shared_strings = _read_shared_strings(archive)
    fill_colors, style_fill_ids = _read_styles(archive)
    theme_colors = _read_theme_colors(archive)
    return _WorkbookData(archive, sheet_targets, shared_strings, fill_colors, style_fill_ids, theme_colors)


def _read_sheet_targets(archive: zipfile.ZipFile) -> dict[str, str]:
    workbook_xml = ET.fromstring(archive.read("xl/workbook.xml"))
    rels_xml = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    rid_to_target = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_xml.findall("pr:Relationship", REL_NS)}
    sheet_targets: dict[str, str] = {}
    for sheet in workbook_xml.findall("a:sheets/a:sheet", SHEET_NS):
        target = rid_to_target[sheet.attrib[REL_ID]].lstrip("/")
        if target.startswith("worksheets/"):
            target = "xl/" + target
        elif not target.startswith("xl/"):
            target = "xl/" + target
        sheet_targets[sheet.attrib["name"]] = target
    return sheet_targets


def _read_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.findall(".//a:t", SHEET_NS)) for si in root.findall("a:si", SHEET_NS)]


def _read_styles(archive: zipfile.ZipFile) -> tuple[list[tuple[str | None, str | None]], list[int]]:
    root = ET.fromstring(archive.read("xl/styles.xml"))
    fill_colors: list[tuple[str | None, str | None]] = []
    for fill in root.findall("a:fills/a:fill", SHEET_NS):
        pattern_fill = fill.find("a:patternFill", SHEET_NS)
        fg = pattern_fill.find("a:fgColor", SHEET_NS) if pattern_fill is not None else None
        if fg is None:
            fill_colors.append((None, None))
        elif "rgb" in fg.attrib:
            fill_colors.append(("rgb", fg.attrib["rgb"]))
        elif "theme" in fg.attrib:
            fill_colors.append(("theme", fg.attrib["theme"]))
        else:
            fill_colors.append((None, None))
    style_fill_ids = [int(xf.attrib.get("fillId", "0")) for xf in root.findall("a:cellXfs/a:xf", SHEET_NS)]
    return fill_colors, style_fill_ids


def _read_theme_colors(archive: zipfile.ZipFile) -> dict[int, str]:
    theme_files = [name for name in archive.namelist() if name.startswith("xl/theme/") and name.endswith(".xml")]
    if not theme_files:
        return {}
    root = ET.fromstring(archive.read(theme_files[0]))
    color_scheme = root.find(".//" + DRAWING_NS + "clrScheme")
    if color_scheme is None:
        return {}
    colors: dict[int, str] = {}
    for idx, color_node in enumerate(list(color_scheme)):
        srgb = color_node.find(".//" + DRAWING_NS + "srgbClr")
        sys = color_node.find(".//" + DRAWING_NS + "sysClr")
        if srgb is not None:
            colors[idx] = srgb.attrib["val"]
        elif sys is not None:
            colors[idx] = sys.attrib.get("lastClr", sys.attrib.get("val", ""))
    return colors


def _read_sheet_cells(archive: zipfile.ZipFile, target: str, shared_strings: list[str]) -> dict[tuple[int, int], dict[str, str | int]]:
    root = ET.fromstring(archive.read(target))
    cells: dict[tuple[int, int], dict[str, str | int]] = {}
    for cell in root.findall(".//a:sheetData/a:row/a:c", SHEET_NS):
        col_idx, row_idx = split_cell_ref(cell.attrib["r"])
        cell_type = cell.attrib.get("t")
        style_idx = int(cell.attrib.get("s", "0"))
        value_node = cell.find("a:v", SHEET_NS)
        value = value_node.text if value_node is not None and value_node.text is not None else ""
        if cell_type == "s" and value != "":
            value = shared_strings[int(value)]
        elif cell_type == "inlineStr":
            value = "".join(t.text or "" for t in cell.findall(".//a:t", SHEET_NS))
        cells[(row_idx, col_idx)] = {"value": value or "", "style": style_idx}
    return cells


def read_xlsx_range_values(path: str | Path, sheet_name: str, range_ref: str) -> list[str]:
    workbook = _read_workbook(Path(path))
    try:
        target = workbook.sheet_targets[sheet_name]
        cells = _read_sheet_cells(workbook.archive, target, workbook.shared_strings)
        start_ref, end_ref = range_ref.split(":", 1) if ":" in range_ref else (range_ref, range_ref)
        start_col, start_row = split_cell_ref(start_ref)
        end_col, end_row = split_cell_ref(end_ref)
        values: list[str] = []
        for row_idx in range(start_row, end_row + 1):
            for col_idx in range(start_col, end_col + 1):
                value = str(cells.get((row_idx, col_idx), {}).get("value", "")).strip()
                if value:
                    values.append(value)
        return values
    finally:
        workbook.archive.close()


def normalize_color(color: str | None) -> str | None:
    if color is None:
        return None
    color = color.strip().upper()
    if color.startswith("#"):
        color = color[1:]
    if len(color) == 6:
        return color
    if len(color) == 8 and color.startswith("FF"):
        return color
    return color


def _normalize_colors(colors: set[str]) -> set[str]:
    return {color for color in (normalize_color(c) for c in colors) if color is not None}


def col_to_index(col: str) -> int:
    result = 0
    for char in col.upper():
        if not "A" <= char <= "Z":
            raise ValueError(f"Invalid Excel column: {col}")
        result = result * 26 + ord(char) - 64
    return result


def index_to_col(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def index_to_cell(col_idx: int, row_idx: int) -> str:
    return f"{index_to_col(col_idx)}{row_idx}"


def split_cell_ref(cell_ref: str) -> tuple[int, int]:
    match = re.fullmatch(r"([A-Z]+)(\d+)", cell_ref)
    if not match:
        raise ValueError(f"Invalid cell reference: {cell_ref}")
    return col_to_index(match.group(1)), int(match.group(2))
