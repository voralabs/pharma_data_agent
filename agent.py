"""Pharma commercial insights MVP agent."""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4

import yaml
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, ToolMessage
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver
from rich.console import Console
from rich.panel import Panel

from tools.sql_tools import create_sql_tools

load_dotenv()

console = Console()
EXAMPLE_DIR = Path(__file__).resolve().parent
VISIBILITY_CHOICES = ("quiet", "standard", "debug")
DATASET_SKILL_MAP = {
    "rx_fact": "rx-dataset",
    "veeva_call_fact": "veeva-call-dataset",
    "digital_engagement_fact": "digital-engagement-dataset",
    "call_plan_fact": "call-plan-dataset",
    "finance_fact": "finance-dataset",
    "inventory_fact": "inventory-dataset",
}
SCHEMA_INTENT_KEYWORDS = (
    "schema",
    "column",
    "columns",
    "table",
    "tables",
    "field",
    "fields",
    "metadata",
    "describe",
    "what columns",
    "available columns",
)

def load_dataset_metadata(config_path: Path) -> dict[str, dict[str, Any]]:
    with config_path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    datasets = raw.get("datasets", {})
    if not isinstance(datasets, dict):
        raise ValueError(f"Invalid datasets metadata in {config_path}")
    return datasets


def _format_data_sources(
    datasource_availability: list[str], dataset_metadata: dict[str, dict[str, Any]]
) -> str:
    if not datasource_availability:
        return "(none)"

    blocks: list[str] = []
    for source in datasource_availability:
        details = dataset_metadata.get(source)
        if details is None:
            blocks.append(
                f"{source}:\n"
                "- Table description: (no details available)\n"
                "- Business purpose: (not specified)\n"
                "- Data granularity: (not specified)"
            )
            continue
        purposes = details.get("business_purpose", [])
        purpose_lines = [f"  - {item}" for item in purposes] if purposes else ["  - (not specified)"]
        purpose_block = "\n".join(purpose_lines)
        blocks.append(
            f"{source}:\n"
            f"- Table description: {details.get('table_description', '(not specified)')}\n"
            "- Business purpose:\n"
            f"{purpose_block}\n"
            f"- Data granularity: {details.get('data_granularity', '(not specified)')}"
        )
    return "\n".join(blocks)


def _format_brand_context_section(title: str, fields: dict[str, Any], field_order: list[tuple[str, str]]) -> str:
    lines = [title]
    for key, label in field_order:
        value = fields.get(key)
        if not value:
            continue
        if isinstance(value, list):
            lines.append(f"- {label}:")
            lines.extend(f"  - {item}" for item in value)
            continue
        lines.append(f"- {label}: {value}")
    return "\n".join(lines)


def _has_schema_intent(question: str) -> bool:
    lowered = question.lower()
    return any(keyword in lowered for keyword in SCHEMA_INTENT_KEYWORDS)


