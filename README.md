# QCT Data Processing

A reproducible data pipeline that determines New York State Qualified Census Tract (QCT) eligibility from publicly available U.S. Census American Community Survey (ACS) data, producing both machine-readable feeds for ArcGIS and human-readable Excel reference tables for stakeholder review.

This repository is the working code I (Travis Magaluk) wrote to replace a manual, spreadsheet-driven annual process at the New York State Office of Parks, Recreation and Historic Preservation (OPRHP / SHPO). It is shared publicly as a portfolio example of an end-to-end government data pipeline; all source data is public, and the code makes no assumptions about internal systems.

---

## Background

**Qualified Census Tracts (QCTs)** are census tracts designated by the federal government as low-income areas. In New York State, QCT status drives eligibility for historic preservation tax credit programs administered by the State Historic Preservation Office (SHPO). Properties located within a qualifying tract may be eligible for enhanced homeowner or commercial tax credits.

Eligibility is determined annually using U.S. Census Bureau ACS 5-Year Estimates. For tracts, the qualification threshold is based on Median Family Income (MFI) relative to the Area Median Income benchmark for that year. For cities, eligibility is based on poverty rates from the Census S1701 table. Because ACS 5-year estimates are released on a two-year lag, data collected in year `Y` is published as a layer for year `Y+2`.

### Two output layers

This project produces base data for **two distinct published layers**, each serving a different tax credit program:

- **Commercial Tax Credit layer** — driven entirely by **tract-level** eligibility, following federal QCT regulation. A tract either qualifies or does not based on its Median Family Income relative to the federal threshold.
- **Homeowner Tax Credit layer** — a **state-run** program that uses tract eligibility as its base but layers in additional **city poverty data** as enhanced criteria. A property in a non-qualifying tract may still qualify if it sits within a city that meets the state's poverty-rate criteria.

### What the pipeline produces

The pipeline generates **base data feeds for ArcGIS**, which performs the downstream geospatial processing (intersecting tracts with city boundaries, historic districts, etc.). Two complementary outputs are produced:

- **Tract and city layers** — the structured data that ArcGIS ingests. ArcGIS combines these to form slices of tracts that carry both the tract-level eligibility/status and the overlapping city-level eligibility, enabling the enhanced homeowner criteria.
- **Excel reference tables** — human-readable workbooks (with conditional formatting) that present the base data alongside which tracts are changing status and why. These tables are used to communicate with the public, applicants, and other entities when questions arise about a property's eligibility or a tract's year-over-year status change.

---

## Pipeline Overview

```mermaid
flowchart TD
    subgraph TractTrack["Tract Track"]
        T0["ACS B19113<br/>Median Family Income by Census Tract"]
        T1["Stage 1 Helpers<br/>Clean per-year data<br/>Apply MFI threshold → Q / NQ"]
        T2["Stage 2 Helpers<br/>Combine 3 consecutive years<br/>Qualification Code, Status Change, Qualifies Until"]
        TN["census_tract_data_processing.ipynb<br/>(runs Stage 1 + Stage 2)"]
        TOUT["Tracts_Combined_{year}_Layer.csv"]
        T0 --> TN
        TN --> T1 --> T2 --> TOUT
    end

    subgraph CityTrack["City Track"]
        C0["ACS S1701<br/>Poverty Status by Place"]
        C1["Stage 1 Helpers<br/>Clean per-year data<br/>Filter by poverty rate"]
        C2["Stage 2 Helpers<br/>Combine 3 consecutive years<br/>SHPO Code, Status Change, Qualifies Until"]
        CN["city_data_processing.ipynb<br/>(runs Stage 1 + Stage 2)"]
        COUT["city_data_processed_{year}_layer.csv"]
        C0 --> CN
        CN --> C1 --> C2 --> COUT
    end

    TOUT --> SHPO["Hand off to SHPO GIS staff<br/>→ ArcGIS geospatial processing<br/>→ Published Commercial & Homeowner layers"]
    COUT --> SHPO

    subgraph RefTrack["Reference Table Track"]
        RAW["Raw ACS source data<br/>(B19113 + S1701)"]
        REF["generate_qct_reference_tables.ipynb<br/>Pulls source data + processed statuses<br/>Build formatted Excel reference tables"]
        REFOUT["Excel reference workbooks<br/>(internal / public communication)"]
        RAW --> REF --> REFOUT
    end

    TOUT -.-> REF
    COUT -.-> REF
```

Three tracks run in parallel:

- **Tract Track** and **City Track** produce the processed CSVs that are handed off to SHPO GIS staff, who use ArcGIS to publish the Commercial layer (tracts only) and the Homeowner layer (tracts + cities).
- **Reference Table Track** is its own workflow: it pulls in both the **raw ACS source data** and the processed status outputs so reviewers can trace exactly where each status came from. The result is a set of human-readable Excel workbooks used for internal review and public communication.

---

## Repository Structure

