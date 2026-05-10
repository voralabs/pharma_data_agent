"""Shared runtime for the pharma insights agent CLI and web UI."""

from __future__ import annotations

import ast
import json
import os
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable
from uuid import uuid4

import yaml
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from tools.sql_tools import create_sql_tools

load_dotenv()

EXAMPLE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = EXAMPLE_DIR / "data" / "pharma_mvp.db"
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
TIME_KEY_HINTS = ("date", "day", "week", "month", "quarter", "year", "period", "cycle")
QUARTER_VALUE_RE = re.compile(r"^q[1-4](?:\s+\d{4})?$", re.IGNORECASE)
HALF_VALUE_RE = re.compile(r"^h[12](?:\s+\d{4})?$", re.IGNORECASE)
YEAR_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])(?:-\d{2})?$")
YEAR_ONLY_RE = re.compile(r"^\d{4}$")


@dataclass
class TurnEvent:
    kind: str
    line: str
    active_status: str | None = None
    activity_detail: str | None = None
    status_bar_message: str | None = None


@dataclass
class ArtifactTable:
    id: str
    type: str
    title: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool


@dataclass
class ArtifactChartCandidate:
    id: str
    type: str
    chart_type: str
    title: str
    x_key: str
    series: list[str]
    rows: list[dict[str, Any]]


@dataclass
class ArtifactExport:
    id: str
    type: str
    title: str
    path: str
    format: str
    row_count: int
    exported_rows: int
    truncated: bool
    columns: list[str]


TurnArtifact = ArtifactTable | ArtifactChartCandidate | ArtifactExport


@dataclass
class TurnResult:
    final_text: str
    events: list[TurnEvent]
    artifacts: list[TurnArtifact]
    subagents: list[str]
    skills: list[str]
    datasets_touched: list[str]
    tools: dict[str, int]
    sql_queries: int
    schema_intent: bool
    discover_schema_calls: int
    sample_table_calls: int
    retries: int
    errors: int
    warnings: list[str]
    duration_seconds: float


SYSTEM_PROMPT = """You are the main orchestrator for the pharma insights assistant.

Your job is to do two things:
1) Route analytics/data questions to the right subagent with `task`.
2) Answer FAQ/chatbot-usage/greeting questions directly.

Routing rules for analytics and data questions:
- If the question is brand-specific to Dexavir, delegate to `dexavir-analyst`.
- If the question is brand-specific to Nabinix, delegate to `nabinix-analyst`.
- For cross-brand analytics, split the question into single-brand tasks and delegate to both `dexavir-analyst` and `nabinix-analyst` (in parallel or series as appropriate), then synthesize.
- For brand-agnostic analytics, schema/metadata questions, and data-access questions without a specified brand, delegate to both `dexavir-analyst` and `nabinix-analyst`, then synthesize the shared answer.
- Examples that should be delegated to both brand analysts:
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
- Use this awareness to route questions to the best brand analyst or analyst pair; do not use it to answer analytics or data questions directly.

Hard constraints:
- Never run SQL or perform direct data analysis yourself.
- Never answer analytics, schema, metadata, or data-access questions from memory.
- For analytics, schema, metadata, and data-access answers, rely on brand-analyst results and then synthesize for the user.
- Never use dataset or analysis skills directly.
- Do not prescribe output format, SQL, or analysis method to subagents.
- Pass the user question with minimal routing context.
- If brand intent is ambiguous for an analytics question, ask a short clarification before delegating.
"""


def new_session_id() -> str:
    return uuid4().hex[:12]


def serialize_turn_event(event: TurnEvent) -> dict[str, Any]:
    return asdict(event)


def serialize_artifact(artifact: TurnArtifact) -> dict[str, Any]:
    return asdict(artifact)


def serialize_turn_result(result: TurnResult) -> dict[str, Any]:
    return {
        "final_text": result.final_text,
        "events": [serialize_turn_event(event) for event in result.events],
        "artifacts": [serialize_artifact(artifact) for artifact in result.artifacts],
        "subagents": result.subagents,
        "skills": result.skills,
        "datasets_touched": result.datasets_touched,
        "tools": result.tools,
        "sql_queries": result.sql_queries,
        "schema_intent": result.schema_intent,
        "discover_schema_calls": result.discover_schema_calls,
        "sample_table_calls": result.sample_table_calls,
        "retries": result.retries,
        "errors": result.errors,
        "warnings": result.warnings,
        "duration_seconds": result.duration_seconds,
    }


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
        "9. Treat skill schema details as first source; use discover_schema/sample_table only for missing details, explicit schema questions, or fallback after SQL unknown-table/unknown-column errors."
    )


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
        skills=[],
        tools=[],
        subagents=subagents,
        backend=FilesystemBackend(root_dir=EXAMPLE_DIR),
        checkpointer=InMemorySaver(),
    )