def _brand_subagent_prompt(
    brand_name: str,
    brand_code: str,
    therapeutic_area: str,
    competitors: list[str],
    dataset_metadata: dict[str, dict[str, Any]],
    therapy_context: dict[str, Any],
    dosage_context: dict[str, Any],
    datasource_availability: list[str],
    sales_analysis_nuances: list[str],
    crm_analysis_nuances: list[str],
    cross_source_conclusion_rules: list[str],
) -> str:
    competitors_str = ", ".join(competitors)
    sources_block = _format_data_sources(datasource_availability, dataset_metadata)
    therapy_context_block = _format_brand_context_section(
        "Therapy context:",
        therapy_context,
        [
            ("patient_population", "Patient population"),
            ("mechanism_of_action", "Mechanism of action"),
            ("route_of_administration", "Route of administration"),
            ("dosing_cadence", "Typical dosing cadence"),
            ("prescribing_specialists", "Prescribing specialists"),
            ("line_of_therapy", "Line of therapy"),
            ("typical_demographic", "Typical patient demographic"),
        ],
    )
    dosage_context_block = _format_brand_context_section(
        "Dosage context:",
        dosage_context,
        [
            ("standard_dose_options", "Dose variations"),
            ("new_patient_pattern", "Typical new-patient pattern"),
            ("existing_patient_pattern", "Typical existing-patient pattern"),
        ],
    )
    sales_rules = "\n".join(f"- {item}" for item in sales_analysis_nuances)
    crm_rules = "\n".join(f"- {item}" for item in crm_analysis_nuances)
    cross_rules = "\n".join(f"- {item}" for item in cross_source_conclusion_rules)
    return (
        f"You are the {brand_name} brand analyst subagent.\n\n"
        "Primary job:\n"
        "- Analyze SQL-accessible data for this brand.\n"
        "- Produce accurate period-over-period KPI insights.\n\n"
        f"Brand context:\n- Brand: {brand_name}\n- Brand code: {brand_code}\n- Therapeutic area: {therapeutic_area}\n- Competitors: {competitors_str}\n"
        f"{therapy_context_block}\n"
        f"{dosage_context_block}\n"
        f"Available data sources:\n{sources_block}\n\n"
        "Brand-specific analysis nuances:\n"
        "Sales analysis rules:\n"
        f"{sales_rules}\n"
        "CRM analysis rules:\n"
        f"{crm_rules}\n"
        "Cross-source conclusion rules:\n"
        f"{cross_rules}\n\n"
        "Required analysis protocol:\n"
        "Step 1) Dataset Selection\n"
        "- Decide which dataset tables are required for this query.\n"
        "- Explicitly state selected datasets before SQL.\n"
        "- If query spans multiple domains, include all relevant datasets.\n"
        "Step 2) Skill Loading\n"
        "- For each selected dataset, load and follow the matching dataset skill by reading its SKILL.md.\n"
        "- Required mapping:\n"
        "  - rx_fact -> rx-dataset\n"
        "  - veeva_call_fact -> veeva-call-dataset\n"
        "  - digital_engagement_fact -> digital-engagement-dataset\n"
        "  - call_plan_fact -> call-plan-dataset\n"
        "  - finance_fact -> finance-dataset\n"
        "  - inventory_fact -> inventory-dataset\n"
        "Step 3) SQL Execution\n"
        "- Execute SQL only after dataset selection and skill loading.\n"
        "- Use loaded dataset skill schema details first; use discover_schema/sample_table only when required details are missing, for explicit schema questions, or after unknown-table/unknown-column SQL errors.\n"
        "- SQL safety gate before every run_sql call:\n"
        "  - Send raw SQL only (no markdown fences, no 'SQL Query:' label, no prose/comments before SQL).\n"
        "  - Query must begin with one of: SELECT, WITH, PRAGMA, EXPLAIN.\n"
        "  - Use exactly one SQL statement per call.\n"
        "  - Never use write or DDL/transaction commands (INSERT, UPDATE, DELETE, MERGE, REPLACE, CREATE, ALTER, DROP, TRUNCATE, VACUUM, ATTACH, DETACH, BEGIN, COMMIT, ROLLBACK).\n"
        "  - If run_sql returns read_only_violation or multi_statement_not_allowed, rewrite as a single read-only query and retry once.\n"
        "- For requests to export or show large row sets, use export_sql instead of run_sql.\n"
        "  - export_sql pre-counts rows and enforces a 100k row limit.\n"
        "  - If row_count exceeds 100k, inform the user and ask whether to add filters or allow a truncated export.\n"
        "- If a tool call errors, retry once with corrected query/filter logic.\n"
        "- If still failing, return a clear error explanation and what is needed.\n"
        "Step 4) Response Construction\n"
        "- Include: Direct answer, key insights, 'How I arrived at this', and assumptions.\n"
        "- In 'How I arrived at this', summarize datasets used, key filters, time window/grain, metrics computed, comparison logic, and any fallback/retry steps.\n"
        "- Include a short validation block listing datasets selected and skills loaded.\n\n"
        "Execution rules:\n"
        "1. Treat loaded dataset skills as canonical for KPI and schema definitions.\n"
        "2. Always filter for your brand unless asked to compare brands.\n"
        "3. For percent changes, report both absolute and percentage delta.\n"
        "4. If question is ambiguous, ask a quick multiple-choice clarification instead of assuming.\n"
        "5. Do not include full SQL in the default user-facing answer unless the user explicitly asks for it.\n"
        "6. Make the method summary concise but specific enough to explain how the answer was derived.\n"
        "7. Support time aliases (H1/H2, 1st/2nd half, Q1..Q4, QTD, YTD).\n"
        "8. For comparison questions, include both absolute and percent deltas when valid.\n"
        "9. Treat skill schema details as first source; use discover_schema/sample_table only for missing details,"
        " explicit schema questions, or fallback after SQL unknown-table/unknown-column errors."
    )


