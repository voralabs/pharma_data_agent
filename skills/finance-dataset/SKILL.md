---
name: finance-dataset
description: Use this skill for gross/net sales and promotional spend analysis from finance_fact, including period-over-period financial trends.
---

# Finance Dataset Skill

## Dataset Scope
- Primary table: `finance_fact`
- Grain: One row per brand and month.

## Dataset Origin
- Source system/vendor: Synthetic MVP dataset generated locally by `scripts/generate_dummy_data.py`, modeled after an internal finance and commercial reporting mart.
- Storage in this app: Loaded from CSV into SQLite by `scripts/build_sqlite.py`.

## Refresh Cadence
- Frequency: On-demand regeneration in the local MVP.
- Analytical cadence: Monthly snapshots from January 2024 through December 2025.

## Schema Details

Table: `finance_fact`
- `month_start` (`TEXT`): Month grain date for financial reporting.
  - Format: `YYYY-MM-01`
- `brand_id` (`TEXT`): Brand key.
  - Allowed values: `BR001` (Dexavir), `BR002` (Nabinix)
- `gross_sales_usd` (`REAL`): Gross sales amount in US dollars.
- `net_sales_usd` (`REAL`): Net sales amount in US dollars.
- `promo_spend_usd` (`REAL`): Promotional spend amount in US dollars.

## Typical Usage: Key Metrics
- Gross sales: `SUM(gross_sales_usd)`
- Net sales: `SUM(net_sales_usd)`
- Promo spend: `SUM(promo_spend_usd)`
- Net-to-gross ratio: `SUM(net_sales_usd) / NULLIF(SUM(gross_sales_usd), 0)`
- Promo intensity: `SUM(promo_spend_usd) / NULLIF(SUM(net_sales_usd), 0)`

## Business Rules
- This table is brand-month aggregated; do not make HCP-level conclusions from it.
- Promo spend is investment context, not direct causal proof of sales change.
- Align comparison periods exactly when reporting financial deltas or ratios.
- Ratio calculations require denominator safety checks.

## Typical Join Conditions with Other Datasets
- `finance_fact.brand_id = brand_dim.brand_id`
  - Purpose: Resolve brand names and therapeutic area context.
  - Grain note: Safe brand-level enrichment.
- `finance_fact.month_start = calendar_dim.month_start`
  - Purpose: Apply quarter, half, year, month, QTD, and YTD filters.
  - Grain note: Safe month-level enrichment.

## Schema Tool Fallback Policy
- Use schema details in loaded dataset skills first.
- Use `discover_schema` / `sample_table` when required table or column details are missing from loaded skill docs.
- Use `discover_schema` / `sample_table` for explicit schema/metadata questions.
- If SQL fails with unknown table/column, run targeted schema discovery for that table, then retry.
