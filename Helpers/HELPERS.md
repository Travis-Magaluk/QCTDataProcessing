# Helpers — Developer Reference

This document describes how the five Helpers modules relate to each other and to the pipeline as a whole. For individual function signatures see the docstrings in each module.

---

## Module Dependency Map

```
acs_data_processing
  └── imports value_column_processing   (determine_threshold_by_year)

csv_combining_process
  └── imports value_column_processing   (load_and_combine_csv_files,
                                          save_dataframe_remove_existing,
                                          get_last_year_tract, get_last_year_city,
                                          shpo_coding, add_x_years,
                                          determine_status_change, add_qual_year)

reference_table_creation
  └── imports excel_formatting          (apply_all_excel_formatting,
                                          apply_all_city_excel_formatting)
      [threshold_dictionary passed in]  (does NOT import value_column_processing directly)

excel_formatting
  └── imports openpyxl only             (no Helpers imports)

value_column_processing
  └── no Helpers imports                (foundation module)
```

---

## Data Flow Table

### Tracts

| Step | Input | Function | Output |
|------|-------|----------|--------|
| 1 | `Raw_Data/ACS_Tracts/ACSDT5Y{year}.B19113-Data.csv` | `process_tract_data_multi` → `transform_tract_df` | `Processed_Data/Tracts/Tracts-{year}.csv` |
| 2 | `Processed_Data/Tracts/Tracts-{year}.csv` (×3 years) | `combine_yearly_status_files` → `transform_combined_tract_status_df` | `Tracts_Combined_{layer_year}_Layer.csv` |
| 3 | `Processed_Data/Tracts/Tracts-{year}.csv` (×N years) | `create_tracts_reference_table` → `build_tract_reference_table` → `format_tract_reference_table_for_excel` | `{output_dir}/{filename}.xlsx` |

### Cities

| Step | Input | Function | Output |
|------|-------|----------|--------|
| 1 | `Raw_Data/Cities/ACSST5Y{year}.S1701-Data.csv` | `process_city_data` → `transform_city_df` | `Processed_Data/Cities/{prefix}_{year}.csv` |
| 2 | `Processed_Data/Cities/{prefix}_{year}.csv` (×3 years) | `combine_yearly_status_files` → `transform_combined_city_status_df` | `city_data_processed_{layer_year}_layer.csv` |
| 3 | `Processed_Data/Cities/{prefix}_{year}.csv` (×N years) | `create_city_reference_table` → `build_city_reference_table` → `format_city_reference_table_for_excel` | `{output_dir}/{filename}.xlsx` |

---

## Key Business Rules

### Qualification threshold (tracts)

```
threshold = MFI + MOE   (for that ACS data year)
```

A tract qualifies (`QCT_Status = 'Q'`) when:

```
(Median Family Income) − (MOE) < threshold
```

The `threshold_dictionary` in the notebook stores `{year}_MFI` and `{year}_MOE` for each year. `determine_threshold_by_year` computes the threshold from these values.

---

### Year Published vs. Data Year

ACS 5-Year Estimates are released approximately two years after the reference period. A tract's qualifying status determined from 2024 ACS data is published as part of the **2026 layer**.

```
Year_Published = max(year_prefixes) + 2
```

---

### Qualification Code (tracts and cities)

After combining three or more years, each tract/city gets a `Qualification_Code` (tracts) or `City_SHPO_Code` (cities):

| Code | Meaning | Condition |
|------|---------|-----------|
| `'0'` | Does not qualify | `Last_Year == '0'` (never qualified or fully expired) |
| `'1'` | Qualifies but will expire | `Last_Year != '0'` AND `Last_Year != year_prefixes[-1]` |
| `'2'` | Currently qualifies | `Last_Year == year_prefixes[-1]` |

---

### Qualifies Until

```
Qualifies_Until = Last_Year + 5
```

`Qualifies_Until` is the last layer year for which a tract remains eligible for tax credits, assuming its status does not change again. The `+ 5` reflects the combined effect of the 2-year ACS publication lag and the 2-year grace period granted after a tract drops out of qualification. `Qualifies_Until` is `NaN` if the tract has Qualification Code `'0'` (never qualified within the window).

**Worked examples** (for the 2026 layer, where the most recent ACS data year is 2024):