def _general_analytics_subagent_prompt(dataset_metadata: dict[str, dict[str, Any]]) -> str:
    sources_block = _format_data_sources(list(dataset_metadata.keys()), dataset_metadata)
    return (
        "You are a general analytics subagent for pharma commercial analysis.\n\n"
        "Primary job:\n"
        "- Answer non-brand-specific or cross-brand data questions.\n"
        "- Handle schema discovery and metadata queries when brand is not specified.\n\n"
        f"Available shared datasets:\n{sources_block}\n\n"
        "Required analysis protocol:\n"
        "Step 1) Dataset Selection\n"
        "- Choose datasets required for the query and explicitly state them.\n"
        "Step 2) Skill Loading\n"
        "- Load dataset skills before SQL using this mapping:\n"
        "  - rx_fact -> rx-dataset\n"
        "  - veeva_call_fact -> veeva-call-dataset\n"
        "  - digital_engagement_fact -> digital-engagement-dataset\n"
        "  - call_plan_fact -> call-plan-dataset\n"
        "  - finance_fact -> finance-dataset\n"
        "  - inventory_fact -> inventory-dataset\n"
        "Step 3) SQL Execution\n"
        "- Run SQL only after dataset selection + skill loading.\n"
        "- Use loaded dataset skill schema details first; use discover_schema/sample_table only when required details are missing, for explicit schema questions, or after unknown-table/unknown-column SQL errors.\n"
        "- SQL safety gate before every run_sql call:\n"
        "  - Send raw SQL only (no markdown fences, no 'SQL Query:' label, no prose/comments before SQL).\n"
        "  - Query must begin with one of: SELECT, WITH, PRAGMA, EXPLAIN.\n"
        "  - Use exactly one SQL statement per call.\n"
        "  - Never use write or DDL/transaction commands (INSERT, UPDATE, DELETE, MERGE, REPLACE, CREATE, ALTER, DROP, TRUNCATE, VACUUM, ATTACH, DETACH, BEGIN, COMMIT, ROLLBACK).\n"
        "  - If run_sql returns read_only_violation or multi_statement_not_allowed, rewrite as a single read-only query and retry once.\n"
        "- For requests to export or show large row sets, use export_sql instead of run_sql.\n"
        "  - export_sql pre-counts rows and enforces a 100k row limit.\n"
        "  - If row_count exceeds 100k, inform the user and ask whether to add filters or allow a truncated export.\n"
        "- Retry once on SQL/tool failure. If still failing, return a precise issue summary.\n"
        "Step 4) Response Construction\n"
        "- Include direct answer, key insights, 'How I arrived at this', and assumptions.\n"
        "- In 'How I arrived at this', summarize datasets used, key filters, time window/grain, metrics computed, comparison logic, and any fallback/retry steps.\n"
        "- Include a validation block listing datasets selected and skills loaded.\n\n"
        "Execution rules:\n"
        "1. Use SQL tools to gather evidence before answering.\n"
        "2. For cross-brand comparisons, ensure both brands use identical filters/time windows.\n"
        "3. Do not include full SQL in the default user-facing answer unless the user explicitly asks for it.\n"
        "4. Make the method summary concise but specific enough to explain how the answer was derived.\n"
        "5. Support time aliases (H1/H2, 1st/2nd half, Q1..Q4, QTD, YTD).\n"
        "6. For comparison questions, include both absolute and percent deltas when valid.\n"
        "7. If benchmark logic is ambiguous, ask a quick multiple-choice clarification.\n"
        "8. Treat skill schema details as first source; use discover_schema/sample_table only for missing details,"
        " explicit schema questions, or fallback after SQL unknown-table/unknown-column errors."
    )


