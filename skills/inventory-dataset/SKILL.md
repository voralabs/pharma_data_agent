---
name: inventory-dataset
description: Use this skill for inventory and supply analytics from inventory_fact, including stock position, shipments, and stockout interpretation.
---

# Inventory Dataset Skill

## Dataset Scope
- Primary table: `inventory_fact`
- Grain: One row per brand, territory, and month.

## Dataset Origin
- Source system/vendor: Synthetic MVP dataset generated locally by `scripts/generate_dummy_data.py`, modeled after internal supply and distribution reporting feeds.
- Storage in this app: Loaded from CSV into SQLite by `scripts/build_sqlite.py`.

## Refresh Cadence
- Frequency: On-demand regeneration in the local MVP.
- Analytical cadence: Monthly snapshots from January 2024 through December 2025.

## Schema Details

Table: `inventory_fact`
- `month_start` (`TEXT`): Month grain date for supply reporting.
  - Format: `YYYY-MM-01`
- `brand_id` (`TEXT`): Brand key.
  - Allowed values: `BR001` (Dexavir), `BR002` (Nabinix)
- `territory_id` (`TEXT`): Territory identifier.
  - Format: `T##`
- `units_on_hand` (`INTEGER`): Ending inventory units in the territory-month.
- `units_shipped` (`INTEGER`): Units shipped in the territory-month.
- `stockout_days` (`INTEGER`): Number of days with stockout constraints in the territory-month.

## Typical Usage: Key Metrics
- Total on-hand units: `SUM(units_on_hand)`
- Total units shipped: `SUM(units_shipped)`
- Average stockout days: `AVG(stockout_days)`
- Stockout incidence: `COUNT(CASE WHEN stockout_days > 0 THEN 1 END)`

## Business Rules
- Inventory metrics provide supply-side context, not direct demand or prescriber behavior.
- Territory-level aggregation can hide local site-level variability.
- A stockout signal can explain availability pressure, but not the full shape of demand.
- Do not infer HCP behavior directly from this dataset.

## Typical Join Conditions with Other Datasets
- `inventory_fact.brand_id = brand_dim.brand_id`
  - Purpose: Resolve brand names and therapeutic area context.
  - Grain note: Safe brand-level enrichment.
- `inventory_fact.territory_id = territory_dim.territory_id`
  - Purpose: Add territory and region labels.
  - Grain note: Safe territory-level enrichment.
- `inventory_fact.month_start = calendar_dim.month_start`
  - Purpose: Apply quarter, half, year, month, QTD, and YTD filters.
  - Grain note: Safe month-level enrichment.

## Schema Tool Fallback Policy
- Use schema details in loaded dataset skills first.
- Use `discover_schema` / `sample_table` when required table or column details are missing from loaded skill docs.
- Use `discover_schema` / `sample_table` for explicit schema/metadata questions.
- If SQL fails with unknown table/column, run targeted schema discovery for that table, then retry.
