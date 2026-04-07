---
name: rx-dataset
description: Use this skill for prescription analytics from rx_fact including TRx, NBRx, HCP depth, HCP breadth, and period-over-period change analysis.
---

# RX Dataset Skill

## Dataset Scope
- Primary table: `rx_fact`
- Grain: One row per HCP, brand, and month.

## Dataset Origin
- Source system/vendor: Synthetic MVP dataset generated locally by `scripts/generate_dummy_data.py`, modeled after an internal prescription analytics feed.
- Storage in this app: Loaded from CSV into SQLite by `scripts/build_sqlite.py`.

## Refresh Cadence
- Frequency: On-demand regeneration in the local MVP.
- Analytical cadence: Monthly snapshots from January 2024 through December 2025.

## Schema Details

Table: `rx_fact`
- `month_start` (`TEXT`): Month grain date for prescription records.
  - Format: `YYYY-MM-01`
- `brand_id` (`TEXT`): Brand key.
  - Allowed values: `BR001` (Dexavir), `BR002` (Nabinix)
- `hcp_id` (`TEXT`): Physician identifier.
  - Format: `H####`
- `trx` (`INTEGER`): Total prescriptions for the HCP-brand-month.
- `nbrx` (`INTEGER`): New prescriptions for the HCP-brand-month.

## Typical Usage: Key Metrics
- TRx: `SUM(trx)`
- NBRx: `SUM(nbrx)`
- HCP depth: `SUM(trx) / COUNT(DISTINCT hcp_id)`
- HCP breadth: `COUNT(DISTINCT CASE WHEN trx > 0 THEN hcp_id END)`
- NBRx share: `SUM(nbrx) / NULLIF(SUM(trx), 0)`

## Business Rules
- `nbrx` should be interpreted as a subset of `trx`.
- Use identical cohort and time filters for period comparisons.
- Tier and specialty analysis requires join to `hcp_dim`.
- Quarter, half, YTD, and QTD logic requires join to `calendar_dim`.
- If a prior-period denominator is zero, report absolute delta and mark percent change as undefined.

## Typical Join Conditions with Other Datasets
- `rx_fact.brand_id = brand_dim.brand_id`
  - Purpose: Resolve brand names, therapeutic area, and competitor context.
  - Grain note: Safe brand-level enrichment.
- `rx_fact.hcp_id = hcp_dim.hcp_id`
  - Purpose: Add HCP tier, specialty, and territory attributes.
  - Grain note: Safe HCP-level enrichment.
- `rx_fact.month_start = calendar_dim.month_start`
  - Purpose: Apply quarter, half, year, month, QTD, and YTD filters.
  - Grain note: Safe month-level enrichment.

## Schema Tool Fallback Policy
- Use schema details in loaded dataset skills first.
- Use `discover_schema` / `sample_table` when required table or column details are missing from loaded skill docs.
- Use `discover_schema` / `sample_table` for explicit schema/metadata questions.
- If SQL fails with unknown table/column, run targeted schema discovery for that table, then retry.