def build_invoke_config(session_id: str, turn_number: int, channel: str = "local-terminal") -> dict[str, Any]:
    thread_id = f"pharma-session-{session_id}"
    return {
        "configurable": {"thread_id": thread_id},
        "tags": ["pharma-insights-mvp", channel],
        "metadata": {
            "session_id": session_id,
            "turn_number": turn_number,
            "channel": channel,
        },
    }


def extract_text(content: Any) -> str:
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


def safe_json_like_parse(content: Any) -> dict[str, Any] | None:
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
    if name == "export_sql":
        return f"export_sql(max_rows={args.get('max_rows', 100000)})"
    if visibility == "debug":
        return f"{name}(args={args})"
    return f"{name}()"


def looks_like_clarification(text: str) -> bool:
    lowered = text.lower()
    return (
        ("1)" in text and "2)" in text and "3)" in text)
        and ("choose" in lowered or "benchmark" in lowered or "clarify" in lowered)
    )


def _pretty_name(value: str) -> str:
    return value.replace("-", " ").replace("_", " ")


def _display_subagent_name(subagent_type: str) -> str:
    labels = {
        "dexavir-analyst": "Dexavir Agent",
        "nabinix-analyst": "Nabinix Agent",
    }
    return labels.get(subagent_type, _pretty_name(subagent_type).title())


def _display_skill_name(skill_name: str) -> str:
    labels = {
        "rx-dataset": "RX Data",
        "veeva-call-dataset": "Veeva Call Data",
        "digital-engagement-dataset": "Digital Engagement Data",
        "call-plan-dataset": "Call Plan Data",
        "finance-dataset": "Finance Data",
        "inventory-dataset": "Inventory Data",
    }
    return labels.get(skill_name, _pretty_name(skill_name).title())


def _friendly_activity_for_tool(name: str, args: dict[str, Any]) -> str:
    if name == "run_sql":
        return "Checking the numbers"
    if name == "discover_schema":
        table_name = args.get("table_name")
        if table_name:
            return f"Inspecting the {_pretty_name(str(table_name))} layout"
        return "Inspecting the table layout"
    if name == "sample_table":
        table_name = args.get("table_name")
        if table_name:
            return f"Sampling a few rows from {_pretty_name(str(table_name))}"
        return "Sampling a few rows"
    if name == "export_sql":
        return "Packing the results into an export"
    if name == "read_file":
        file_path = str(args.get("file_path", ""))
        if "/skills/" in file_path and file_path.endswith("/SKILL.md"):
            skill_name = Path(file_path).parent.name
            return f"Combing through {skill_name}"
        return "Reading through the supporting notes"
    return f"Working through {_pretty_name(name)}"


def _friendly_activity_for_tool_result(tool_name: str, line: str) -> str:
    lowered = line.lower()
    if tool_name == "run_sql":
        if "[tool:err]" in lowered:
            if "read_only_violation" in lowered:
                return "Adjusting the query to stay read-only"
            if "unknown" in lowered and ("column" in lowered or "table" in lowered):
                return "Rechecking the table details"
            return "Working through a query issue"
        return "Reviewing what came back"
    if tool_name == "discover_schema":
        return "Reviewing the table details"
    if tool_name == "sample_table":
        return "Reviewing the sample rows"
    if tool_name == "export_sql":
        if "[tool:err]" in lowered:
            return "Adjusting the export setup"
        return "Finishing the export"
    return "Moving to the next step"


