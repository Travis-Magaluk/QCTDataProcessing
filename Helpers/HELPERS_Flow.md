# Helpers — Call Flow Diagrams

Visual call graphs for the major public entry-point functions used by the workflow notebooks. Each diagram shows:

- The **IO wrapper** (top-level entry, with file I/O).
- The **pure transforms** it delegates to.
- Any **`value_column_processing` helpers** invoked along the way.
- **Inputs** and **outputs** at the boundaries.

These are call-graph level, not line-by-line. They are intended to help new developers locate the right function to read; the source remains the source of truth.

> **Legend**
> - Rectangles = functions
> - Cylinders = files on disk
> - Dashed arrows = "calls" relationships
> - Solid arrows = data flow

---

## `process_tract_data_multi`

**Module:** `acs_data_processing.py`
**Called from:** `census_tract_data_processing.ipynb` (Stage 1 — Tracts)
**Purpose:** For each year supplied, read the raw ACS B19113 CSV, compute that year's qualification threshold, clean and transform the data, and write `Tracts-{year}.csv`.

```mermaid
flowchart TD
    NB["census_tract_data_processing.ipynb<br/>Stage 1 call"]
    NB --> PTM["process_tract_data_multi(years, input_dir, output_dir, threshold_dict)<br/><i>IO wrapper — loops over years</i>"]

    RAW[("Raw_Data/ACS_Tracts/<br/>ACSDT5Y{year}.B19113-Data.csv")]
    RAW -.read.-> PTM

    PTM -.calls.-> GTY["get_threshold_for_year(year, threshold_dict)<br/><i>thin wrapper</i>"]
    GTY -.delegates.-> DTBY["value_column_processing.<br/>determine_threshold_by_year<br/><i>computes MFI + MOE for year</i>"]

    PTM -.calls.-> TTD["transform_tract_df(raw, threshold)<br/><i>pure transform</i><br/>• drops metadata rows<br/>• keeps GEO_ID, NAME, B19113_001E/M<br/>• computes MFIminusMOE<br/>• assigns QCT_Status (Q / NQ)"]

    TTD --> OUT[("Processed_Data/Tracts/<br/>Tracts-{year}.csv")]
    PTM -.write.-> OUT
```

**Key contract:** `process_tract_data_multi` handles all file I/O and looping. `transform_tract_df` is pure (DataFrame in, DataFrame out) and is what the `test_*_pure.py` tests target. The threshold lookup is delegated to `value_column_processing` so the same logic is reused by reference table generation.

---

## `process_city_data`

**Module:** `acs_data_processing.py`
**Called from:** `city_data_processing.ipynb` (Stage 1 — Cities)
**Purpose:** For each year supplied, read the raw ACS S1701 CSV, clean and filter the city data, and write `{prefix}_{year}.csv`. No threshold lookup is required at this stage — city qualification is applied later.

```mermaid
flowchart TD
    NB["city_data_processing.ipynb<br/>Stage 1 call"]
    NB --> PCD["process_city_data(years, input_dir, output_dir, output_prefix, keep_all)<br/><i>IO wrapper — loops over years</i>"]

    RAW[("Raw_Data/Cities/<br/>ACSST5Y{year}.S1701-Data.csv")]
    RAW -.read.-> PCD

    PCD -.calls.-> TCD["transform_city_df(raw, keep_all)<br/><i>pure transform</i><br/>• selects CITY_COLS<br/>• cleans poverty estimate + MOE<br/>• extracts place name, filters to 'city'<br/>• computes Total = estimate + MOE<br/>• optional filter: Total >= 15.5 AND pop < 1M"]

    TCD --> OUT[("Processed_Data/City/<br/>{prefix}_{year}.csv")]
    PCD -.write.-> OUT
```

**Key contract:** Same pure/IO split as the tract pipeline. Note that `transform_city_df` takes a `keep_all` flag — when `True`, the population/Total filters are skipped so downstream reference table code can apply its own logic against the full city universe.

---

## `combine_yearly_status_files` — tract mode (`is_city=False`)

**Module:** `csv_combining_process.py`
**Called from:** `census_tract_data_processing.ipynb` (Stage 2 — Tracts)
**Purpose:** Load three consecutive years of per-year tract CSVs, merge them on GEO_ID, and produce the consolidated tract status output (Qualification Code, Status Change, Qualifies Until).