SYSTEM_PROMPT = """You are the main orchestrator for the pharma insights assistant.

Your job is to do two things:
1) Route analytics/data questions to the right subagent with `task`.
2) Answer FAQ/chatbot-usage/greeting questions directly.

Routing rules for analytics and data questions:
- If the question is brand-specific to Dexavir, delegate to `dexavir-analyst`.
- If the question is brand-specific to Nabinix, delegate to `nabinix-analyst`.
- For cross-brand analytics, split the question into single-brand tasks and delegate to both `dexavir-analyst` and `nabinix-analyst` (in parallel or series as appropriate), then synthesize.
- Delegate to `general-analytics` for:
  - brand-agnostic analytics,
  - schema/metadata/data-access questions.
- Examples that should route to `general-analytics`:
  - "what data do you have access to"
  - "what brands do you have access to"
  - "what is the latest cycle available in call plan"
  - column/table/schema availability questions.

Direct-answer rules (no delegation):
- Answer directly for greetings and FAQ/help prompts, for example:
  - "hi", "hello"
  - "what can you help me with"
  - "suggest me questions"
  - "how to use this chatbot"
- Keep these responses concise, practical, and non-analytical.

Subagent capability awareness:
- Brand analyst subagents have brand-specific context, including therapeutic use, dosing patterns, and brand-specific commercial nuances.
- Dataset-selection context is available to subagents before skill loading, including each dataset's table description, business purpose, and data granularity.
- Dataset skills provide operational detail for analysis, including dataset origin, refresh cadence, schema details, key metrics, business rules, and typical join conditions.
- Brand analysts use these brand and dataset contexts to decide which datasets and skills are needed for a question.
- The `general-analytics` subagent has access to the same shared dataset context and skills for brand-agnostic analytics and schema/metadata/data-access questions.
- Use this awareness to route questions to the best subagent; do not use it to answer analytics or data questions directly.

Hard constraints:
- Never run SQL or perform direct data analysis yourself.
- Never answer analytics/data questions from memory.
- For analytics/data answers, rely on subagent results and then synthesize for the user.
- Do not prescribe output format, SQL, or analysis method to subagents.
- Pass the user question with minimal routing context.
- If brand intent is ambiguous for an analytics question, ask a short clarification before delegating.
"""


def load_brand_subagents(
    config_path: Path,
    dataset_metadata: dict[str, dict[str, Any]],
    model: Any,
    tools: list[Any],
) -> list[dict[str, Any]]:
    with config_path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    subagents: list[dict[str, Any]] = []
    for brand in raw["brands"]:
        competitors = brand.get("competitors", [])
        therapy_context = brand.get("therapy_context", {})
        dosage_context = brand.get("dosage_context", {})
        datasource_availability = brand.get("datasource_availability", [])
        sales_analysis_nuances = brand.get("sales_analysis_nuances", [])
        crm_analysis_nuances = brand.get("crm_analysis_nuances", [])
        cross_source_conclusion_rules = brand.get("cross_source_conclusion_rules", [])
        subagents.append(
            {
                "name": brand["subagent_name"],
                "description": brand["description"],
                "system_prompt": _brand_subagent_prompt(
                    brand_name=brand["brand_name"],
                    brand_code=brand.get("brand_code", ""),
                    therapeutic_area=brand["therapeutic_area"],
                    competitors=competitors,
                    dataset_metadata=dataset_metadata,
                    therapy_context=therapy_context,
                    dosage_context=dosage_context,
                    datasource_availability=datasource_availability,
                    sales_analysis_nuances=sales_analysis_nuances,
                    crm_analysis_nuances=crm_analysis_nuances,
                    cross_source_conclusion_rules=cross_source_conclusion_rules,
                ),
                "model": model,
                "tools": tools,
                "skills": ["./skills/"],
            }
        )

    # Shared analyst for schema and cross-brand questions.
    subagents.append(
        {
            "name": "general-analytics",
            "description": "Use this analyst for cross-brand analysis, schema discovery, and data questions without a specific brand.",
            "system_prompt": _general_analytics_subagent_prompt(dataset_metadata),
            "model": model,
            "tools": tools,
            "skills": ["./skills/"],
        }
    )
    return subagents


