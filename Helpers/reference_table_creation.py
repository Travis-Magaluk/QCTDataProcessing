# reference_table_creation_refactor.py

from __future__ import annotations

from typing import Dict, List
import pandas as pd
from typing import List, Dict, Optional
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.styles import PatternFill, Alignment
from openpyxl.formatting.rule import FormulaRule, CellIsRule
from openpyxl.utils import get_column_letter
from openpyxl import load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo



# ---------- Small pure helpers ----------

def rename_city_columns_prepare_for_merge(dataframe: pd.DataFrame, year: str) -> pd.DataFrame:
    """
    Rename raw city-level ACS columns to year-stamped, human-readable names.

    This is a pure helper function intended to be called prior to merging
    multiple years of city data. It preserves all data types and leaves
    any non-mapped columns unchanged.

    Column mapping:
      - S1701_C01_001E -> Population {year}
      - S1701_C03_001E -> Percent Poverty {year}
      - S1701_C03_001M -> Poverty MOE {year}
      - Total          -> Total Percent Poverty {year}

    Args:
        dataframe: City-level DataFrame with raw ACS column names.
        year: Year string used to suffix renamed columns (e.g. "2021").

    Returns:
        pd.DataFrame: DataFrame with selected columns renamed for safe merging.
    """
    rename_dictionary = {
        "S1701_C01_001E": f"Population {year}",
        "S1701_C03_001E": f"Percent Poverty {year}",
        "S1701_C03_001M": f"Poverty MOE {year}",
        "Total": f"Total Percent Poverty {year}",
    }
    return dataframe.rename(columns=rename_dictionary)


def rename_tract_columns_prepare_for_merge(dataframe: pd.DataFrame, year: str) -> pd.DataFrame:
    """
    Rename tract-level ACS columns to year-stamped, human-readable names for merging.

    This is a pure helper used before merging multiple years into a reference table.
    It renames (when present) the standard tract output columns to include the year:

      - B19113_001E  -> "Median Family Income {year}"
      - B19113_001M  -> "Median Family Income MOE {year}"
      - MFIminusMOE  -> "MFI Minus MOE {year}"
      - QCT_Status   -> "QCT Status {year}"

    Notes:
        - Columns not present in `dataframe` are ignored (pandas `rename` behavior).
        - The returned DataFrame preserves numeric types; only column labels change.

    Args:
        dataframe: Tract DataFrame for a single year (typically the output of tract processing).
        year: Year label to append to renamed columns (e.g., "2021").

    Returns:
        A new DataFrame with updated column names.
    """
    rename_dictionary = {
        "B19113_001E": f"Median Family Income {year}",
        "B19113_001M": f"Median Family Income MOE {year}",
        "MFIminusMOE": f"MFI Minus MOE {year}",
        "QCT_Status": f"QCT Status {year}",
    }
    return dataframe.rename(columns=rename_dictionary)