```
QCT_data_processing/
│
├── README.md                              # This file
├── A_readme.ipynb                         # Operational runbook (ACS download steps,
│                                          #   threshold update instructions)
│
├── Helpers/                               # Core processing package
│   ├── __init__.py
│   ├── acs_data_processing.py             # Stage 1: Load and clean raw ACS CSVs
│   ├── csv_combining_process.py           # Stage 2: Combine years, assign codes
│   ├── value_column_processing.py         # Shared utilities (thresholds, coding logic)
│   ├── reference_table_creation.py        # Build reference tables for Excel output
│   └── excel_formatting.py               # Apply conditional formatting (openpyxl)
│
├── SQL/                                   # Spatial overlay queries (SQL Server)
│   ├── commercial_historic_district_tract_overlay.sql
│   └── homeowner_historic_district_tract_overlay.sql
│
├── Raw_Data/                              # Input data (not committed — download fresh each cycle)
│   ├── ACS_Tracts/                        # B19113 tract-level CSVs, one per year
│   │   └── MetaData and Notes/
│   └── Cities/                            # S1701 city-level CSVs, one per year
│       └── MetadataAndNotes/
│
├── Processed_Data/                        # Generated output (excluded from git, created at runtime)
│
├── tests/                                 # pytest test suite
│   └── README.md                          # How to run tests and what each file covers
│
├── archive/                               # Development / exploration notebooks (not production)
│   ├── homeowner_reference_table_experiment.ipynb
│   ├── test_HD_analysis_addition_prototype.ipynb
│   ├── Z_comparing_tracts_results.ipynb
│   ├── Z_develop_compare.ipynb
│   ├── Z_exploration.ipynb
│   └── Z_testing.ipynb
│
├── SHPO_Staff_Feedback.md                 # Internal SHPO stakeholder feedback log
│
│   Workflow notebooks (run in order):
├── census_tract_data_processing.ipynb     # Process tract data for one or more years
├── city_data_processing.ipynb             # Process city data for one or more years
└── generate_qct_reference_tables.ipynb    # Build final Excel reference tables
```

### Further reading

For deeper dives beyond this README, see the in-repo docs:

- **[Helpers/HELPERS.md](Helpers/HELPERS.md)** — developer reference for the Helpers package: module dependency map, data flow tables (Tracts + Cities), key business rules (qualification threshold, Qualifies Until, status codes), column-name reference, and the pure-vs-IO test pattern.
- **[Helpers/HELPERS_Flow.md](Helpers/HELPERS_Flow.md)** — Mermaid call-flow diagrams for the six top-level entry-point functions (`process_tract_data_multi`, `process_city_data`, `combine_yearly_status_files` in tract and city modes, `create_tracts_reference_table`, `create_city_reference_table`). Best starting point for understanding how the modules fit together.
- **[tests/README.md](tests/README.md)** — how to run the test suite, what each test file covers, and the pure-vs-IO organization pattern.
- **[DESIGN_DECISIONS.md](DESIGN_DECISIONS.md)** — the "why" behind the non-obvious architectural and domain choices (windowing rules, `Qualifies_Until + 5`, the StateWide row compromise, the ArcGIS handoff boundary, and more).

---

## Setup

**Python version:** 3.9+

**Install dependencies:**

```bash
pip install -r requirements.txt
```

**Dependencies** (`requirements.txt`):

| Package | Purpose |
|---------|---------|
| `pandas` | Data transformation and CSV I/O |
| `numpy` | Numeric operations |
| `openpyxl` | Excel file generation and formatting |
| `pytest` | Test runner |

---

## How to Run the Pipeline

The pipeline runs once per year, after the Census Bureau releases that year's ACS 5-Year Estimates. The steps below describe a full annual cycle; `A_readme.ipynb` contains the detailed operational runbook (ACS download steps and threshold-dictionary updates) used internally.

### Step 1 — Download ACS data

