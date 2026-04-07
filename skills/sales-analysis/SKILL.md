---
name: sales-analysis
description: Use this skill for TRx, NBRx, HCP depth, HCP breadth, and period-over-period prescription trend analysis.
---

# Sales Analysis Skill

## When to Use
Use this skill when the question asks about:
- TRx or NBRx trends,
- percentage change between quarters/years/halves,
- HCP depth or breadth,
- tier-level prescribing behavior.

## Workflow
1. Identify grain and population:
- brand,
- time period,
- HCP tier (if specified),
- HCP subset definition.

1.0 Normalize time aliases:
- `H1/1H/first half/1st half` -> `half='H1'`
- `H2/2H/second half/2nd half` -> `half='H2'`
- quarter aliases map to `Q1..Q4`
- for QTD/YTD, always anchor to max available month in DB and explicitly state anchor date in output.

1.1 Clarify ambiguous comparison logic before querying:
- For "T2 higher than T1" style questions, ask whether "higher than T1" means:
  - above average T1,
  - above median T1,
  - or matched-cohort comparison.
- Do not assume benchmark type without user confirmation.
- Ask this using quick multiple-choice format (1/2/3).

2. Build a base query from `rx_fact` joined to:
- `hcp_dim` for tier/specialty,
- `calendar_dim` for quarter/year/half,
- `brand_dim` for brand names.
2.1 Schema gate before SQL:
- Use schema details in loaded dataset skills first.
- If required table/column details are missing from loaded skills, run targeted `discover_schema(table_name=...)`.
- If SQL fails with unknown table/column, run targeted schema discovery, then retry.

3. Validate metrics:
- `TRx = SUM(trx)`
- `NBRx = SUM(nbrx)`
- `HCP depth = SUM(trx) / COUNT(DISTINCT hcp_id)`
- `HCP breadth = COUNT(DISTINCT CASE WHEN trx > 0 THEN hcp_id END)`

4. For change analysis:
- Compute both period A and period B.
- Return absolute delta and percent delta.
- If denominator is zero, return absolute change and explain why percent change is undefined.

5. If asked "what is leading to change":
- Slice by tier,
- optionally correlate with calls and engagement from other facts,
- report top contributing segments.

## Output Format
- Short answer first.
- 2-4 bullet insights.
- How I arrived at this: summarize datasets used, filters, periods, metrics/formulas, and any retry/fallback steps.
- Do not include the full SQL in the default answer unless the user explicitly asks for it.