def add_layer_qualifying_status_column(
    df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Add a derived column describing the tract's eligibility status for the *published* layer year.

    Column name:
        "Qualifying Status ({y+2} Layer)" where y is the most recent year in `year_prefixes`
        (uses year_prefixes[-1], not max()).

    IMPORTANT:
        This classification uses ONLY the last three years of status values, even if more
        years exist in the reference table.

    Rules (based on last 3 years, oldest -> newest):
      - If most recent year is "Q": "Qualifies"
      - Else if last three years are all "NQ": "Does not qualify"
      - Else (most recent year is "NQ" and either of the prior two years is "Q"):
            "In grace period"

    Assumptions:
      - Per-year columns exist named: "QCT Status {year}"
      - Values are only "Q" or "NQ" (no NaN expected after preprocessing/monitoring).

    Args:
        df: Reference table containing per-year "QCT Status {year}" columns.
        year_prefixes: Ordered list of years (oldest -> newest). Must contain at least 3 years.

    Returns:
        Copy of df with the new "Qualifying Status (... Layer)" column appended.

    Raises:
        ValueError: If fewer than 3 years are provided (since you specified last-three-years only).
        KeyError: If any of the required "QCT Status {year}" columns are missing.
    """
    if len(year_prefixes) < 3:
        raise ValueError(
            "add_layer_qualifying_status_column requires at least 3 years in year_prefixes "
            "(uses last three years only)."
        )

    out = df.copy()
    

    # Published layer year = most recent ACS year + 2 (uses ordered list position, not max())
    published_year = int(year_prefixes[-1]) + 2
    
    new_col = f"Qualifying Status ({published_year} Layer)"
    
    # Use last three years ONLY
    years_to_use = year_prefixes[-3:]
    
    status_cols = [f"QCT Status {y}" for y in years_to_use]
    
    missing = [c for c in status_cols if c not in out.columns]
    
    if missing:
        raise KeyError(f"Missing required status columns: {missing}")

    def classify(row) -> str:
        s0, s1, s2 = (row[status_cols[0]], row[status_cols[1]], row[status_cols[2]])

        if s2 == "Q":
            return "Qualifies"

        # s2 is expected to be "NQ" for remaining cases
        if s0 == "NQ" and s1 == "NQ" and s2 == "NQ":
            return "Does Not Qualify"

        # If we got here, s2 == "NQ" and at least one of prior two years is "Q"
        return "In Grace Period"

    out[new_col] = out.apply(classify, axis=1)
    return out



def add_status_change_column(
    df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Add a derived "status change" column describing how a tract's eligibility changed
    from the previous published layer to the current published layer.

    Column name:
        "Status Change: {y+1} Layer to {y+2} Layer"
        where y is the most recent year in year_prefixes (uses year_prefixes[-1]).

    Data requirements:
        - year_prefixes must contain at least 4 years
        - df must contain per-year columns named: "QCT Status {year}" for each of the last 4 years.
        - Values must be "Q" or "NQ".

    IMPORTANT:
        This classification uses ONLY the last four years of status values (oldest -> newest):
            S1, S2, S3, S4  (S4 is the most recent year)

    Rules (based on last 4 years; S4 is newest):
      If S4 == "Q":
        - If S3 == "NQ": "Gained Qualification Status"
        - Else:          "Qualification Status Unchanged"

      If S4 == "NQ":
        - If S3 == "Q":  "Newly Disqualified (Grace)"
        - Else if S2 == "Q" and S3 == "NQ" and S4 == "NQ":
                         "In Grace Period (Year 2)"
        - Else if S1 == "Q" and S2 == "NQ" and S3 == "NQ" and S4 == "NQ":
                         "Fully Disqualified (After Grace)"
        - Else:          "Qualification Status Unchanged"

    Args:
        df: Reference table containing the per-year "QCT Status {year}" columns.
        year_prefixes: Ordered list of years (oldest -> newest). Must contain >= 4 years.

    Returns:
        Copy of df with the status change column appended.

    Raises:
        ValueError: If fewer than 4 years are provided.
        KeyError: If any required status columns are missing.
    """
    if len(year_prefixes) < 4:
        raise ValueError(
            "add_status_change_column requires at least 4 years in year_prefixes "
            "(uses last four years only)."
        )

    out = df.copy()

    # Use ordered list position (not max()) for stability.
    y = int(year_prefixes[-1])
    new_col = f"Status Change: {y + 1} Layer to {y + 2} Layer"

    years_to_use = year_prefixes[-4:]  # last four years only
    status_cols = [f"QCT Status {yr}" for yr in years_to_use]

    missing = [c for c in status_cols if c not in out.columns]
    if missing:
        raise KeyError(f"Missing required status columns: {missing}")

    s1_col, s2_col, s3_col, s4_col = status_cols  # oldest -> newest

    def classify(row) -> str:
        s1 = row[s1_col]
        s2 = row[s2_col]
        s3 = row[s3_col]
        s4 = row[s4_col]

        # Currently qualifying
        if s4 == "Q":
            if s3 == "NQ":
                return "Newly Qualifying"
            return "Status Unchanged"

        # Currently non-qualifying
        if s3 == "Q":
            return "Entering Grace Period (Year 1)"

        if s2 == "Q" and s3 == "NQ" and s4 == "NQ":
            return "Leaving Grace Period (Year 2)"

        if s1 == "Q" and s2 == "NQ" and s3 == "NQ" and s4 == "NQ":
            return "Fully Not Qualifying"

        return "Status Unchanged"

    out[new_col] = out.apply(classify, axis=1)
    return out


def reorder_tract_reference_table_columns(
    df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Reorder tract reference table columns into a consistent, stakeholder-friendly layout.

    Desired order:
      1) County
      2) Census Tract
      3) Qualifying Status ({y+2} Layer)
      4) Status Change: {y+1} Layer to {y+2} Layer
      5) For each year in year_prefixes (in order):
           - Median Family Income {year}
           - Median Family Income MOE {year}
           - MFI Minus MOE {year}
           - QCT Status {year}

    Notes:
      - This function is pure and does not modify the input df in-place.
      - If expected columns are missing, a KeyError is raised to surface upstream issues early.
      - Extra columns (not part of the desired layout) are appended at the end
        in their existing order.

    Args:
        df: The tract reference DataFrame with all expected columns present.
        year_prefixes: Ordered list of years (oldest -> newest).

    Returns:
        A new DataFrame with columns reordered.
    """
    out = df.copy()

    y = int(year_prefixes[-1])
    qualifying_col = f"Qualifying Status ({y + 2} Layer)"
    status_change_col = f"Status Change: {y + 1} Layer to {y + 2} Layer"

    base_cols = ["County", "Census Tract", qualifying_col, status_change_col]

    year_cols: List[str] = []
    for yr in year_prefixes:
        year_cols.extend(
            [
                f"Median Family Income {yr}",
                f"Median Family Income MOE {yr}",
                f"MFI Minus MOE {yr}",
                f"QCT Status {yr}",
            ]
        )

    desired = base_cols + year_cols

    missing = [c for c in desired if c not in out.columns]
    if missing:
        raise KeyError(f"Missing expected columns for reordering: {missing}")

    # Keep any additional columns (if present) at the end, preserving their current order.
    extras = [c for c in out.columns if c not in desired]

    return out[desired + extras]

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
            "Newly Qualifying": "#4477AA",      # blue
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
        data_start_row=3,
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

# ---------- City: build + format (pure) ----------

def build_city_reference_table(
    dfs_by_year: Dict[str, pd.DataFrame],
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Build a merged city reference table from already-loaded per-year city DataFrames.

    This is a pure transformation function (no file I/O). It takes a mapping of
    year -> processed city DataFrame and produces a single merged table.

    For each year, the per-year DataFrame is expected to include at least:
      - GEO_ID (join key)
      - NAME (place name, already cleaned)
      - S1701_C01_001E (population)
      - S1701_C03_001E (percent poverty estimate)
      - S1701_C03_001M (percent poverty margin of error)
      - Total (estimate + MOE)

    The function:
      1) Renames year-specific numeric columns using `rename_city_columns_prepare_for_merge`
         so each year’s values have distinct, year-labeled column names.
      2) Merges all years on GEO_ID using an outer join.
      3) Adds a per-year qualification flag column:
           'Qualify <year>' = "Q" if 'Total Percent Poverty <year>' >= 15.5 else "NQ"
      4) Consolidates NAME columns created during merges by backfilling across them,
         keeping a single NAME column.

    Notes / assumptions:
      - `year_prefixes` defines merge order and the naming of output columns.
      - Outer joins preserve cities that appear in some years but not others.
      - This function does not drop GEO_ID or rename NAME -> City; that is handled
        by the formatting/output-stage function.

    Args:
        dfs_by_year: Dictionary mapping year strings to per-year processed city DataFrames.
        year_prefixes: Ordered list of years to include (must exist as keys in dfs_by_year).

    Returns:
        pd.DataFrame: Merged city reference table. Contains GEO_ID, NAME, per-year
        renamed numeric columns, and per-year 'Qualify <year>' columns.
    """
    renamed: Dict[str, pd.DataFrame] = {
        year: rename_city_columns_prepare_for_merge(dfs_by_year[year].copy(), year)
        for year in year_prefixes
    }

    merged_df = renamed[year_prefixes[0]].copy()

    first_year = year_prefixes[0]

    # ensure numeric for qualify calc
    merged_df[f"Total Percent Poverty {first_year}"] = pd.to_numeric(
        merged_df[f"Total Percent Poverty {first_year}"], errors="coerce"
    )

    merged_df[f"Qualify {first_year}"] = merged_df[f"Total Percent Poverty {first_year}"].apply(
        lambda x: "Q" if pd.notna(x) and x >= 15.5 else "NQ"
    )

    for year in year_prefixes[1:]:
        merged_df = pd.merge(
            merged_df,
            renamed[year],
            on="GEO_ID",
            suffixes=("", f"_dup{year}"),
            how="outer",
        )

        merged_df[f"Total Percent Poverty {year}"] = pd.to_numeric(
            merged_df[f"Total Percent Poverty {year}"], errors="coerce"
        )

        merged_df[f"Qualify {year}"] = merged_df[f"Total Percent Poverty {year}"].apply(
            lambda x: "Q" if pd.notna(x) and x >= 15.5 else "NQ"
        )

    # Consolidate NAME columns
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    merged_df["NAME"] = merged_df[name_columns].bfill(axis=1).iloc[:, 0]
    merged_df = merged_df.drop(columns=name_columns[1:])

    return merged_df