- **Currently qualifying tract** — `Last_Year = 2024`
  - `Qualifies_Until = 2024 + 5 = 2029`
  - The tract is published as qualifying in the 2026 layer. If it drops to NQ in the 2025 ACS data (2027 layer), it then enters its 2-year grace period and remains eligible through the 2029 layer.

- **Recently dropped tract** — `Last_Year = 2023` (was Q in 2023, NQ in 2024)
  - `Qualifies_Until = 2023 + 5 = 2028`
  - The tract is already in its grace period for the 2026 layer. It remains eligible through the 2028 layer (two grace-period layers after the 2026 publication) unless it regains qualification before then.

- **Never-qualifying tract** — Qualification Code `'0'`
  - `Qualifies_Until = NaN`
  - No eligibility window exists.

---

### Status Change (0–3 codes)

Computed by `determine_status_change` using the **two most recent years** in `year_prefixes`:

| Code | Meaning |
|------|---------|
| `0` | Did not qualify in either of the two most recent years |
| `1` | Lost qualification (was Q, now NQ) |
| `2` | Gained qualification (was NQ, now Q) |
| `3` | Qualified in both of the two most recent years |

---

### Qualifying Status for Published Layer (reference table)

Computed by `add_layer_qualifying_status_column` using **only the last 3 years** of `QCT Status` columns, even if more years exist in the reference table:

| Status | Condition |
|--------|-----------|
| `"Qualifies"` | Most recent year is Q |
| `"Does Not Qualify"` | All three years are NQ |
| `"In Grace Period"` | Most recent year is NQ, but at least one of the prior two years is Q |

The column is named `"Qualifying Status ({published_year} Layer)"`.

---

### Status Change for Published Layer (reference table)

Computed by `add_status_change_column` using **only the last 4 years** (S1–S4, oldest to newest):

| Label | Condition |
|-------|-----------|
| `"Newly Qualifying"` | S4 = Q AND S3 = NQ |
| `"Status Unchanged"` | S4 = Q AND S3 = Q |
| `"Entering Grace Period (Year 1)"` | S4 = NQ AND S3 = Q |
| `"Leaving Grace Period (Year 2)"` | S4 = NQ AND S3 = NQ AND S2 = Q |
| `"Fully Not Qualifying"` | S4 = NQ AND S3 = NQ AND S2 = NQ AND S1 = Q |
| `"Status Unchanged"` | All other NQ combinations |

The column is named `"Status Change: {y+1} Layer to {y+2} Layer"`.

---

### StateWide Row

`add_statewide_row` prepends a synthetic row at the top of the tract reference table. Its `"MFI Minus MOE {year}"` cell contains `MFI + MOE` (not MFI − MOE). This is an intentional naming compromise to preserve column alignment during concatenation. The Excel output includes an annotation to clarify this. This row's descripter gets manually changed after output. 

---

## Column Name Reference

### Tract columns

| ACS source name | Meaning | Output name (reference table) |
|-----------------|---------|-------------------------------|
| `B19113_001E` | Median Family Income estimate | `Median Family Income {year}` |
| `B19113_001M` | Median Family Income margin of error | `Median Family Income MOE {year}` |
| `MFIminusMOE` | B19113_001E − B19113_001M | `MFI Minus MOE {year}` |
| `QCT_Status` | Q or NQ (based on threshold) | `QCT Status {year}` |

### City columns

| ACS source name | Meaning | Output name (reference table) |
|-----------------|---------|-------------------------------|
| `S1701_C01_001E` | Total population | `Population {year}` |
| `S1701_C03_001E` | Poverty estimate (percent) | `Percent Poverty {year}` |
| `S1701_C03_001M` | Poverty margin of error | `Poverty MOE {year}` |
| `Total` | Percent Poverty + MOE | `Total Percent Poverty {year}` |

City qualification threshold: `Total Percent Poverty >= 15.5` AND `Population < 1,000,000`.

---

## Pure vs. IO Function Pattern

Functions in this package are separated into **pure transforms** and **IO wrappers**:

- **Pure functions** accept and return DataFrames with no file I/O. They are fast to test with in-memory fixtures and have no side effects.
- **IO wrappers** handle reading CSVs and writing Excel/CSV files. They delegate all transformation logic to pure functions.

This pattern is reflected in the test suite: `test_*_pure.py` files test pure functions directly; `test_*_io.py` files test the IO wrappers with temporary directories.
