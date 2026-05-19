"""
excel_formatting — Output stage: openpyxl styling for reference table workbooks.

Responsibilities:
  - Apply conditional formatting (Q = light green, NQ = light red; qualifying-status
    and status-change column colors) to tract and city reference table worksheets.
  - Apply currency number formats to Median Family Income columns.
  - Set column widths, header row height, wrap-text alignment, and freeze panes.
  - Center-align QCT Status columns.
  - Convert the data range to an Excel Table with a minimal style (no row/column stripes).

All public functions accept an openpyxl Worksheet or a file path (apply_all_*).
They are called by the IO wrappers in reference_table_creation after writing the
initial Excel file via pandas.

Depends on:
  openpyxl  (PatternFill, CellIsRule, FormulaRule, Table, TableStyleInfo, etc.)

Used by:
  reference_table_creation.create_tracts_reference_table  (apply_all_excel_formatting)
  reference_table_creation.create_city_reference_table    (apply_all_city_excel_formatting)
"""

from typing import List, Dict, Optional
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.styles import PatternFill, Alignment
from openpyxl.formatting.rule import FormulaRule, CellIsRule
from openpyxl.utils import get_column_letter
from openpyxl import load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

# ---------- Excel Formatting Helpers ----------

def _hex_no_hash(hex_color: str) -> str:
    """Convert '#RRGGBB' -> 'RRGGBB' for openpyxl."""
    return hex_color.lstrip("#").upper()