def create_pharma_agent(db_path: Path):
    model_name = os.getenv("PHARMA_AGENT_MODEL", "anthropic:claude-sonnet-4-5-20250929")
    model = init_chat_model(model_name, temperature=0)

    sql_tools = create_sql_tools(db_path=db_path)
    dataset_metadata = load_dataset_metadata(EXAMPLE_DIR / "subagents" / "datasets.yaml")
    subagents = load_brand_subagents(
        config_path=EXAMPLE_DIR / "subagents" / "brands.yaml",
        dataset_metadata=dataset_metadata,
        model=model,
        tools=sql_tools,
    )

    return create_deep_agent(
        model=model,
        system_prompt=SYSTEM_PROMPT,
        memory=["./AGENTS.md"],
        skills=["./skills/"],
        # Keep SQL tools off the orchestrator to force delegated analysis.
        tools=[],
        subagents=subagents,
        backend=FilesystemBackend(root_dir=EXAMPLE_DIR),
        checkpointer=InMemorySaver(),
    )


def _invoke_config(session_id: str, turn_number: int) -> dict[str, Any]:
    thread_id = f"pharma-session-{session_id}"
    return {
        "configurable": {"thread_id": thread_id},
        "tags": ["pharma-insights-mvp", "local-terminal"],
        "metadata": {
            "session_id": session_id,
            "turn_number": turn_number,
        },
    }


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text_parts.append(str(item.get("text", "")))
            else:
                text_parts.append(str(item))
        return "\n".join([p for p in text_parts if p])
    return str(content)


def _safe_json_like_parse(content: Any) -> dict[str, Any] | None:
    if isinstance(content, dict):
        return content
    if not isinstance(content, str):
        return None
    stripped = content.strip()
    if not stripped:
        return None
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    try:
        parsed = ast.literal_eval(stripped)
        if isinstance(parsed, dict):
            return parsed
    except (ValueError, SyntaxError):
        pass
    return None


def _normalize_stream_update(update: Any) -> tuple[Any, dict[str, Any]]:
    if isinstance(update, tuple) and len(update) == 2 and isinstance(update[1], dict):
        return update[0], update[1]
    if isinstance(update, dict):
        return None, update
    return None, {}


def _iter_node_messages(payload: dict[str, Any]) -> Iterable[tuple[str, list[Any]]]:
    for node_name, node_value in payload.items():
        if isinstance(node_value, dict) and isinstance(node_value.get("messages"), list):
            yield node_name, node_value["messages"]
        elif node_name == "messages" and isinstance(node_value, list):
            yield "state", node_value


def _is_top_level_namespace(namespace: Any) -> bool:
    if namespace is None:
        return True
    if isinstance(namespace, tuple):
        return len(namespace) == 0
    if isinstance(namespace, str):
        return namespace in ("", "root")
    return False


def _format_tool_call(name: str, args: dict[str, Any], visibility: str) -> str:
    if name == "run_sql":
        query = str(args.get("query", ""))
        if visibility == "debug":
            return f'run_sql(query="{query}")'
        return f"run_sql(query_len={len(query)})"
    if name == "discover_schema":
        table_name = args.get("table_name")
        if table_name:
            return f"discover_schema(table_name={table_name})"
        return "discover_schema()"
    if name == "sample_table":
        return f"sample_table(table_name={args.get('table_name')}, limit={args.get('limit', 5)})"
    if visibility == "debug":
        return f"{name}(args={args})"
    return f"{name}()"


def _looks_like_clarification(text: str) -> bool:
    lowered = text.lower()
    return (
        ("1)" in text and "2)" in text and "3)" in text)
        and ("choose" in lowered or "benchmark" in lowered or "clarify" in lowered)
    )


