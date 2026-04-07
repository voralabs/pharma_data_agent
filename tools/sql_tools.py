"""SQLite tools with practical error handling for the pharma MVP agent."""

from __future__ import annotations

import csv
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

from langchain.tools import tool

READ_ONLY_PATTERN = re.compile(r"^\s*(SELECT|WITH|PRAGMA|EXPLAIN)\b", re.IGNORECASE)
MULTI_STATEMENT_PATTERN = re.compile(r";\s*\S")
VALID_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
EXPORT_READ_ONLY_PATTERN = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)
MAX_EXPORT_ROWS = 100_000


def _strip_trailing_semicolon(sql: str) -> str:
    return sql.rstrip().rstrip(";").rstrip()


def _validate_read_only_query(cleaned: str) -> dict[str, Any] | None:
    if not cleaned:
        return {
            "ok": False,
            "error_type": "empty_query",
            "message": "Query is empty.",
            "hint": "Provide a SELECT, WITH, PRAGMA, or EXPLAIN statement.",
        }
    if not READ_ONLY_PATTERN.match(cleaned):
        return {
            "ok": False,
            "error_type": "read_only_violation",
            "message": "Only read-only queries are allowed.",
            "hint": "Use SELECT/WITH/PRAGMA/EXPLAIN only.",
        }
    if MULTI_STATEMENT_PATTERN.search(cleaned):
        return {
            "ok": False,
            "error_type": "multi_statement_not_allowed",
            "message": "Only one SQL statement is allowed per call.",
            "hint": "Submit a single query and chain logic with CTEs if needed.",
        }
    return None