def _normalize_numeric(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip().replace(",", "")
        if not stripped:
            return None
        try:
            return float(stripped)
        except ValueError:
            return None
    return None


def _looks_time_like_value(value: Any) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    if not text:
        return False
    return bool(
        YEAR_MONTH_RE.match(text)
        or YEAR_ONLY_RE.match(text)
        or QUARTER_VALUE_RE.match(text)
        or HALF_VALUE_RE.match(text)
    )


def _looks_time_like_key(column: str, values: list[Any]) -> bool:
    lowered = column.lower()
    if any(hint in lowered for hint in TIME_KEY_HINTS):
        return True
    sample = [value for value in values if value not in (None, "")][:5]
    return bool(sample) and all(_looks_time_like_value(value) for value in sample)


def _infer_chart_candidate(table: ArtifactTable, artifact_number: int) -> ArtifactChartCandidate | None:
    if not table.columns or not table.rows:
        return None

    x_key = table.columns[0]
    x_values = [row.get(x_key) for row in table.rows]
    numeric_series: list[str] = []
    for column in table.columns[1:]:
        numeric_values = [_normalize_numeric(row.get(column)) for row in table.rows]
        non_null = [value for value in numeric_values if value is not None]
        if non_null and len(non_null) == len(table.rows):
            numeric_series.append(column)

    if not numeric_series:
        return None

    if _looks_time_like_key(x_key, x_values) and 1 <= len(numeric_series) <= 3:
        return ArtifactChartCandidate(
            id=f"chart-{artifact_number}",
            type="chart_candidate",
            chart_type="line",
            title=f"{table.title} chart",
            x_key=x_key,
            series=numeric_series[:3],
            rows=table.rows,
        )

    if len(numeric_series) == 1 and len(table.rows) <= 20:
        return ArtifactChartCandidate(
            id=f"chart-{artifact_number}",
            type="chart_candidate",
            chart_type="bar",
            title=f"{table.title} chart",
            x_key=x_key,
            series=[numeric_series[0]],
            rows=table.rows,
        )

    return None


@dataclass
class TurnTelemetry:
    visibility: str
    user_question: str
    event_callback: Callable[[TurnEvent], None] | None = None
    artifact_callback: Callable[[TurnArtifact], None] | None = None
    start_time: float = field(default_factory=time.monotonic)
    tool_counts: Counter[str] = field(default_factory=Counter)
    call_signature_counts: Counter[str] = field(default_factory=Counter)
    subagents: set[str] = field(default_factory=set)
    active_subagents: set[str] = field(default_factory=set)
    active_subagents_by_tool_id: dict[str, str] = field(default_factory=dict)
    tool_name_by_tool_id: dict[str, str] = field(default_factory=dict)
    tool_args_by_tool_id: dict[str, dict[str, Any]] = field(default_factory=dict)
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
    events: list[TurnEvent] = field(default_factory=list)
    artifacts: list[TurnArtifact] = field(default_factory=list)
    phase: str = "planning"
    current_activity_detail: str | None = None
    current_status_bar_message: str | None = None
    artifact_counts: Counter[str] = field(default_factory=Counter)

    def __post_init__(self) -> None:
        self.schema_intent = _has_schema_intent(self.user_question)

    def _current_status(self) -> str | None:
        if self.phase == "synthesizing":
            return "Synthesizing response"
        if self.active_subagents:
            subagents = ", ".join(sorted(self.active_subagents))
            return f"Running {subagents}"
        if self.phase == "planning":
            return "Planning"
        return None

    def _emit_event(
        self,
        kind: str,
        line: str,
        activity_detail: str | None = None,
        status_bar_message: str | None = None,
    ) -> None:
        if activity_detail is not None:
            self.current_activity_detail = activity_detail
        if status_bar_message is not None:
            self.current_status_bar_message = status_bar_message
        event = TurnEvent(
            kind=kind,
            line=line,
            active_status=self._current_status(),
            activity_detail=self.current_activity_detail,
            status_bar_message=self.current_status_bar_message,
        )
        self.events.append(event)
        if self.event_callback:
            self.event_callback(event)

    def _emit_artifact(self, artifact: TurnArtifact) -> None:
        self.artifacts.append(artifact)
        if self.artifact_callback:
            self.artifact_callback(artifact)

    def _current_active_agent_label(self) -> str | None:
        if len(self.active_subagents) == 1:
            return _display_subagent_name(next(iter(self.active_subagents)))
        return None

    def _status_message_for_tool_call(self, tool_name: str, args: dict[str, Any]) -> str | None:
        agent_label = self._current_active_agent_label()
        if tool_name == "write_todos":
            if agent_label:
                return f"{agent_label} creating a plan"
            return "Sketching out a plan"
        if tool_name == "run_sql":
            return "Querying Database"
        if tool_name == "discover_schema":
            return "Inspecting the data model"
        if tool_name == "sample_table":
            return "Reviewing sample rows"
        if tool_name == "export_sql":
            return "Preparing a data export"
        return None

    def _tool_result_line(self, tool_name: str, parsed: dict[str, Any] | None, content: Any) -> str:
        if tool_name == "run_sql" and parsed:
            if parsed.get("ok"):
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
        if tool_name == "export_sql" and parsed:
            if parsed.get("ok"):
                return (
                    f"[TOOL:OK] export_sql -> exported_rows={parsed.get('exported_rows', 0)} "
                    f"path={parsed.get('output_path', '')}"
                )
            self.errors += 1
            return f"[TOOL:ERR] export_sql -> {parsed.get('error_type', 'error')}: {parsed.get('message', '')}"

        text = extract_text(content)
        if "error" in text.lower():
            if tool_name == "run_sql":
                self.run_sql_error_seen = True
            self.errors += 1
            return f"[TOOL:ERR] {tool_name} -> {text[:240]}"
        if self.visibility == "debug":
            return f"[TOOL:OK] {tool_name} -> {text[:240]}"
        return f"[TOOL:OK] {tool_name}"

    def _next_artifact_number(self, kind: str) -> int:
        self.artifact_counts[kind] += 1
        return self.artifact_counts[kind]

    def _build_table_artifacts(self, parsed: dict[str, Any], args: dict[str, Any]) -> list[TurnArtifact]:
        columns = [str(column) for column in parsed.get("columns", [])]
        rows = parsed.get("rows", []) or []
        if not columns:
            return []
        number = self._next_artifact_number("table")
        table = ArtifactTable(
            id=f"table-{number}",
            type="table",
            title=f"Query Result {number}",
            columns=columns,
            rows=rows,
            row_count=int(parsed.get("row_count", len(rows))),
            truncated=bool(parsed.get("truncated", False)),
        )
        artifacts: list[TurnArtifact] = [table]
        chart = _infer_chart_candidate(table, self._next_artifact_number("chart"))
        if chart is not None:
            artifacts.append(chart)
        return artifacts

    def _build_export_artifact(self, parsed: dict[str, Any]) -> ArtifactExport:
        number = self._next_artifact_number("export")
        return ArtifactExport(
            id=f"export-{number}",
            type="export",
            title=f"Export {number}",
            path=str(parsed.get("output_path", "")),
            format="csv",
            row_count=int(parsed.get("row_count", 0)),
            exported_rows=int(parsed.get("exported_rows", 0)),
            truncated=bool(parsed.get("truncated", False)),
            columns=[str(column) for column in parsed.get("columns", [])],
        )

    def process_ai_message(self, msg: AIMessage, top_level: bool) -> None:
        tool_calls = msg.tool_calls if hasattr(msg, "tool_calls") and msg.tool_calls else []
        text = extract_text(msg.content).strip()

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
                    self.tool_args_by_tool_id[tool_call_id] = args

                if name == "task":
                    self.phase = "running"
                    subagent_type = str(args.get("subagent_type", "unknown"))
                    self.subagents.add(subagent_type)
                    self.active_subagents.add(subagent_type)
                    if tool_call_id:
                        self.active_subagents_by_tool_id[tool_call_id] = subagent_type
                    agent_label = _display_subagent_name(subagent_type)
                    self._emit_event(
                        "subagent_start",
                        f"[ORCH] Delegating to subagent: {subagent_type}",
                        activity_detail=f"Handing this to {agent_label}",
                        status_bar_message=f"Invoking {agent_label}",
                    )
                    self._emit_event(
                        "subagent_start",
                        f"[SUBAGENT:{subagent_type}] Started",
                        activity_detail=f"{agent_label} is getting started",
                    )
                else:
                    if name == "read_file":
                        file_path = str(args.get("file_path", ""))
                        if "/skills/" in file_path and file_path.endswith("/SKILL.md"):
                            skill_name = Path(file_path).parent.name
                            if skill_name not in self.skills:
                                self.skills.add(skill_name)
                                self._emit_event(
                                    "skill_loaded",
                                    f"[SKILL] Loaded: {skill_name}",
                                    activity_detail=f"Combing through {skill_name}",
                                    status_bar_message=f"Combing through {_display_skill_name(skill_name)}",
                                )
                    call_text = _format_tool_call(name=name, args=args, visibility=self.visibility)
                    self._emit_event(
                        "tool_call",
                        f"[TOOL] {call_text}",
                        activity_detail=_friendly_activity_for_tool(name=name, args=args),
                        status_bar_message=self._status_message_for_tool_call(tool_name=name, args=args),
                    )
            return

        if top_level and text:
            if self.phase != "synthesizing":
                self.phase = "synthesizing"
                self._emit_event(
                    "synthesizing",
                    "[ORCH] Synthesizing response",
                    activity_detail="Pulling the answer together",
                    status_bar_message="Summarizing final response",
                )
            self.final_text = text

    def process_tool_message(self, msg: ToolMessage) -> None:
        tool_call_id = getattr(msg, "tool_call_id", "") or ""
        tool_name = getattr(msg, "name", "") or self.tool_name_by_tool_id.get(tool_call_id, "tool")
        if tool_name == "task":
            subagent_type = self.active_subagents_by_tool_id.pop(tool_call_id, "worker")
            self.active_subagents.discard(subagent_type)
            if not self.active_subagents and self.phase == "running":
                self.phase = "planning"
            agent_label = _display_subagent_name(subagent_type)
            self._emit_event(
                "subagent_complete",
                f"[SUBAGENT:{subagent_type}] Completed",
                activity_detail=f"Wrapping up {agent_label}",
                status_bar_message=f"{agent_label} wrapping up analysis",
            )
            return

        parsed = safe_json_like_parse(msg.content)
        line = self._tool_result_line(tool_name=tool_name, parsed=parsed, content=msg.content)
        self._emit_event(
            "tool_result",
            line,
            activity_detail=_friendly_activity_for_tool_result(tool_name=tool_name, line=line),
        )

        if not parsed or not parsed.get("ok"):
            return

        args = self.tool_args_by_tool_id.get(tool_call_id, {})
        if tool_name == "run_sql":
            for artifact in self._build_table_artifacts(parsed, args):
                self._emit_artifact(artifact)
        elif tool_name == "export_sql":
            self._emit_artifact(self._build_export_artifact(parsed))

    def seen_before(self, msg: Any) -> bool:
        msg_id = getattr(msg, "id", None)
        if not msg_id:
            return False
        if msg_id in self.seen_message_ids:
            return True
        self.seen_message_ids.add(msg_id)
        return False

    def finalize(self) -> TurnResult:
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
        tools_counts = ", ".join(f"{k}:{v}" for k, v in sorted(self.tool_counts.items())) or "-"
        self.phase = "done"
        self._emit_event(
            "audit",
            f"[AUDIT] subagents={sorted(self.subagents)} skills={sorted(self.skills)} datasets={sorted(self.datasets_touched)}",
        )
        self._emit_event(
            "audit",
            "[AUDIT] "
            + f"schema_intent={self.schema_intent} "
            + f"discover_schema_calls={self.discover_schema_calls} "
            + f"sample_table_calls={self.sample_table_calls}",
        )
        self._emit_event(
            "audit",
            "[AUDIT] "
            + f"tools={{{tools_counts}}} sql_queries={self.sql_queries} retries={retries} "
            + f"errors={self.errors} duration={duration:.1f}s",
        )
        for warning in self.warnings:
            self._emit_event("warning", f"[AUDIT:WARN] {warning}")
        return TurnResult(
            final_text=self.final_text,
            events=self.events,
            artifacts=self.artifacts,
            subagents=sorted(self.subagents),
            skills=sorted(self.skills),
            datasets_touched=sorted(self.datasets_touched),
            tools=dict(self.tool_counts),
            sql_queries=self.sql_queries,
            schema_intent=self.schema_intent,
            discover_schema_calls=self.discover_schema_calls,
            sample_table_calls=self.sample_table_calls,
            retries=retries,
            errors=self.errors,
            warnings=self.warnings,
            duration_seconds=duration,
        )


def run_turn(
    agent: Any,
    question: str,
    session_id: str,
    turn_number: int,
    visibility: str = "standard",
    channel: str = "local-terminal",
    event_callback: Callable[[TurnEvent], None] | None = None,
    artifact_callback: Callable[[TurnArtifact], None] | None = None,
) -> TurnResult:
    telemetry = TurnTelemetry(
        visibility=visibility,
        user_question=question,
        event_callback=event_callback,
        artifact_callback=artifact_callback,
    )
    telemetry._emit_event(
        "planning",
        "[ORCH] Planning analysis and selecting execution path",
        activity_detail="Figuring out the best path",
        status_bar_message="Pondering over your question",
    )
    config = build_invoke_config(session_id=session_id, turn_number=turn_number, channel=channel)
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