```mermaid
flowchart TD
    NB["census_tract_data_processing.ipynb<br/>Stage 2 call (is_city=False)"]
    NB --> CYS["combine_yearly_status_files(year_prefixes, input_directory, output_file, is_city=False)<br/><i>IO wrapper / orchestrator</i>"]

    IN[("Processed_Data/Tracts/<br/>Tracts-{year}.csv  ×3")]
    IN -.read.-> CYS

    CYS -.calls.-> LCC["value_column_processing.<br/>load_and_combine_csv_files<br/><i>outer merge on GEO_ID</i>"]
    CYS -.calls.-> TCT["transform_combined_tract_status_df(merged_df, year_prefixes)<br/><i>pure transform</i>"]

    TCT -.uses.-> H1["value_column_processing helpers:<br/>• add_x_years (Year_Published, Qualifies_Until)<br/>• get_last_year_tract<br/>• shpo_coding (Qualification_Code)<br/>• determine_status_change"]

    CYS -.calls.-> SDR["value_column_processing.<br/>save_dataframe_remove_existing"]
    TCT --> OUT[("Tracts_Combined_{layer_year}_Layer.csv")]
    SDR -.write.-> OUT
```

**Key contract:** `combine_yearly_status_files` is a thin orchestrator. The branch on `is_city` selects which pure transform to apply; all per-year column derivations (Last_Year, Qualification_Code, Status_Change) live in `value_column_processing` helpers so the tract and city transforms can share them.

---

## `combine_yearly_status_files` — city mode (`is_city=True`)

**Module:** `csv_combining_process.py`
**Called from:** `city_data_processing.ipynb` (Stage 2 — Cities)
**Purpose:** Same orchestrator as above, but the `is_city=True` branch routes through the city-specific loader (which adds a `Qual_Year` marker per row) and the city status transform.

```mermaid
flowchart TD
    NB["city_data_processing.ipynb<br/>Stage 2 call (is_city=True)"]
    NB --> CYS["combine_yearly_status_files(year_prefixes, input_directory, output_file, is_city=True)<br/><i>IO wrapper / orchestrator</i>"]

    IN[("Processed_Data/City/<br/>{prefix}_{year}.csv  ×3")]
    IN -.read.-> CYS

    CYS -.calls.-> LCC["value_column_processing.<br/>load_and_combine_csv_files (is_city=True)<br/><i>adds Qual_Year per file via add_qual_year<br/>then outer-merges on GEO_ID</i>"]
    LCC -.uses.-> AQY["value_column_processing.<br/>add_qual_year"]

    CYS -.calls.-> TCC["transform_combined_city_status_df(merged_df, year_prefixes)<br/><i>pure transform</i>"]

    TCC -.uses.-> H2["value_column_processing helpers:<br/>• add_x_years (Year_Published, City_Qualifies_Until)<br/>• get_last_year_city<br/>• shpo_coding (City_SHPO_Code)<br/>• determine_status_change"]

    CYS -.calls.-> SDR["value_column_processing.<br/>save_dataframe_remove_existing"]
    TCC --> OUT[("city_data_processed_{layer_year}_layer.csv")]
    SDR -.write.-> OUT
```

**Key contract:** The `is_city=True` path differs from the tract path in two places: the loader (`load_and_combine_csv_files`) attaches a `Qual_Year` column per file so the city transform can detect "did this city appear in this year's data," and the transform itself uses city-prefixed output columns (`City_Last_Year`, `City_SHPO_Code`, etc.) so downstream joins against tract data don't collide.

---

## `create_tracts_reference_table`

**Module:** `reference_table_creation.py`
**Called from:** `generate_qct_reference_tables.ipynb`
**Purpose:** Build the formatted Excel reference workbook for tracts. Pulls per-year processed tract CSVs, merges them into a wide reference table, derives display columns (Qualifying Status, Status Change), prepends a StateWide threshold row, writes the Excel file, then applies openpyxl conditional formatting.