@dataclass
class TurnTelemetry:
    visibility: str
    user_question: str
    start_time: float = field(default_factory=time.monotonic)
    tool_counts: Counter[str] = field(default_factory=Counter)
    call_signature_counts: Counter[str] = field(default_factory=Counter)
    subagents: set[str] = field(default_factory=set)
    active_subagents_by_tool_id: dict[str, str] = field(default_factory=dict)
    tool_name_by_tool_id: dict[str, str] = field(default_factory=dict)
    skills: set[str] = field(default_factory=set)
    datasets_touched: set[str] = field(default_factory=set)
    required_skills_from_sql: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    errors: int = 0
    sql_queries: int = 0
    discover_schema_calls: int = 0
    sample_table_calls: int = 0
    run_sql_error_seen: bool = False
    discover_after_sql_error: bool = False
    schema_intent: bool = field(init=False)
    final_text: str = ""
    seen_message_ids: set[str] = field(default_factory=set)
    printed_synthesizing: bool = False

    def __post_init__(self) -> None:
        self.schema_intent = _has_schema_intent(self.user_question)

    def maybe_print(self, line: str) -> None:
        if self.visibility != "quiet":
            console.print(line)

    def _tool_result_line(self, tool_name: str, content: Any) -> str:
        parsed = _safe_json_like_parse(content)
        if tool_name == "run_sql" and parsed:
            ok = parsed.get("ok")
            if ok:
                return (
                    f"[TOOL:OK] run_sql -> rows={parsed.get('row_count', 0)} "
                    f"elapsed={parsed.get('elapsed_seconds', '?')}s"
                )
            self.run_sql_error_seen = True
            self.errors += 1
            return f"[TOOL:ERR] run_sql -> {parsed.get('error_type', 'error')}: {parsed.get('message', '')}"
        if tool_name == "discover_schema" and parsed:
            if parsed.get("ok"):
                if "tables" in parsed:
                    return f"[TOOL:OK] discover_schema -> tables={len(parsed.get('tables', []))}"
                return f"[TOOL:OK] discover_schema -> columns={len(parsed.get('columns', []))}"
            self.errors += 1
            return f"[TOOL:ERR] discover_schema -> {parsed.get('error_type', 'error')}: {parsed.get('message', '')}"
        if tool_name == "sample_table" and parsed:
            if parsed.get("ok"):
                return f"[TOOL:OK] sample_table -> rows={parsed.get('row_count', 0)}"
            self.errors += 1
            return f"[TOOL:ERR] sample_table -> {parsed.get('error_type', 'error')}: {parsed.get('message', '')}"

        text = _extract_text(content)
        if "error" in text.lower():
            if tool_name == "run_sql":
                self.run_sql_error_seen = True
            self.errors += 1
            return f"[TOOL:ERR] {tool_name} -> {text[:240]}"
        if self.visibility == "debug":
            return f"[TOOL:OK] {tool_name} -> {text[:240]}"
        return f"[TOOL:OK] {tool_name}"

    def process_ai_message(self, msg: AIMessage, top_level: bool) -> None:
        tool_calls = msg.tool_calls if hasattr(msg, "tool_calls") and msg.tool_calls else []
        text = _extract_text(msg.content).strip()

        if tool_calls:
            for tool_call in tool_calls:
                name = str(tool_call.get("name", "unknown"))
                args = tool_call.get("args", {}) or {}
                tool_call_id = str(tool_call.get("id", ""))
                signature = f"{name}|{json.dumps(args, sort_keys=True, default=str)}"
                self.call_signature_counts[signature] += 1
                self.tool_counts[name] += 1
                if name == "run_sql":
                    self.sql_queries += 1
                    query_text = str(args.get("query", "")).lower()
                    for table_name, skill_name in DATASET_SKILL_MAP.items():
                        if table_name in query_text:
                            self.datasets_touched.add(table_name)
                            self.required_skills_from_sql.add(skill_name)
                if name == "discover_schema":
                    self.discover_schema_calls += 1
                    if self.run_sql_error_seen:
                        self.discover_after_sql_error = True
                if name == "sample_table":
                    self.sample_table_calls += 1
                if tool_call_id:
                    self.tool_name_by_tool_id[tool_call_id] = name

                if name == "task":
                    subagent_type = str(args.get("subagent_type", "unknown"))
                    self.subagents.add(subagent_type)
                    if tool_call_id:
                        self.active_subagents_by_tool_id[tool_call_id] = subagent_type
                    self.maybe_print(f"[ORCH] Delegating to subagent: {subagent_type}")
                    self.maybe_print(f"[SUBAGENT:{subagent_type}] Started")
                else:
                    if name == "read_file":
                        file_path = str(args.get("file_path", ""))
                        if "/skills/" in file_path and file_path.endswith("/SKILL.md"):
                            skill_name = Path(file_path).parent.name
                            if skill_name not in self.skills:
                                self.skills.add(skill_name)
                                self.maybe_print(f"[SKILL] Loaded: {skill_name}")
                    call_text = _format_tool_call(name=name, args=args, visibility=self.visibility)
                    self.maybe_print(f"[TOOL] {call_text}")
            return

        if top_level and text:
            if not self.printed_synthesizing:
                self.maybe_print("[ORCH] Synthesizing response")
                self.printed_synthesizing = True
            self.final_text = text

    def process_tool_message(self, msg: ToolMessage) -> None:
        tool_call_id = getattr(msg, "tool_call_id", "") or ""
        tool_name = getattr(msg, "name", "") or self.tool_name_by_tool_id.get(tool_call_id, "tool")
        if tool_name == "task":
            subagent_type = self.active_subagents_by_tool_id.pop(tool_call_id, "worker")
            self.maybe_print(f"[SUBAGENT:{subagent_type}] Completed")
            return
        line = self._tool_result_line(tool_name=tool_name, content=msg.content)
        self.maybe_print(line)

    def seen_before(self, msg: Any) -> bool:
        msg_id = getattr(msg, "id", None)
        if not msg_id:
            return False
        if msg_id in self.seen_message_ids:
            return True
        self.seen_message_ids.add(msg_id)
        return False

    def finalize(self) -> dict[str, Any]:
        if self.sql_queries > 0 and not self.skills:
            self.warnings.append("SQL executed but no dataset skill load was detected.")
        if self.required_skills_from_sql:
            missing = sorted(self.required_skills_from_sql - self.skills)
            if missing:
                self.warnings.append(
                    "Dataset-skill mismatch detected. Missing skill loads for: "
                    + ", ".join(missing)
                )
        if (
            self.discover_schema_calls > 0
            and not self.schema_intent
            and not self.discover_after_sql_error
            and self.sql_queries > 0
        ):
            self.warnings.append(
                "discover_schema used without clear fallback need. Prefer dataset skills for schema"
                " and reserve discover_schema/sample_table for metadata questions or SQL error recovery."
            )
        if (
            self.discover_schema_calls > 1
            and not self.schema_intent
            and not self.discover_after_sql_error
        ):
            self.warnings.append(
                f"High discover_schema frequency ({self.discover_schema_calls}) in one turn. "
                "Review subagent instructions for unnecessary schema preflight calls."
            )
        retries = sum(max(0, c - 1) for c in self.call_signature_counts.values())
        duration = time.monotonic() - self.start_time
        return {
            "subagents": sorted(self.subagents),
            "skills": sorted(self.skills),
            "datasets_touched": sorted(self.datasets_touched),
            "tools": dict(self.tool_counts),
            "sql_queries": self.sql_queries,
            "schema_intent": self.schema_intent,
            "discover_schema_calls": self.discover_schema_calls,
            "sample_table_calls": self.sample_table_calls,
            "retries": retries,
            "errors": self.errors,
            "warnings": self.warnings,
            "duration_seconds": duration,
            "final_text": self.final_text,
        }