def format_city_reference_table_for_excel(
    df: pd.DataFrame,
    year_prefixes: List[str],
    round_one_decimal: bool = True,
) -> pd.DataFrame:
    """
    Prepare a merged city reference table for export to Excel.

    This is a pure formatting/presentation function (no file I/O). It takes the
    merged DataFrame produced by `build_city_reference_table` and applies final
    structural tweaks for a clean Excel sheet.

    Typical responsibilities in this step include:
      - Renaming columns intended for display (e.g., NAME -> City)
      - Reordering columns if desired
      - Optionally dropping internal identifiers (e.g., GEO_ID) if not needed
      - Ensuring numeric values remain numeric (int/float), leaving number/currency
        formatting to Excel rather than converting values to strings

    IMPORTANT:
      - This function should NOT change the underlying meaning of the data.
      - If you choose to keep GEO_ID for traceability, you can skip dropping it.
      - If you later add Excel formatting rules (currency/commas/decimals), do that
        in Excel (or via openpyxl styling), not by converting numbers to strings here.

    Args:
        df: The merged city reference table produced by `build_city_reference_table`.
        year_prefixes: Ordered list of years included in the table (useful if you
            want to reorder columns in a year-consistent way).

    Returns:
        pd.DataFrame: A DataFrame suitable for writing to Excel, with cleaned
        display column names and numeric types preserved.
    """
    out = df.copy()

    # 1) Ensure population columns are numeric ints (nullable)
    population_columns = [col for col in out.columns if col.startswith("Population ")]
    for col in population_columns:
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("Int64")

    # 2) Ensure poverty columns are numeric floats
    poverty_like_prefixes = ("Percent Poverty ", "Poverty MOE ", "Total Percent Poverty ")
    poverty_columns = [c for c in out.columns if c.startswith(poverty_like_prefixes)]
    for col in poverty_columns:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    # 3) Optional: round poverty-related numeric columns to 1 decimal (still numeric)
    if round_one_decimal:
        out[poverty_columns] = out[poverty_columns].round(1)

    # 4) Rename and drop
    out.rename(columns={"NAME": "City"}, inplace=True)
    if "GEO_ID" in out.columns:
        out = out.drop(columns=["GEO_ID"])

    return out