Download the following tables from [data.census.gov](https://data.census.gov) for the new data year:

- **Tracts:** Table `B19113` (Median Family Income in the Past 12 Months) — New York State, Census Tract geography, 5-Year Estimates
- **Cities:** Table `S1701` (Poverty Status in the Past 12 Months) — New York State, Place geography, 5-Year Estimates

Save the CSV files to:
- `Raw_Data/ACS_Tracts/ACSDT5Y{year}.B19113-Data.csv`
- `Raw_Data/Cities/ACSST5Y{year}.S1701-Data.csv`

### Step 2 — Update the threshold dictionary

In `census_tract_data_processing.ipynb`, add the new year's MFI and MOE values to `threshold_dictionary`. The qualification threshold is computed as `MFI + MOE` for that year.

### Step 3 — Process tract data

Run `census_tract_data_processing.ipynb`:
- **Stage 1** cleans the new year's raw B19113 data and outputs `Processed_Data/Tracts/Tracts-{year}.csv`
- **Stage 2** combines the 3 most recent years and outputs `Tracts_Combined_{layer_year}_Layer.csv`

### Step 4 — Process city data

Run `city_data_processing.ipynb`:
- **Stage 1** cleans the new year's raw S1701 data and outputs per-year city CSVs
- **Stage 2** combines the 3 most recent years and outputs city status with SHPO codes

### Step 5 — Hand off to ArcGIS

The Stage 2 outputs from Steps 3 and 4 are handed off to a GIS specialist, who runs the downstream spatial workflow in ArcGIS — intersecting tract and city eligibility with historic district boundaries and publishing the final web map layers. The Commercial layer uses only the tract output; the Homeowner layer combines both tract and city outputs.

The boundary between this repository and the ArcGIS workflow is intentional — see [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) for the reasoning.

### Step 6 — Generate reference tables (internal review)

Run `generate_qct_reference_tables.ipynb`:
- Merges processed tract and city data across years
- Computes the qualifying status column for the published layer
- Applies conditional formatting
- Outputs Excel reference workbooks to `Processed_Data/`

These workbooks are used internally to spot-check year-over-year status changes and to answer questions from applicants and other agencies about why a particular property's eligibility did or did not change.

## Key Concepts

| Term | Definition |
|------|-----------|
| **QCT** | Qualified Census Tract — a census tract or city designated as low-income for tax credit purposes |
| **Qualification threshold** | `MFI + MOE` for the given ACS data year; tracts with `Median Family Income − MOE` below this value qualify |
| **Q / NQ** | Qualifies / Does Not Qualify — per-year status assigned to each tract or city |
| **Qualification Code** | `0` = does not qualify; `1` = qualifies but status will expire; `2` = currently qualifies |
| **Status Change** | `0` = unchanged NQ; `1` = lost qualification; `2` = gained qualification; `3` = unchanged Q |
| **Grace period** | A tract that qualified in at least one of the prior 2 years but not the most recent year — remains "In grace period" on the published layer |
| **Qualifying Status (Layer)** | Derived column using the last 3 years: `Qualifies`, `In grace period`, or `Does not qualify` |
| **Year Published** | The ACS data year + 2 (due to Census release lag). Data year 2024 → published as the 2026 layer. |
| **SHPO Code** | Internal designation (`0`, `1`, `2`) used by SHPO to drive ArcGIS symbology |

---

## Testing

Run the full test suite from the project root:

```bash
pytest tests/
```

See **[tests/README.md](tests/README.md)** for a breakdown of each test file and the pure-vs-IO test organization pattern.

---

## Data Sources

- **ACS 5-Year Estimates, Table B19113** — Median Family Income by Census Tract
  [https://data.census.gov](https://data.census.gov)
- **ACS 5-Year Estimates, Table S1701** — Poverty Status by Place
  [https://data.census.gov](https://data.census.gov)

---

## Skills Demonstrated

This project is the working code for an annual production process at a state agency. I built it to replace a manual, spreadsheet-driven workflow with a reproducible pipeline that a future maintainer can pick up without my help. The work touches:

- **Python data engineering with `pandas` / `numpy`** — multi-year outer joins on census GEOIDs, careful handling of ACS special markers (`250,000+`, `2,500-`, suppressed values), forward-fill semantics that preserve historical correctness, and derivation of domain-specific status columns from multi-year windows.
- **Domain-driven design** — federal QCT regulation and state-level homeowner enhancements are encoded as explicit, named rules (`shpo_coding`, `determine_status_change`, `add_layer_qualifying_status_column`, the `Qualifies_Until + 5` derivation) rather than buried in notebook cells. The non-obvious "why" behind each rule lives in [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md).
- **Pure-function / IO-wrapper architecture** — every processing module separates DataFrame-in / DataFrame-out transforms from file-handling wrappers, which keeps the business logic exhaustively testable in memory.
- **`pytest` test suite** with a deliberate pure-vs-IO split, parametrized edge cases (threshold boundary, special markers, year-window rules), and `monkeypatch`-based stubbing of pure transforms inside IO tests. See [tests/README.md](tests/README.md).
- **Excel output engineering with `openpyxl`** — conditional formatting that flags qualifying / grace-period / not-qualifying status year over year, currency number formats, freeze panes, column widths, and Excel Tables, all applied as a post-write pass over a pandas-generated workbook.
- **Spatial SQL** — overlay queries (in `SQL/`) that join census tract eligibility against historic district geometry for the downstream ArcGIS publication step.
- **Developer documentation** — a tiered set of in-repo docs (this README, [Helpers/HELPERS.md](Helpers/HELPERS.md), [Helpers/HELPERS_Flow.md](Helpers/HELPERS_Flow.md), [tests/README.md](tests/README.md), [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md)), including Mermaid pipeline and call-flow diagrams aimed at letting a new contributor orient themselves in under an hour.
- **Working within real-world constraints** — the design respects what the agency's environment actually permits (no arbitrary Python packages on managed workstations; ArcGIS owned by a separate team) and pushes complexity toward the boundary where it can be controlled, rather than fighting those constraints.