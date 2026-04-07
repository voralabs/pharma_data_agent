---
name: digital-engagement-dataset
description: Use this skill for impressions, engagement clicks, CTR, and channel-level digital performance from digital_engagement_fact.
---

# Digital Engagement Dataset Skill

## Dataset Scope
- Primary table: `digital_engagement_fact`
- Grain: One row per HCP, brand, channel, and month.

## Dataset Origin
- Source system/vendor: Synthetic MVP dataset generated locally by `scripts/generate_dummy_data.py`, modeled after digital marketing performance reporting feeds.
- Storage in this app: Loaded from CSV into SQLite by `scripts/build_sqlite.py`.

## Refresh Cadence
- Frequency: On-demand regeneration in the local MVP.
- Analytical cadence: Monthly snapshots from January 2024 through December 2025.

## Schema Details

Table: `digital_engagement_fact`
- `month_start` (`TEXT`): Month grain date for digital activity.
  - Format: `YYYY-MM-01`
- `brand_id` (`TEXT`): Brand key.
  - Allowed values: `BR001` (Dexavir), `BR002` (Nabinix)
- `hcp_id` (`TEXT`): Physician identifier for the targeted audience.
  - Format: `H####`
- `channel` (`TEXT`): Digital promotion channel.
  - Allowed values: `email_newsletter`, `banner_ad`, `webinar_promo`
- `impressions` (`INTEGER`): Number of content views or deliveries.
- `engagement_clicks` (`INTEGER`): Number of clicks or active engagements.

## Typical Usage: Key Metrics
- Impressions: `SUM(impressions)`
- Engagement: `SUM(engagement_clicks)`
- CTR: `SUM(engagement_clicks) / NULLIF(SUM(impressions), 0)`
- HCP reach: `COUNT(DISTINCT hcp_id)`
- Channel mix share: `SUM(impressions) BY channel / total impressions`

## Business Rules
- Impressions indicate exposure, not commercial outcome.
- Engagement clicks indicate interaction, not prescription behavior.
- Treat cross-source digital-to-Rx conclusions as associative unless the user explicitly asks for causal modeling.
- Compare periods using identical cohort and channel scope.

## Typical Join Conditions with Other Datasets
- `digital_engagement_fact.brand_id = brand_dim.brand_id`
  - Purpose: Resolve brand names and therapeutic area context.
  - Grain note: Safe brand-level enrichment.
- `digital_engagement_fact.hcp_id = hcp_dim.hcp_id`
  - Purpose: Add HCP tier, specialty, and territory attributes.
  - Grain note: Safe HCP-level enrichment.
- `digital_engagement_fact.month_start = calendar_dim.month_start`
  - Purpose: Apply quarter, half, year, month, QTD, and YTD filters.
  - Grain note: Safe month-level enrichment.

## Schema Tool Fallback Policy
- Use schema details in loaded dataset skills first.
- Use `discover_schema` / `sample_table` when required table or column details are missing from loaded skill docs.
- Use `discover_schema` / `sample_table` for explicit schema/metadata questions.
- If SQL fails with unknown table/column, run targeted schema discovery for that table, then retry.
