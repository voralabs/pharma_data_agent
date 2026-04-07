---
name: veeva-crm-analysis
description: Use this skill for calls, call frequency, rep coverage, and call plan cycle analysis.
---

# Veeva CRM Analysis Skill

## When to Use
Use this skill when the question asks about:
- calls,
- call frequency,
- sales rep counts or coverage,
- call plan columns or cycle recency.

## Workflow
1. Determine if question uses:
- `veeva_call_fact` (actual calls),
- `brand_rep_assignment` (rep counts by brand),
- `call_plan_fact` (targeting and cycles).

2. For calls:
- `Calls = SUM(calls)`
- `Call frequency = SUM(calls) / COUNT(DISTINCT hcp_id)`

3. For rep coverage:
- count distinct `rep_id` by brand in `brand_rep_assignment`.

4. For call plan metadata:
- Use schema details from loaded dataset skills first.
- If required column details are missing from loaded skills, run targeted `discover_schema(table_name='call_plan_fact')`.
- For explicit "what columns are available" questions, return all columns from `call_plan_fact` using skill schema first and `discover_schema` only as needed.
- Use `MAX(cycle_start)` to find latest cycle.

5. Always include brand and period filters explicitly.

## Output Format
- Direct answer first.
- Add concise explanation of computation.
- How I arrived at this: summarize datasets used, filters, periods, metrics/formulas, and any retry/fallback steps.
- Do not include the full SQL in the default answer unless the user explicitly asks for it.