def apply_reference_table_conditional_formatting(
    ws: Worksheet,
    year_prefixes: List[str],
    header_row: int = 1,
    data_start_row: int = 3,  # skip statewide row at 2
    light_green: str = "#EBF1DE",
    light_red: str = "#F2DCDB",
    qualifies_fill: str = "#92D050",
    in_grace_fill: str = "#99FF33",
    status_change_fills: Dict[str, str] | None = None,
) -> None:
    """
    Apply conditional formatting to the tract reference table worksheet.

    Formatting rules:
      - County, Census Tract: no formatting
      - Qualifying Status (YYYY Layer):
          * "Qualifies" -> qualifies_fill
          * "In grace period" -> in_grace_fill
      - Status Change column: uses status_change_fills mapping (no rule for "Qualification Status Unchanged")
      - For each year, color the 4-column block:
          (Median Family Income, MFI MOE, MFI Minus MOE, QCT Status)
        based on "QCT Status {year}" value in that row:
          * Q  -> light_green
          * NQ -> light_red

    Assumes headers are in header_row (typically 1).
    Assumes the StateWide row is row 2 and should be skipped (data_start_row=3).
    """
    # Default (colorblind-friendlier) palette for status change:
    # - Unchanged: no rule
    # - Positive: blue
    # - Grace escalation: yellow -> amber -> stronger warning
    if status_change_fills is None:
        status_change_fills = {
            "Newly Qualifying": "#95B3D7",      # blue
            "Entering Grace Period (Year 1)": "#EEDD88",       # pale yellow
            "Leaving Grace Period (Year 2)": "#EECC66",         # amber
            "Fully Not Qualifying": "#DDAA33", # stronger amber/orange
            # "Status Unchanged": no fill / no rule
        }

    max_row = ws.max_row
    if max_row < data_start_row:
        return  # nothing to format

    # Build header -> column index map
    header_map: Dict[str, int] = {}
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        header_map[str(cell.value).strip()] = cell.column

    # Compute dynamic header names
    y = int(year_prefixes[-1])
    qualifying_header = f"Qualifying Status ({y + 2} Layer)"
    status_change_header = f"Status Change: {y + 1} Layer to {y + 2} Layer"

    # ---------- Qualifying Status column ----------
    if qualifying_header in header_map:
        qcol_idx = header_map[qualifying_header]
        qcol_letter = get_column_letter(qcol_idx)
        q_range = f"{qcol_letter}{data_start_row}:{qcol_letter}{max_row}"

        ws.conditional_formatting.add(
            q_range,
            CellIsRule(
                operator="equal",
                formula=['"Qualifies"'],
                fill=PatternFill(
                    fill_type="solid",
                    start_color=_hex_no_hash(qualifies_fill),
                    end_color=_hex_no_hash(qualifies_fill),
                ),
            ),
        )
        ws.conditional_formatting.add(
            q_range,
            CellIsRule(
                operator="equal",
                formula=['"In grace period"'],
                fill=PatternFill(
                    fill_type="solid",
                    start_color=_hex_no_hash(in_grace_fill),
                    end_color=_hex_no_hash(in_grace_fill),
                ),
            ),
        )

    # ---------- Status Change column ----------
    if status_change_header not in header_map:
        raise KeyError(f"Missing status change header: '{status_change_header}'. "
                       f"Found headers: {list(header_map.keys())}")

    scol_idx = header_map[status_change_header]
    scol_letter = get_column_letter(scol_idx)
    s_range = f"{scol_letter}{data_start_row}:{scol_letter}{max_row}"

    for label, color in status_change_fills.items():
        ws.conditional_formatting.add(
            s_range,
            CellIsRule(
                operator="equal",
                formula=[f'"{label}"'],
                fill=PatternFill(
                    fill_type="solid",
                    start_color=_hex_no_hash(color),
                    end_color=_hex_no_hash(color),
                ),
            ),
        )

    # ---------- Year-bundle formatting (MFI/MOE/MFI-MOE/QCT Status) ----------
    green_fill = PatternFill(
        fill_type="solid",
        start_color=_hex_no_hash(light_green),
        end_color=_hex_no_hash(light_green),
    )
    red_fill = PatternFill(
        fill_type="solid",
        start_color=_hex_no_hash(light_red),
        end_color=_hex_no_hash(light_red),
    )

    for yr in year_prefixes:
        start_header = f"Median Family Income {yr}"
        end_header = f"QCT Status {yr}"  # also used as the status trigger cell
        if start_header not in header_map or end_header not in header_map:
            raise KeyError(f"Missing expected year headers for {yr}: '{start_header}' and/or '{end_header}'")

        start_idx = header_map[start_header]
        end_idx = header_map[end_header]
        start_letter = get_column_letter(start_idx)
        end_letter = get_column_letter(end_idx)
        status_letter = get_column_letter(end_idx)

        # Apply to the whole 4-column block for that year
        block_range = f"{start_letter}{data_start_row}:{end_letter}{max_row}"

        # Relative row (data_start_row), absolute column (status_letter)
        ws.conditional_formatting.add(
            block_range,
            FormulaRule(
                formula=[f'=${status_letter}{data_start_row}="Q"'],
                fill=green_fill,
            ),
        )
        ws.conditional_formatting.add(
            block_range,
            FormulaRule(
                formula=[f'=${status_letter}{data_start_row}="NQ"'],
                fill=red_fill,
            ),
        )


def apply_reference_table_number_formats(
    ws: Worksheet,
    year_prefixes: List[str],
    header_row: int = 1,
    data_start_row: int = 2,   
    currency_format: str = '"$"#,##0',  # currency, no decimals
) -> None:
    """
    Apply numeric formats to tract reference table columns.

    Currently formats as currency (no decimals) for, per year:
      - "Median Family Income {year}"
      - "Median Family Income MOE {year}"
      - "MFI Minus MOE {year}"

    Leaves:
      - County, Census Tract, status columns (Qualifying/Status Change/QCT Status) unchanged.

    Args:
        ws: Target worksheet.
        year_prefixes: Ordered list of years (oldest -> newest).
        header_row: Row number containing headers.
        data_start_row: First row of actual tract data (skip statewide row).
        currency_format: Excel number format string.
    """
    max_row = ws.max_row
    if max_row < data_start_row:
        return

    # Map header text -> column index
    header_map = {}
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        header_map[str(cell.value).strip()] = cell.column

    # Build list of currency column headers to format
    currency_headers: List[str] = []
    for yr in year_prefixes:
        currency_headers.extend(
            [
                f"Median Family Income {yr}",
                f"Median Family Income MOE {yr}",
                f"MFI Minus MOE {yr}",
            ]
        )

    missing = [h for h in currency_headers if h not in header_map]
    if missing:
        raise KeyError(f"Missing expected currency headers: {missing}")

    # Apply number formats down each column
    for h in currency_headers:
        col_idx = header_map[h]
        col_letter = get_column_letter(col_idx)
        for r in range(data_start_row, max_row + 1):
            cell = ws[f"{col_letter}{r}"]
            # Only format numeric cells (leave blanks/text alone)
            if isinstance(cell.value, (int, float)):
                cell.number_format = currency_format


