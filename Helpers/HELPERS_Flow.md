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