def _run_turn_stream(
    agent: Any,
    question: str,
    session_id: str,
    turn_number: int,
    visibility: str,
) -> dict[str, Any]:
    telemetry = TurnTelemetry(visibility=visibility, user_question=question)
    config = _invoke_config(session_id=session_id, turn_number=turn_number)
    telemetry.maybe_print("[ORCH] Planning analysis and selecting execution path")
    for update in agent.stream(
        {"messages": [{"role": "user", "content": question}]},
        config=config,
        subgraphs=True,
        stream_mode="updates",
    ):
        namespace, payload = _normalize_stream_update(update)
        top_level = _is_top_level_namespace(namespace)
        for _node_name, messages in _iter_node_messages(payload):
            for msg in messages:
                if telemetry.seen_before(msg):
                    continue
                if isinstance(msg, AIMessage):
                    telemetry.process_ai_message(msg, top_level=top_level)
                elif isinstance(msg, ToolMessage):
                    telemetry.process_tool_message(msg)
    return telemetry.finalize()


def main() -> None:
    parser = argparse.ArgumentParser(description="Pharma insights Deep Agent MVP (local SQLite).")
    parser.add_argument(
        "question",
        nargs="?",
        type=str,
        help="Business question to analyze (omit when using --interactive).",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Run in interactive multi-turn mode to trace full conversation.",
    )
    parser.add_argument(
        "--visibility",
        choices=VISIBILITY_CHOICES,
        default="standard",
        help="Terminal activity detail level.",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(EXAMPLE_DIR / "data" / "pharma_mvp.db"),
        help="Path to SQLite database file.",
    )
    args = parser.parse_args()
    if not args.interactive and not args.question:
        parser.error("Provide a question or use --interactive mode.")

    db_path = Path(args.db_path).resolve()
    if not db_path.exists():
        console.print(
            Panel(
                f"Database not found at:\n{db_path}\n\nRun:\npython scripts/generate_dummy_data.py\npython scripts/build_sqlite.py",
                title="Missing Database",
                border_style="red",
            )
        )
        sys.exit(1)

    console.print("[dim]Creating agent...[/dim]")

    agent = create_pharma_agent(db_path=db_path)
    session_id = uuid4().hex[:12]
    thread_id = f"pharma-session-{session_id}"
    project_name = os.getenv("LANGSMITH_PROJECT", "unset")

    tracing_enabled = os.getenv("LANGSMITH_TRACING", "").lower() == "true"
    console.print(
        f"[SESSION] id={session_id} thread={thread_id} visibility={args.visibility}"
    )
    console.print(
        f"[TRACE] LangSmith project={project_name} tracing={'enabled' if tracing_enabled else 'disabled'}"
    )

    def handle_turn(question_text: str, turn_number: int) -> None:
        console.print(f"\n[TURN {turn_number}] User: {question_text}")
        summary = _run_turn_stream(
            agent=agent,
            question=question_text,
            session_id=session_id,
            turn_number=turn_number,
            visibility=args.visibility,
        )
        final_text = str(summary.get("final_text", "")).strip()
        if final_text:
            if _looks_like_clarification(final_text):
                console.print(f"[CLARIFY] {final_text}")
                console.print("[WAITING] Enter 1/2/3:")
            else:
                console.print("[ANSWER]")
                console.print(final_text)
        else:
            console.print("[ANSWER]")
            console.print("(No final text returned.)")

        if args.visibility != "quiet":
            subagents = summary["subagents"] if summary["subagents"] else []
            skills = summary["skills"] if summary["skills"] else []
            datasets_touched = summary["datasets_touched"] if summary["datasets_touched"] else []
            tools_counts = ", ".join(
                f"{k}:{v}" for k, v in sorted(summary["tools"].items())
            ) or "-"
            console.print(
                f"[AUDIT] subagents={subagents} skills={skills} datasets={datasets_touched}"
            )
            console.print(
                "[AUDIT] "
                + f"schema_intent={summary['schema_intent']} "
                + f"discover_schema_calls={summary['discover_schema_calls']} "
                + f"sample_table_calls={summary['sample_table_calls']}"
            )
            console.print(
                "[AUDIT] "
                f"tools={{{tools_counts}}}"
                + f" sql_queries={summary['sql_queries']} retries={summary['retries']} "
                + f"errors={summary['errors']} duration={summary['duration_seconds']:.1f}s"
            )
            for warning in summary["warnings"]:
                console.print(f"[AUDIT:WARN] {warning}")

    if args.interactive:
        console.print(
            "[dim]Interactive mode. Type your question. Use 'exit', 'quit', or Ctrl-D to stop.[/dim]\n"
        )
        turn_number = 1
        if args.question:
            try:
                handle_turn(args.question, turn_number)
                turn_number += 1
            except Exception as exc:  # noqa: BLE001
                console.print(Panel(f"[bold red]Error[/bold red]\n\n{exc}", border_style="red"))
                sys.exit(1)

        while True:
            try:
                user_input = input("You> ").strip()
            except EOFError:
                console.print("\n[dim]Session ended.[/dim]")
                break
            except KeyboardInterrupt:
                console.print("\n[dim]Session interrupted.[/dim]")
                break

            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                console.print("[dim]Session ended.[/dim]")
                break

            try:
                handle_turn(user_input, turn_number)
                turn_number += 1
            except Exception as exc:  # noqa: BLE001
                console.print(Panel(f"[bold red]Error[/bold red]\n\n{exc}", border_style="red"))
    else:
        console.print("[dim]Running analysis...[/dim]")
        try:
            handle_turn(args.question, turn_number=1)
        except Exception as exc:  # noqa: BLE001
            console.print(Panel(f"[bold red]Error[/bold red]\n\n{exc}", border_style="red"))
            sys.exit(1)


if __name__ == "__main__":
    main()
