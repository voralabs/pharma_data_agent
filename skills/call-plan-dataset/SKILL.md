---
name: call-plan-dataset
description: Use this skill for call-plan cycle analysis, targeting metadata, latest cycle detection, and call-plan schema questions from call_plan_fact.
---

# Call Plan Dataset Skill

## Dataset Scope
- Primary table: `call_plan_fact`
- Grain: One row per HCP, rep, brand, and cycle.

## Dataset Origin
- Source system/vendor: Synthetic MVP dataset generated locally by `scripts/generate_dummy_data.py`, modeled after an internal call-planning and targeting system.
- Storage in this app: Loaded from CSV into SQLite by `scripts/build_sqlite.py`.

## Refresh Cadence
- Frequency: On-demand regeneration in the local MVP.
- Analytical cadence: Quarterly planning cycles for 2025 Q1 through 2026 Q2.

## Schema Details

Table: `call_plan_fact`
- `cycle_id` (`TEXT`): Unique cycle identifier.
  - Format: `<brand-code>-<year>Q<quarter>` such as `DEXA-2025Q1`
- `cycle_name` (`TEXT`): Human-readable cycle label.
  - Format: `YYYY-Q#`
- `cycle_start` (`TEXT`): Cycle start date.
  - Format: `YYYY-MM-DD`
- `cycle_end` (`TEXT`): Cycle end date.
  - Format: `YYYY-MM-DD`
- `brand_id` (`TEXT`): Brand key.
  - Allowed values: `BR001` (Dexavir), `BR002` (Nabinix)
- `hcp_id` (`TEXT`): Physician identifier in plan.
  - Format: `H####`
- `rep_id` (`TEXT`): Assigned rep for the HCP in the cycle.
  - Format: `R###`
- `target_calls` (`INTEGER`): Planned calls for the HCP in the cycle.
- `priority_tier` (`TEXT`): Targeting priority tier.
  - Allowed values: `T1`, `T2`, `T3`
- `updated_at` (`TEXT`): Last update date for the row.
  - Format: `YYYY-MM-DD`

## Typical Usage: Key Metrics
- Planned call volume: `SUM(target_calls)`
- Planned HCP coverage: `COUNT(DISTINCT hcp_id)`
- Planned rep coverage: `COUNT(DISTINCT rep_id)`
- HCP count by priority tier: `COUNT(DISTINCT hcp_id) GROUP BY priority_tier`

## Business Rules
- This table represents plan and targeting intent, not actual field execution.
- Use `MAX(cycle_start)` to determine the latest cycle unless the user explicitly asks for a different recency definition.
- Compare call-plan metrics to `veeva_call_fact` only when you clearly label plan versus actual.
- `priority_tier` is a planning attribute and may not match downstream activity realized in actual calls or prescriptions.

## Typical Join Conditions with Other Datasets
- `call_plan_fact.brand_id = brand_dim.brand_id`
  - Purpose: Resolve brand names and therapeutic area context.
  - Grain note: Safe brand-level enrichment.
- `call_plan_fact.hcp_id = hcp_dim.hcp_id`
  - Purpose: Add HCP tier, specialty, and territory attributes.
  - Grain note: Safe HCP-level enrichment.
- `call_plan_fact.rep_id = rep_dim.rep_id`
  - Purpose: Add rep, territory, and region context.
  - Grain note: Safe rep-level enrichment.

## Schema Tool Fallback Policy
- Use schema details in loaded dataset skills first.
- Use `discover_schema` / `sample_table` when required table or column details are missing from loaded skill docs.
- Use `discover_schema` / `sample_table` for explicit schema/metadata questions.
- If SQL fails with unknown table/column, run targeted schema discovery for that table, then retry.
