# Design Decisions

This document captures the non-obvious design choices behind the QCT Data Processing pipeline — the "why" behind decisions that aren't visible from reading the code alone. It is meant for future maintainers (and curious reviewers) who want to understand the reasoning behind the architecture.

---

## 1. Pure transforms vs. IO wrappers

**Decision:** Every processing module is split into pure DataFrame-in/DataFrame-out transform functions and thin IO wrappers that handle reading and writing files.

**Why:**
- The transformation logic is where the domain rules live (qualification threshold, grace-period rules, status-change codes). Keeping it pure means it can be tested exhaustively with in-memory fixtures, with no temporary directories or fixtures of CSV files to maintain.
- The IO wrappers are small enough to be tested separately for plumbing concerns (correct filenames, overwrite behavior, looping over years) without re-testing transformation correctness.
- A new contributor reading `transform_tract_df` sees the business rule directly, without file-handling code obscuring it.

**Trade-off:** Slightly more functions to navigate. The benefit pays back the first time a transformation rule is questioned or a new edge case has to be added.

See `tests/README.md` for how this is reflected in the `test_*_pure.py` / `test_*_io.py` split.

---

## 2. Three-year window for qualification status

**Decision:** Layer-level qualifying status (`Qualifies` / `In Grace Period` / `Does Not Qualify`) is computed using exactly the **last three** ACS data years, even when more years are present in the reference table.

**Why:**
- The federal QCT regulation grants a two-year grace period after a tract drops out of qualification. Three consecutive years of status is the minimum window required to distinguish "currently qualifying," "in grace period," and "fully expired."
- Using only three years (rather than all available history) keeps the rule stable as new years are added: appending a new year shifts the window forward rather than changing the meaning of historical statuses.

**Where this lives:** `add_layer_qualifying_status_column` in `Helpers/reference_table_creation.py`.

---

## 3. Four-year window for status-change labels

**Decision:** The "Status Change" column on the reference table (Newly Qualifying / Entering Grace Period / Leaving Grace Period / Fully Not Qualifying / Status Unchanged) uses the **last four** years.

**Why:**
- Three years is enough to decide *current* status. Four years is the minimum needed to distinguish between "Entering Grace Period (Year 1)" and "Leaving Grace Period (Year 2)" — these labels describe a transition relative to the prior layer, which itself depends on the three-year window.
- The label set is built specifically for the human-readable Excel reference tables used in communication with applicants and stakeholders, so it intentionally encodes the *narrative* of how a tract is changing, not just its current state.

**Where this lives:** `add_status_change_column` in `Helpers/reference_table_creation.py`. See `Helpers/HELPERS.md` for the full label table.

---

## 4. `Qualifies_Until = Last_Year + 5`

**Decision:** The `Qualifies_Until` column is computed as the most recent qualifying ACS data year plus five.

**Why:**
- ACS 5-Year Estimates are released roughly two years after their reference period (data year *Y* → published layer *Y+2*).
- The federal grace period adds another two layer-years of eligibility after a tract drops to NQ.
- `+5` captures both lags together (`+2` publication lag, `+3` to span the publication year plus the two grace-period layers), so the value can be read directly as "the last published layer year on which this tract remains eligible if its status does not change again."

Encoding both lags in a single derived column avoids forcing every downstream consumer to recompute the eligibility window themselves.

**Where this lives:** `add_x_years` and the Stage 2 transforms in `Helpers/csv_combining_process.py`.

---

## 5. StateWide row as the first row of the tract reference table

**Decision:** A synthetic "StateWide" row is prepended to the tract reference table. Its `MFI Minus MOE {year}` cell contains `MFI + MOE` (the qualification threshold), **not** `MFI − MOE`.

**Why:**
- Reviewers needed the qualification threshold visible alongside each tract's `MFI − MOE` value to see, at a glance, which side of the threshold a tract falls on.
- Putting the threshold in the same column as the per-tract value lets the Excel conditional formatting compare cells directly, without a separate threshold column to maintain.

**Trade-off:** The column name is technically wrong for that one row. An annotation is added to the Excel output, and the row's row-label is manually corrected after export. This is an intentional, documented compromise rather than a bug.