def _to_python_row(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


def _classify_error(error: Exception) -> tuple[str, str]:
    text = str(error).lower()
    if "no such table" in text:
        return "missing_table", "Check table name with discover_schema() and retry."
    if "no such column" in text:
        return "missing_column", "Check available columns with discover_schema(table_name=...)."
    if "syntax error" in text:
        return "syntax_error", "Review SQL syntax and aliases, then retry."
    if "interrupted" in text:
        return "timeout", "Query exceeded timeout. Narrow filters or aggregate earlier."
    if "readonly" in text or "read-only" in text:
        return "read_only_violation", "Only read-only SQL is allowed in this tool."
    return "sql_error", "Retry with simpler SQL and explicit table aliases."


def create_sql_tools(db_path: str | Path) -> list:
    """Create SQL tools bound to a local SQLite file."""

    db_path = Path(db_path).resolve()

    def _connect() -> sqlite3.Connection:
        if not db_path.exists():
            raise FileNotFoundError(f"Database not found at: {db_path}")
        uri = f"file:{db_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    @tool
    def discover_schema(table_name: Optional[str] = None) -> dict[str, Any]:
        """Discover available tables and columns.

        Args:
            table_name: Optional table name. If provided, return detailed schema for that table.
        """
        try:
            with _connect() as conn:
                cursor = conn.cursor()
                if table_name:
                    if not VALID_IDENTIFIER.match(table_name):
                        return {
                            "ok": False,
                            "error_type": "invalid_table_name",
                            "message": "Table name contains invalid characters.",
                            "hint": "Use only letters, numbers, and underscores.",
                        }

                    exists = cursor.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (table_name,),
                    ).fetchone()
                    if not exists:
                        return {
                            "ok": False,
                            "error_type": "missing_table",
                            "message": f"Table '{table_name}' does not exist.",
                            "hint": "Call discover_schema() without arguments to list tables.",
                        }

                    cols = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
                    return {
                        "ok": True,
                        "table_name": table_name,
                        "columns": [
                            {
                                "name": c["name"],
                                "type": c["type"],
                                "notnull": bool(c["notnull"]),
                                "pk": bool(c["pk"]),
                            }
                            for c in cols
                        ],
                    }

                tables = cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
                output: dict[str, Any] = {"ok": True, "tables": []}
                for row in tables:
                    name = row["name"]
                    cols = cursor.execute(f"PRAGMA table_info({name})").fetchall()
                    output["tables"].append(
                        {
                            "table_name": name,
                            "columns": [c["name"] for c in cols],
                        }
                    )
                return output
        except Exception as exc:  # noqa: BLE001
            error_type, hint = _classify_error(exc)
            return {
                "ok": False,
                "error_type": error_type,
                "message": str(exc),
                "hint": hint,
            }

    @tool
    def sample_table(table_name: str, limit: int = 5) -> dict[str, Any]:
        """Sample rows from a table.

        Args:
            table_name: Target table.
            limit: Number of rows (1-50).
        """
        try:
            if not VALID_IDENTIFIER.match(table_name):
                return {
                    "ok": False,
                    "error_type": "invalid_table_name",
                    "message": "Table name contains invalid characters.",
                    "hint": "Use only letters, numbers, and underscores.",
                }
            limit = max(1, min(limit, 50))
            with _connect() as conn:
                cursor = conn.cursor()
                query = f"SELECT * FROM {table_name} LIMIT ?"
                rows = cursor.execute(query, (limit,)).fetchall()
                return {
                    "ok": True,
                    "table_name": table_name,
                    "row_count": len(rows),
                    "rows": [_to_python_row(r) for r in rows],
                }
        except Exception as exc:  # noqa: BLE001
            error_type, hint = _classify_error(exc)
            return {
                "ok": False,
                "error_type": error_type,
                "message": str(exc),
                "hint": hint,
            }

    @tool
    def run_sql(query: str, max_rows: int = 250, timeout_seconds: float = 5.0) -> dict[str, Any]:
        """Execute a read-only SQL query against SQLite.

        Args:
            query: SQL query text.
            max_rows: Maximum number of returned rows (1-1000).
            timeout_seconds: Query timeout in seconds (0.5-20).
        """
        cleaned = query.strip()
        validation_error = _validate_read_only_query(cleaned)
        if validation_error:
            return validation_error

        max_rows = max(1, min(max_rows, 1000))
        timeout_seconds = max(0.5, min(timeout_seconds, 20.0))

        start = time.monotonic()
        try:
            with _connect() as conn:
                # Progress handler aborts long-running queries.
                def _progress_handler() -> int:
                    if (time.monotonic() - start) > timeout_seconds:
                        return 1
                    return 0

                conn.set_progress_handler(_progress_handler, 10_000)
                cursor = conn.cursor()
                cursor.execute(cleaned)

                if cursor.description:
                    rows = cursor.fetchmany(max_rows + 1)
                    truncated = len(rows) > max_rows
                    if truncated:
                        rows = rows[:max_rows]
                    return {
                        "ok": True,
                        "columns": [d[0] for d in cursor.description],
                        "row_count": len(rows),
                        "truncated": truncated,
                        "rows": [_to_python_row(r) for r in rows],
                        "elapsed_seconds": round(time.monotonic() - start, 4),
                    }

                return {
                    "ok": True,
                    "columns": [],
                    "row_count": 0,
                    "truncated": False,
                    "rows": [],
                    "elapsed_seconds": round(time.monotonic() - start, 4),
                }
        except Exception as exc:  # noqa: BLE001
            error_type, hint = _classify_error(exc)
            return {
                "ok": False,
                "error_type": error_type,
                "message": str(exc),
                "hint": hint,
                "elapsed_seconds": round(time.monotonic() - start, 4),
            }

    @tool
    def export_sql(
        query: str,
        output_path: str | None = None,
        allow_truncate: bool = False,
        max_rows: int = MAX_EXPORT_ROWS,
        timeout_seconds: float = 20.0,
    ) -> dict[str, Any]:
        """Export a read-only SQL query to CSV with row-count guardrails.

        Args:
            query: SQL query text. Must be SELECT or WITH (single statement).
            output_path: Optional output path. Relative paths are placed under data/exports.
            allow_truncate: If True, exports up to max_rows when the row count exceeds max_rows.
            max_rows: Maximum rows to export (hard-capped to 100k).
            timeout_seconds: Query timeout in seconds (0.5-60).
        """
        cleaned = query.strip()
        validation_error = _validate_read_only_query(cleaned)
        if validation_error:
            return validation_error

        if not EXPORT_READ_ONLY_PATTERN.match(cleaned):
            return {
                "ok": False,
                "error_type": "export_query_not_supported",
                "message": "Only SELECT or WITH queries can be exported.",
                "hint": "Rewrite as a SELECT/WITH statement and retry.",
            }

        max_rows = max(1, min(int(max_rows), MAX_EXPORT_ROWS))
        timeout_seconds = max(0.5, min(float(timeout_seconds), 60.0))

        export_dir = db_path.parent / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)

        if output_path:
            target = Path(output_path)
            if not target.is_absolute():
                target = export_dir / target
        else:
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            target = export_dir / f"export_{timestamp}.csv"

        resolved_target = target.resolve()
        if export_dir.resolve() not in resolved_target.parents:
            return {
                "ok": False,
                "error_type": "invalid_output_path",
                "message": "Output path must be within the exports directory.",
                "hint": f"Use a relative filename or a path under {export_dir}.",
            }

        count_sql = f"SELECT COUNT(*) AS row_count FROM ({_strip_trailing_semicolon(cleaned)}) AS export_subquery"

        start = time.monotonic()
        try:
            with _connect() as conn:
                def _progress_handler() -> int:
                    if (time.monotonic() - start) > timeout_seconds:
                        return 1
                    return 0

                conn.set_progress_handler(_progress_handler, 10_000)
                cursor = conn.cursor()
                row_count = cursor.execute(count_sql).fetchone()[0]

                if row_count > max_rows and not allow_truncate:
                    return {
                        "ok": False,
                        "error_type": "export_row_limit",
                        "message": f"Query returns {row_count} rows, which exceeds the {max_rows} row export limit.",
                        "hint": "Apply additional filters or rerun with allow_truncate=true to export the first 100k rows.",
                        "row_count": int(row_count),
                        "max_rows": max_rows,
                    }

                cursor.execute(cleaned)
                if not cursor.description:
                    return {
                        "ok": True,
                        "row_count": int(row_count),
                        "exported_rows": 0,
                        "truncated": False,
                        "columns": [],
                        "output_path": str(resolved_target),
                        "elapsed_seconds": round(time.monotonic() - start, 4),
                    }

                columns = [d[0] for d in cursor.description]
                exported_rows = 0
                truncated = False

                with resolved_target.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(columns)

                    while True:
                        remaining = max_rows - exported_rows
                        if remaining <= 0:
                            truncated = True
                            break
                        batch = cursor.fetchmany(min(1000, remaining))
                        if not batch:
                            break
                        writer.writerows(batch)
                        exported_rows += len(batch)

                if row_count > max_rows:
                    truncated = True

                return {
                    "ok": True,
                    "row_count": int(row_count),
                    "exported_rows": exported_rows,
                    "truncated": truncated,
                    "columns": columns,
                    "output_path": str(resolved_target),
                    "elapsed_seconds": round(time.monotonic() - start, 4),
                }
        except Exception as exc:  # noqa: BLE001
            error_type, hint = _classify_error(exc)
            return {
                "ok": False,
                "error_type": error_type,
                "message": str(exc),
                "hint": hint,
                "elapsed_seconds": round(time.monotonic() - start, 4),
            }

    return [discover_schema, sample_table, run_sql, export_sql]