def add_excel_table_minimal_style(
    ws: Worksheet,
    table_name: str = "TractsReferenceTable",
    header_row: int = 1,
) -> None:
    """
    Add an Excel Table to the populated range with an explicit minimal style:
      - TableStyleLight1
      - no row/column stripes

    This preserves table features (filter/sort dropdowns) while keeping styling neutral.
    """
    max_row = ws.max_row
    max_col = ws.max_column

    if max_row < header_row + 1 or max_col < 1:
        raise ValueError("Worksheet does not contain enough data to create a table.")

    top_left = f"A{header_row}"
    bottom_right = f"{get_column_letter(max_col)}{max_row}"
    table_ref = f"{top_left}:{bottom_right}"

    tab = Table(displayName=table_name, ref=table_ref)

    tab.tableStyleInfo = TableStyleInfo(
        name="TableStyleLight1",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=False,     # <- no banding
        showColumnStripes=False,  # <- no banding
    )

    ws.add_table(tab)




def apply_reference_table_layout(
    ws: Worksheet,
    year_prefixes: List[str],
    header_row: int = 1,
    county_width: float = 12,
    tract_width: float = 16,
    qualifying_width: float = 26,
    status_change_width: float = 29,
    default_width: float = 15,
    header_height: float = 54,
    freeze_panes_cell: str = "E3",  # freeze top 2 rows and first 4 cols
) -> None:
    """
    Apply layout formatting to the reference table worksheet:
      - fixed column widths for key columns
      - default width for all other columns
      - header row height + wrap text
      - freeze panes (default: top 2 rows + first 4 columns)

    Columns are identified by header text in `header_row`.
    """
    # Freeze top 2 rows and first 4 columns (A-D)
    ws.freeze_panes = freeze_panes_cell

    # Build header -> column index map
    header_map: Dict[str, int] = {}
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        header_map[str(cell.value).strip()] = cell.column

    y = int(year_prefixes[-1])
    qualifying_header = f"Qualifying Status ({y + 2} Layer)"
    status_change_header = f"Status Change: {y + 1} Layer to {y + 2} Layer"

    # Set header row height
    ws.row_dimensions[header_row].height = header_height

    # Wrap header text (top align reads nicely for wrapped headers)
    wrap_align = Alignment(wrap_text=True, vertical="top", horizontal="center")
    for cell in ws[header_row]:
        cell.alignment = wrap_align

    # Set default width for all existing columns
    for col_idx in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = default_width

    # Override widths for specific columns
    def _set_width(header: str, width: float) -> None:
        if header not in header_map:
            raise KeyError(f"Missing expected header for layout: '{header}'")
        col_letter = get_column_letter(header_map[header])
        ws.column_dimensions[col_letter].width = width

    _set_width("County", county_width)
    _set_width("Census Tract", tract_width)
    _set_width(qualifying_header, qualifying_width)
    _set_width(status_change_header, status_change_width)


def center_qct_status_columns(
    ws: Worksheet,
    year_prefixes: List[str],
    header_row: int = 1,
    data_start_row: int = 3,   # skip StateWide row by default
    end_row: Optional[int] = None,
) -> None:
    """
    Center-align the QCT Status columns for each year (e.g., 'QCT Status 2021').

    Args:
        ws: Target worksheet.
        year_prefixes: Ordered list of years (oldest -> newest).
        header_row: Row containing headers (used to locate columns by name).
        data_start_row: First row to apply alignment to (default skips StateWide row at row 2).
        end_row: Last row to apply alignment to. Defaults to ws.max_row.
    """
    if end_row is None:
        end_row = ws.max_row
    if end_row < data_start_row:
        return

    # header -> column index
    header_map: Dict[str, int] = {}
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        header_map[str(cell.value).strip()] = cell.column

    align = Alignment(horizontal="center", vertical="center")

    for yr in year_prefixes:
        header = f"QCT Status {yr}"
        if header not in header_map:
            raise KeyError(f"Missing expected header: '{header}'")

        col_letter = get_column_letter(header_map[header])

        for r in range(data_start_row, end_row + 1):
            cell = ws[f"{col_letter}{r}"]
            # Preserve any existing alignment settings except horiz/vert if you want:
            cell.alignment = align


