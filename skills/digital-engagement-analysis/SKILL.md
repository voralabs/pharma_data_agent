---
name: digital-engagement-analysis
description: Use this skill for impressions, engagement clicks, channel mix, and period-over-period digital performance analysis.
---

# Digital Engagement Analysis Skill

## When to Use
Use this skill when the question asks about:
- impressions,
- engagement (clicks),
- digital performance change over time,
- digital performance by HCP tier.

## Workflow
1. Build base query from `digital_engagement_fact`.
1.1 Normalize time aliases (`H1/H2`, `Q1..Q4`, `QTD`, `YTD`) before writing filters.
1.2 For `QTD` and `YTD`, anchor to the latest date in DB and explicitly state anchor date in final answer.
2. Join with:
- `hcp_dim` for tier filters,
- `calendar_dim` for quarter/year/half filters,
- `brand_dim` for brand names.
2.1 Schema gate before SQL:
- Use schema details in loaded dataset skills first.
- If required table/column details are missing from loaded skills, run targeted `discover_schema(table_name=...)`.
- If SQL fails with unknown table/column, run targeted schema discovery, then retry.

3. Metric definitions:
- `Impressions = SUM(impressions)`
- `Engagement = SUM(engagement_clicks)`
- Optional `CTR = SUM(engagement_clicks) / NULLIF(SUM(impressions), 0)`

4. For comparison:
- Compute period A and B with identical cohort filters.
- Return absolute and percent delta.
- If denominator is zero, report absolute change and mark percent change as undefined.

5. If paired with calls/TRx:
- note that this is associative analysis unless causal design is specified.

## Output Format
- 1 short conclusion.
- 2-4 supporting findings.
- How I arrived at this: summarize datasets used, filters, periods, metrics/formulas, and any retry/fallback steps.
- Do not include the full SQL in the default answer unless the user explicitly asks for it.