**Where this lives:** `add_statewide_row` in `Helpers/reference_table_creation.py`.

---

## 6. Reference tables decoupled from Stage 2 status pipeline

**Decision:** `reference_table_creation.py` does **not** import `value_column_processing` directly. Threshold values are passed in via a `threshold_dictionary` argument, and the city qualification rule (`Total Percent Poverty ≥ 15.5 AND population < 1M`) is inlined.

**Why:**
- Reference tables are the *human-readable* artifact for communication; the Stage 2 status pipeline produces the *machine-readable* artifact for ArcGIS. They serve different consumers, change for different reasons, and should not share implementation by accident.
- Passing the threshold dictionary in means a reviewer can override or back-test threshold values without touching shared utility code.

**Trade-off:** A small amount of duplicated knowledge about the city qualification rule. The rule has been stable for years; if it ever becomes year-dependent, `build_city_reference_table` is the single function to refactor.

---

## 7. Forward-fill missing yearly statuses

**Decision:** When per-year files are outer-joined and some tracts are missing in some years, the QCT Status columns are **forward-filled** across years — never backfilled.

**Why:**
- A tract that doesn't appear in year *Y*'s ACS release is treated as carrying forward its prior status, not retroactively gaining a status it never had.
- Backfilling would let a future qualification leak backwards into a layer year where the tract was not yet qualified — a correctness bug that would silently inflate eligibility counts in older layers.

**Where this lives:** `build_tract_reference_table` in `Helpers/reference_table_creation.py`; behavior verified by `test_csv_combining_process_pure.py`.

---

## 8. Excel formatting via openpyxl, applied post-write

**Decision:** Reference tables are written to Excel via pandas first, then re-opened with openpyxl to apply conditional formatting, number formats, column widths, freeze panes, and table styling.

**Why:**
- pandas' Excel writers handle the bulk data write efficiently but do not expose the full openpyxl formatting API.
- Splitting "write data" from "apply formatting" keeps the IO wrappers focused and lets the formatting module be tested independently against a known-good worksheet.

**Trade-off:** The Excel file is opened twice during generation. For the scale of this project (hundreds to low-thousands of rows), the cost is negligible.

**Where this lives:** `Helpers/excel_formatting.py`, invoked from the `create_*_reference_table` IO wrappers.

---

## 9. Notebooks as the orchestration layer

**Decision:** The pipeline is driven from Jupyter notebooks (one per stage), not a CLI or a single `main.py`.

**Why:**
- The annual processing cycle involves human review at multiple points: confirming the new year's MFI / MOE threshold, spot-checking the per-year output, and reviewing the reference tables before handoff. Notebooks make these review points natural cell boundaries.
- The notebooks double as a record of *what was run for which layer year* — the executed cells in a saved notebook are themselves an audit trail.
- All real logic lives in `Helpers/`; the notebooks are thin orchestration. A future migration to a CLI or scheduled job would not require rewriting the transforms.

---

## 10. ArcGIS handoff boundary

**Decision:** This pipeline stops at producing CSVs. Spatial intersections (tracts × city boundaries × historic districts) are performed downstream in ArcGIS by GIS staff.

**Why:**
- The GIS team owns the authoritative geospatial layers and the publication workflow. Reproducing that work in Python would duplicate infrastructure they already maintain, and would force this pipeline to take on a dependency on geospatial libraries it does not otherwise need.
- The CSV handoff is a clean, stable interface: this side owns "which tracts/cities qualify and why," the GIS side owns "where they are on the map."
- A practical constraint reinforces this boundary: the agency's IT environment does not permit installing arbitrary Python packages on managed workstations. Libraries like `geopandas`, `shapely`, and `fiona` (which would be the natural Python tools for spatial intersection work) are not available here, so doing the spatial step in Python is not an option even if it were architecturally desirable. Keeping the pipeline limited to `pandas`, `numpy`, and `openpyxl` ensures it can be run on a standard agency machine without administrative intervention.

The `SQL/` directory contains the spatial overlay queries used downstream, kept here for reference and version history.
