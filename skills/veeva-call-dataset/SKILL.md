---
name: veeva-call-dataset
description: Use this skill for CRM call analytics including calls, call frequency, rep coverage, and channel-level call activity from veeva_call_fact.
---

# Veeva Call Dataset Skill

## Dataset Scope
- Primary table: `veeva_call_fact`
- Grain: One row per rep, HCP, brand, and month.

## Dataset Origin
- Source system/vendor: Synthetic MVP dataset generated locally by `scripts/generate_dummy_data.py`, modeled after Veeva CRM field activity exports.
- Storage in this app: Loaded from CSV into SQLite by `scripts/build_sqlite.py`.

## Refresh Cadence
- Frequency: On-demand regeneration in the local MVP.
- Analytical cadence: Monthly snapshots from January 2024 through December 2025.

## Schema Details

Table: `veeva_call_fact`
- `month_start` (`TEXT`): Month grain date for call activity.
  - Format: `YYYY-MM-01`
- `brand_id` (`TEXT`): Brand key.
  - Allowed values: `BR001` (Dexavir), `BR002` (Nabinix)
- `rep_id` (`TEXT`): Sales representative identifier.
  - Format: `R###`
- `hcp_id` (`TEXT`): Physician identifier.
  - Format: `H####`
- `calls` (`INTEGER`): Number of calls performed in the month at rep-HCP-brand level.
- `channel` (`TEXT`): Call channel.
  - Allowed values: `in_person`, `virtual`, `phone`

## Typical Usage: Key Metrics
- Calls: `SUM(calls)`
- Call frequency: `SUM(calls) / COUNT(DISTINCT hcp_id)`
- Active rep count: `COUNT(DISTINCT CASE WHEN calls > 0 THEN rep_id END)`
- HCP reach: `COUNT(DISTINCT hcp_id)`
- Channel mix share: `SUM(calls) BY channel / total calls`

## Business Rules
- This table reflects actual calls, not planned calls.
- Call frequency should be interpreted with HCP coverage context.
- Assigned rep counts should come from `brand_rep_assignment`, not from `veeva_call_fact`.
- Channel mix shifts can matter qualitatively; do not treat all channels as interchangeable impact.

## Typical Join Conditions with Other Datasets
- `veeva_call_fact.brand_id = brand_dim.brand_id`
  - Purpose: Resolve brand names and therapeutic area context.
  - Grain note: Safe brand-level enrichment.
- `veeva_call_fact.hcp_id = hcp_dim.hcp_id`
  - Purpose: Add HCP tier, specialty, and territory attributes.
  - Grain note: Safe HCP-level enrichment.
- `veeva_call_fact.rep_id = rep_dim.rep_id`
  - Purpose: Add rep, territory, and region context.
  - Grain note: Safe rep-level enrichment.
- `veeva_call_fact.month_start = calendar_dim.month_start`
  - Purpose: Apply quarter, half, year, month, QTD, and YTD filters.
  - Grain note: Safe month-level enrichment.
- `veeva_call_fact.brand_id = brand_rep_assignment.brand_id` and `veeva_call_fact.rep_id = brand_rep_assignment.rep_id`
  - Purpose: Compare active callers with assigned field force.
  - Grain note: Use carefully; assignment tables can duplicate fact rows if you join them directly into call aggregations without assignment-period intent.

## Schema Tool Fallback Policy
- Use schema details in loaded dataset skills first.
- Use `discover_schema` / `sample_table` when required table or column details are missing from loaded skill docs.
- Use `discover_schema` / `sample_table` for explicit schema/metadata questions.
- If SQL fails with unknown table/column, run targeted schema discovery for that table, then retry.
