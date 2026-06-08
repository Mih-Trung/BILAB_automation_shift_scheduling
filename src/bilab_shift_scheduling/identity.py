from __future__ import annotations


def normalize_employee_id(employee_id: str) -> str:
    """Normalize employee IDs for matching across copied workbook cells.

    The application still preserves the original employee_id for display, but
    matching limited-group IDs should tolerate trailing spaces, CRLF vs LF, and
    extra spaces around each line.
    """

    lines = str(employee_id).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.strip() for line in lines if line.strip())