```mermaid
flowchart TD
    NB["generate_qct_reference_tables.ipynb"]
    NB --> CTRT["create_tracts_reference_table(year_prefixes, input_directory, output_directory, output_filename, threshold_dictionary)<br/><i>IO wrapper</i>"]

    IN[("Processed_Data/Tracts/<br/>Tracts-{year}.csv  ×N")]
    IN -.read.-> CTRT

    CTRT -.calls.-> BUILD["build_tract_reference_table(dfs_by_year, year_prefixes)<br/><i>pure transform</i><br/>• rename_tract_columns_prepare_for_merge<br/>• outer-merge on GEO_ID<br/>• ffill QCT Status across years<br/>• extract Census Tract / County from NAME<br/>• add_layer_qualifying_status_column<br/>• add_status_change_column"]

    CTRT -.calls.-> FMT["format_tract_reference_table_for_excel(merged, year_prefixes, threshold_dictionary)<br/><i>pure transform</i><br/>• reorder_tract_reference_table_columns<br/>• add_statewide_row (uses threshold_dictionary)"]

    BUILD --> FMT
    FMT --> XLSX[("{output_directory}{output_filename}.xlsx")]
    CTRT -.write.-> XLSX

    CTRT -.calls.-> XLF["excel_formatting.<br/>apply_all_excel_formatting<br/><i>reopens workbook, applies conditional formatting</i>"]
    XLF -.modifies.-> XLSX
```

**Key contract:** Two pure stages (build → format) followed by a write, then a post-write formatting pass via `excel_formatting`. Note this path **does not** call `value_column_processing` directly — the threshold values arrive via the `threshold_dictionary` argument, used inside `add_statewide_row`.

---

## `create_city_reference_table`

**Module:** `reference_table_creation.py`
**Called from:** `generate_qct_reference_tables.ipynb`
**Purpose:** Build the formatted Excel reference workbook for cities. Same two-stage pattern as the tract workflow, but applies city-specific per-year qualification logic (Total ≥ 15.5 AND population < 1M) inside the merge step.

```mermaid
flowchart TD
    NB["generate_qct_reference_tables.ipynb"]
    NB --> CCRT["create_city_reference_table(year_prefixes, input_directory, output_directory, output_filename)<br/><i>IO wrapper</i>"]

    IN[("Processed_Data/City/<br/>{prefix}_{year}.csv  ×N")]
    IN -.read.-> CCRT

    CCRT -.calls.-> BUILD["build_city_reference_table(dfs_by_year, year_prefixes)<br/><i>pure transform</i><br/>• rename_city_columns_prepare_for_merge<br/>• outer-merge on GEO_ID<br/>• per-year City Qualifying Status<br/>  (Total Pct Poverty ≥ 15.5 AND Pop &lt; 1M)<br/>• consolidate NAME columns"]

    CCRT -.calls.-> FMT["format_city_reference_table_for_excel(merged, year_prefixes)<br/><i>pure transform</i><br/>• add_layer_city_qualifying_status_column<br/>• coerce numeric types<br/>• rename NAME → City, drop GEO_ID"]

    BUILD --> FMT
    FMT --> XLSX[("{output_directory}{output_filename}.xlsx")]
    CCRT -.write.-> XLSX

    CCRT -.calls.-> XLF["excel_formatting.<br/>apply_all_city_excel_formatting<br/><i>reopens workbook, applies conditional formatting</i>"]
    XLF -.modifies.-> XLSX
```

**Key contract:** Mirrors the tract reference flow. No threshold dictionary is needed — the city qualification rule (`Total Percent Poverty >= 15.5` and `Population < 1,000,000`) is hard-coded inside `build_city_reference_table`. If that threshold ever becomes year-dependent, this is the function to refactor.

---

## How to read these together

- All six entry points follow the same shape: **IO wrapper → pure transform(s) → write**.
- Shared row-level logic (last qualifying year, status change coding, year arithmetic) lives in `value_column_processing` and is reused by both Stage 2 transforms.
- Reference table builders (`create_*_reference_table`) deliberately do **not** depend on `value_column_processing`; threshold and qualification logic are either passed in (`threshold_dictionary`) or inlined. This keeps the reference workbooks decoupled from the Stage 2 status pipeline.
- For each diagram, the pure transform is the smallest, fastest unit to test. The IO wrapper is the smallest, fastest unit to integration-test with `tmp_path`.