def apply_all_excel_formatting(
    output_path: str,
    year_prefixes: List[str],
) -> None:
    wb = load_workbook(output_path)
    ws = wb.active

    # 1) Number formats
    apply_reference_table_number_formats(
        ws,
        year_prefixes=year_prefixes,
        header_row=1,
        data_start_row=2,
        currency_format='"$"#,##0',
    )

    # 2) Conditional formatting (your existing helper)
    apply_reference_table_conditional_formatting(
        ws,
        year_prefixes=year_prefixes,
        header_row=1,
        data_start_row=3,
        light_green="#EBF1DE",
        light_red="#F2DCDB",
        qualifies_fill="#92D050",
        in_grace_fill="#99FF33",
    )

    # 3) Apply column and row formatting
    apply_reference_table_layout(ws, year_prefixes=year_prefixes, header_row=1)

    # 4) Center Allign individual QCT Status Columns
    center_qct_status_columns(ws, year_prefixes=year_prefixes, header_row=1, data_start_row=3)

    # ) Convert to table
    add_excel_table_minimal_style(ws, table_name="TractsTable", header_row=1)

    wb.save(output_path)



# ------------------ CITY REFERENCE TABLE --------------------

# --- changes for CITY reference table conditional formatting ---
# Key differences vs tracts:
# 1) No Status Change column
# 2) Year blocks are: Population / Percent Poverty / Poverty MOE / City Qualifying Status
# 3) Year-block fill is driven by "City Qualifying Status {year}" (Q vs NQ)