# ---------- Tracts: build + format + statewide row (pure) ----------


def add_statewide_row(
    df: pd.DataFrame,
    year_prefixes: List[str],
    threshold_dictionary: Dict[str, int],
) -> pd.DataFrame:
    """
    Insert a 'StateWide' summary row at the top of the tract reference table.

    This function prepends a synthetic statewide row used as a reference
    threshold for eligibility comparisons.

    Behavior:
      - Sets County = "StateWide"
      - Sets Census Tract = "N/A"
      - For each year, populates:
          * Median Family Income {year}
          * Median Family Income MOE {year}
          * MFI Minus MOE {year}  ← NOTE: value is actually MFI + MOE
          * QCT Status {year} explanatory note

    IMPORTANT NAMING NOTE:
      The column labeled "MFI Minus MOE {year}" is intentionally populated
      with (MFI + MOE), not (MFI − MOE).

      This naming mismatch is deliberate and exists to preserve column
      alignment, merge stability, and formatting consistency with the
      per-tract data during concatenation and downstream Excel handling.

      The semantic distinction is intended to be clarified via a bolded
      note or annotation in the final Excel output.

    Numeric values are preserved as numeric types (no currency formatting).

    Args:
        df: Tract reference table without a statewide row.
        year_prefixes: Ordered list of years included in the table.
        threshold_dictionary: Dictionary containing "<year>_MFI" and
            "<year>_MOE" values.

    Returns:
        pd.DataFrame: Tract reference table with the statewide row inserted
        at the top.
    """
    y = int(year_prefixes[-1])
    qualifying_col = f"Qualifying Status ({y + 2} Layer)"
    status_change_col = f"Status Change: {y + 1} Layer to {y + 2} Layer"


    state_row = {col: None for col in df.columns}
    state_row["County"] = "StateWide"
    state_row["Census Tract"] = "N/A"
    state_row[qualifying_col] = "N/A"
    state_row[status_change_col] = "N/A"

    for year in year_prefixes:
        mfi = threshold_dictionary.get(f"{year}_MFI", 0)
        moe = threshold_dictionary.get(f"{year}_MOE", 0)

        state_row[f"Median Family Income {year}"] = mfi
        state_row[f"Median Family Income MOE {year}"] = moe
        state_row[f"MFI Minus MOE {year}"] = mfi + moe
        state_row[f"QCT Status {year}"] = (
            "← MFI + MOE"
        )

    state_df = pd.DataFrame([state_row])
    return pd.concat([state_df, df], ignore_index=True)

