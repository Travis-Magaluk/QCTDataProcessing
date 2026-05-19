"""
Helpers — QCT Data Processing package.

Pipeline stages and the modules that serve them:

  Stage 1 — Single-year ACS ingestion
    acs_data_processing.py
      Reads raw Census Bureau CSV files (B19113 for tracts, S1701 for cities),
      cleans special ACS markers, applies the qualification threshold, and
      writes one processed CSV per year.
    value_column_processing.py
      Shared utilities: threshold calculation, SHPO coding, status-change
      logic, and low-level DataFrame helpers used across all stages.

  Stage 2 — Multi-year combination
    csv_combining_process.py
      Outer-joins per-year processed files on GEO_ID and produces the
      consolidated status output: Qualification_Code, Status_Change,
      Last_Year, and Qualifies_Until.

  Output stage — Reference table generation
    reference_table_creation.py
      Builds the merged reference tables (tracts and cities), computes the
      published-layer qualifying status, inserts the statewide threshold row,
      and writes Excel files.
    excel_formatting.py
      Applies conditional formatting, number formats, column widths, freeze
      panes, and Excel Table styling via openpyxl.

Typical call order (see workflow notebooks):
  1. acs_data_processing.process_tract_data_multi / process_city_data
  2. csv_combining_process.combine_yearly_status_files
  3. reference_table_creation.create_tracts_reference_table / create_city_reference_table
     (which internally calls excel_formatting.apply_all_excel_formatting)
"""