def apply_city_reference_table_conditional_formatting(
    ws: Worksheet,
    year_prefixes: List[str],
    header_row: int = 1,
    data_start_row: int = 2,  # cities table typically has no statewide row; change if yours differs
    light_green: str = "#EBF1DE",
    light_red: str = "#F2DCDB",
    qualifies_fill: str = "#92D050",
    in_grace_fill: str = "#99FF33",
) -> None:
    """
    Apply conditional formatting to the city reference table worksheet.

    Formatting rules:
      - City Qualifying Status ({y+2} Layer):
          * "Qualifies"        -> qualifies_fill (solid green)
          * "In Grace Period"  -> in_grace_fill
          * "Does Not Qualify" -> no rule (default / no fill)
      - For each year, color the 4-column block:
          (Population, Percent Poverty, Poverty MOE, City Qualifying Status)
        based on the "City Qualifying Status {year}" value in that row:
          * Q  -> light_green
          * NQ -> light_red

    Notes:
      Unlike the tract table, the city table has no Status Change column and
      no StateWide summary row, so data_start_row defaults to 2.

    Args:
        ws: Target worksheet (already populated).
        year_prefixes: Ordered list of years (oldest -> newest).
        header_row: Row number containing column headers (default: 1).
        data_start_row: First row of city data (default: 2).
        light_green: Hex color for Q rows in year blocks.
        light_red: Hex color for NQ rows in year blocks.
        qualifies_fill: Hex color for "Qualifies" in the published-layer column.
        in_grace_fill: Hex color for "In Grace Period" in the published-layer column.

    Raises:
        KeyError: If any expected year-block header is missing from the worksheet.
    """
    max_row = ws.max_row
    if max_row < data_start_row:
        return

    # Build header -> column index map
    header_map: Dict[str, int] = {}
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        header_map[str(cell.value).strip()] = cell.column

    # Dynamic header names for the published layer column
    y = int(year_prefixes[-1])
    qualifying_header = f"City Qualifying Status ({y + 2} Layer)"

    # ---------- Published-layer Qualifying Status column ----------
    if qualifying_header in header_map:
        qcol_idx = header_map[qualifying_header]
        qcol_letter = get_column_letter(qcol_idx)
        q_range = f"{qcol_letter}{data_start_row}:{qcol_letter}{max_row}"

        ws.conditional_formatting.add(
            q_range,
            CellIsRule(
                operator="equal",
                formula=['"Qualifies"'],
                fill=PatternFill(
                    fill_type="solid",
                    start_color=_hex_no_hash(qualifies_fill),
                    end_color=_hex_no_hash(qualifies_fill),
                ),
            ),
        )
        ws.conditional_formatting.add(
            q_range,
            CellIsRule(
                operator="equal",
                formula=['"In Grace Period"'],
                fill=PatternFill(
                    fill_type="solid",
                    start_color=_hex_no_hash(in_grace_fill),
                    end_color=_hex_no_hash(in_grace_fill),
                ),
            ),
        )
        # Note: no rule for "Does Not Qualify" (leave default)

    # ---------- Year-bundle formatting (Population/Poverty/Poverty MOE/City Qualifying Status) ----------
    green_fill = PatternFill(
        fill_type="solid",
        start_color=_hex_no_hash(light_green),
        end_color=_hex_no_hash(light_green),
    )
    red_fill = PatternFill(
        fill_type="solid",
        start_color=_hex_no_hash(light_red),
        end_color=_hex_no_hash(light_red),
    )

    for yr in year_prefixes:
        start_header = f"Population {yr}"
        end_header = f"City Qualifying Status {yr}"  # also the trigger cell

        if start_header not in header_map or end_header not in header_map:
            raise KeyError(
                f"Missing expected city year headers for {yr}: '{start_header}' and/or '{end_header}'"
            )

        start_idx = header_map[start_header]
        end_idx = header_map[end_header]
        start_letter = get_column_letter(start_idx)
        end_letter = get_column_letter(end_idx)
        status_letter = get_column_letter(end_idx)

        # Apply to the whole 4-column block for that year
        block_range = f"{start_letter}{data_start_row}:{end_letter}{max_row}"

        ws.conditional_formatting.add(
            block_range,
            FormulaRule(
                formula=[f'=${status_letter}{data_start_row}="Q"'],
                fill=green_fill,
            ),
        )
        ws.conditional_formatting.add(
            block_range,
            FormulaRule(
                formula=[f'=${status_letter}{data_start_row}="NQ"'],
                fill=red_fill,
            ),
        )


def apply_all_city_excel_formatting(
    output_path: str,
    year_prefixes: List[str],
    *,
    header_row: int = 1,
    data_start_row: int = 2,  # cities sheet typically has no statewide row; change if needed
    table_name: str = "CitiesTable",
) -> None:
    """
    Open the exported city reference table workbook, apply conditional formatting and
    convert the data range into an Excel Table (minimal style), then save.

    Currently applies:
      1) City conditional formatting (year-block shading + published-layer qualifying column)
      2) Excel Table creation with minimal styling (no stripes)

    Args:
        output_path: Path to the Excel file already written via pandas/openpyxl.
        year_prefixes: Ordered list of years (oldest -> newest).
        header_row: Row index containing column headers.
        data_start_row: First row of data (row after header). Set to 3 if you later add a special row.
        table_name: Excel table name (must be unique within workbook).
    """
    wb = load_workbook(output_path)
    ws = wb.active

    # 1) Conditional formatting for city reference table
    apply_city_reference_table_conditional_formatting(
        ws,
        year_prefixes=year_prefixes,
        header_row=header_row,
        data_start_row=data_start_row,
        light_green="#EBF1DE",
        light_red="#F2DCDB",
        qualifies_fill="#92D050",
        in_grace_fill="#99FF33",
    )

    # 2) Convert to an Excel Table (minimal / no stripes)
    add_excel_table_minimal_style(
        ws,
        table_name=table_name,
        header_row=header_row
    )

    wb.save(output_path)