def build_tract_reference_table(
    dfs_by_year: Dict[str, pd.DataFrame],
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Build the merged tract reference table from already-loaded, per-year tract DataFrames.

    Pure function (no IO). This function:
      1) Renames per-year tract columns to year-specific names using
         `rename_tract_columns_prepare_for_merge` (e.g., "Median Family Income 2021",
         "QCT Status 2021", etc.).
      2) Outer-merges all years on GEO_ID (preserves tracts that appear in some years but not others).
      3) Consolidates duplicated NAME columns into a single NAME by taking the first non-null value
         across NAME-like columns.
      4) Extracts "Census Tract" and "County" from NAME via regex.
      5) Drops GEO_ID and NAME, and inserts the extracted fields at the front.

    Expected input (per year):
      - GEO_ID
      - NAME  (e.g. "Census Tract 12.34, Albany County, New York")
      - Columns required by `rename_tract_columns_prepare_for_merge`
        (typically: B19113_001E, B19113_001M, MFIminusMOE, QCT_Status)

    Args:
        dfs_by_year: Mapping of year -> processed tract DataFrame.
        year_prefixes: Ordered list of years (strings). Order determines merge order and the
            year suffixes applied by renaming.

    Returns:
        pd.DataFrame: Tract reference table with:
          - "Census Tract" and "County" as the first columns
          - Remaining columns as year-specific numeric fields (left numeric; no currency formatting)

    Notes:
        - If the NAME regex does not match a row, the extracted "Census Tract" / "County" values
          will be NaN for that row.
        - This function raises a KeyError if no NAME column is present after merge.
    """
    # 1) Rename columns per year
    renamed: Dict[str, pd.DataFrame] = {}
    for year in year_prefixes:
        df = dfs_by_year[year].copy()
        df = rename_tract_columns_prepare_for_merge(df, year)  # uses your existing helper
        renamed[year] = df

    # 2) Merge all years on GEO_ID (outer join)
    merged_df = renamed[year_prefixes[0]].copy()
    for year in year_prefixes[1:]:
        merged_df = pd.merge(
            merged_df,
            renamed[year],
            on="GEO_ID",
            how="outer",
            suffixes=("", f"_dup{year}"),
        )

    # 3) Consolidate NAME columns (take first non-null across NAME-like columns)
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    if not name_columns:
        raise KeyError("Expected at least one NAME column after merge, found none.")

    merged_df["NAME"] = merged_df[name_columns].bfill(axis=1).iloc[:, 0]
    merged_df = merged_df.drop(columns=[c for c in name_columns if c != "NAME"])


    # 3.5) Forward-Fill missing QCT Status across years (oldest -> newest)
    # Only fills NaN procuded by the outer merge; no backfill
    qct_status_cols = [f"QCT Status {year}" for year in year_prefixes]
    missing_cols = [c for c in qct_status_cols if c not in merged_df.columns]
    if missing_cols:
        raise KeyError(f"Missing required QCT Status Columns for forward fill: {missing_cols}")

    merged_df[qct_status_cols] = merged_df[qct_status_cols].ffill(axis=1)


    # 4) Extract Census Tract and County
    extracted = merged_df["NAME"].astype(str).str.extract(
        r"Census Tract (\d+\.?\d*)\s*[;,:-]\s*([^,]+) County"
    )
    extracted.columns = ["Census Tract", "County"]

    # 5) Drop GEO_ID and NAME; insert extracted fields first
    if "GEO_ID" not in merged_df.columns:
        raise KeyError("Expected GEO_ID column in merged_df before dropping.")

    merged_df = merged_df.drop(columns=["NAME", "GEO_ID"])

    merged_df.insert(0, "Census Tract", extracted["Census Tract"])
    merged_df.insert(0, "County", extracted["County"].astype("string"))
    
    # 6) Add column for Qualifying Status
    merged_df = add_layer_qualifying_status_column(
        merged_df,
        year_prefixes=year_prefixes,
    )    

    # 7) Add column for Status Change
    merged_df = add_status_change_column(
        merged_df, 
        year_prefixes=year_prefixes
    )

    return merged_df


def format_tract_reference_table_for_excel(
    df: pd.DataFrame,
    year_prefixes: List[str],
    threshold_dictionary: Dict[str, int],
) -> pd.DataFrame:
    """
    Final enrichment step for the tracts reference table.

    Responsibilities:
      - Insert a statewide threshold summary row at the top of the table
      - Preserve numeric types (no currency or string formatting)

    Expects:
      - A tract reference table produced by `build_tract_reference_table`
        (no statewide row yet, numeric columns intact)

    Returns:
      - A DataFrame identical to the input, with an additional
        'StateWide' row prepended.
    """
    out = df.copy()

    # reorder after you've added qualifying + status change columns
    out = reorder_tract_reference_table_columns(out, year_prefixes=year_prefixes)
    
    out = add_statewide_row(
        out,
        year_prefixes=year_prefixes,
        threshold_dictionary=threshold_dictionary,
    )
    return out


# ---------- IO wrappers (thin) ----------

def create_city_reference_table(
    year_prefixes: List[str],
    input_directory: str,
    output_directory: str,
    output_filename: str,
) -> pd.DataFrame:
    """
    Create the city reference table and write it to an Excel file.

    This is a thin I/O wrapper that orchestrates the workflow:
      1) Read per-year processed city CSVs from disk into DataFrames
      2) Build the merged city reference table (pure transform)
      3) Apply final formatting for Excel (pure transform)
      4) Write the final DataFrame to an Excel file

    This design intentionally keeps I/O separate from transformations to make
    unit tests simpler and faster:
      - `build_city_reference_table` and `format_city_reference_table_for_excel`
        can be tested with in-memory DataFrames.
      - This wrapper can be tested with temporary directories/files.

    Args:
        year_prefixes: Ordered list of years to include (e.g., ["2020", "2021", "2022"]).
        input_directory: Directory (or prefix path) containing per-year CSV files.
            Each file is expected at: f"{input_directory}{year}.csv"
        output_directory: Directory where the Excel file will be written.
        output_filename: Name of the Excel file to write (e.g., "CityReference.xlsx").

    Returns:
        pd.DataFrame: The final reference table written to Excel.
    """
    csv_files = [f"{input_directory}{year}.csv" for year in year_prefixes]
    dfs_by_year = {year_prefixes[i]: pd.read_csv(csv_files[i]) for i in range(len(year_prefixes))}

    merged = build_city_reference_table(dfs_by_year=dfs_by_year, year_prefixes=year_prefixes)
    formatted = format_city_reference_table_for_excel(merged, year_prefixes=year_prefixes)

    formatted.to_excel(f"{output_directory}{output_filename}", index=False, engine="openpyxl")
    return formatted

def create_tracts_reference_table(
    year_prefixes: List[str],
    input_directory: str,
    output_directory: str,
    output_filename: str,
    threshold_dictionary: Dict[str, int],
) -> pd.DataFrame:
    """
    IO wrapper that builds the tract-level reference table and writes it to Excel.

    This function orchestrates file IO while delegating all transformation
    logic to pure helper functions.

    Workflow:
      1) Read per-year processed tract CSVs into dfs_by_year
         (each CSV is expected to contain GEO_ID, NAME, and per-year tract metrics)
      2) build_tract_reference_table (pure: merge + extract tract/county)
      3) format_tract_reference_table_for_excel
         (pure: inserts statewide threshold row; preserves numeric types)
      4) Write the final table to Excel

    Args:
        year_prefixes: Ordered list of years corresponding to input CSV files.
        input_directory: Directory containing per-year tract CSVs.
        output_directory: Directory where the Excel file will be written.
        output_filename: Name of the output Excel file.
        threshold_dictionary: Dictionary containing state-level MFI and MOE values
            keyed as "<year>_MFI" and "<year>_MOE".

    Returns:
        pd.DataFrame: Final tract reference table including the statewide row,
        with numeric columns preserved for downstream Excel formatting.

    Raises:
        FileNotFoundError: If any expected input CSV file is missing.
    """
    csv_files = [f"{input_directory}{year}.csv" for year in year_prefixes]
    dfs_by_year = {
        year_prefixes[i]: pd.read_csv(csv_files[i])
        for i in range(len(year_prefixes))
    }

    merged = build_tract_reference_table(
        dfs_by_year=dfs_by_year,
        year_prefixes=year_prefixes,
    )

    formatted = format_tract_reference_table_for_excel(
        merged,
        year_prefixes=year_prefixes,
        threshold_dictionary=threshold_dictionary,
    )

    formatted.to_excel(
        f"{output_directory}{output_filename}",
        index=False,
        engine="openpyxl",
    )

    # Re-open and apply conditional formatting
    apply_all_excel_formatting(
        output_path=f"{output_directory}{output_filename}", 
        year_prefixes=year_prefixes
    )
    
    return formatted
