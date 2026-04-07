"""Build SQLite database from generated pharma MVP CSV files."""

from __future__ import annotations

import argparse
import csv
import sqlite3
from pathlib import Path

TABLE_SCHEMAS: dict[str, list[tuple[str, str]]] = {
    "brand_dim": [
        ("brand_id", "TEXT"),
        ("brand_name", "TEXT"),
        ("therapeutic_area", "TEXT"),
        ("competitors", "TEXT"),
        ("launch_year", "INTEGER"),
    ],
    "territory_dim": [
        ("territory_id", "TEXT"),
        ("territory_name", "TEXT"),
        ("region", "TEXT"),
    ],
    "rep_dim": [
        ("rep_id", "TEXT"),
        ("rep_name", "TEXT"),
        ("territory_id", "TEXT"),
        ("region", "TEXT"),
        ("hire_date", "TEXT"),
    ],
    "brand_rep_assignment": [
        ("brand_id", "TEXT"),
        ("rep_id", "TEXT"),
        ("assignment_start", "TEXT"),
        ("assignment_end", "TEXT"),
    ],
    "hcp_dim": [
        ("hcp_id", "TEXT"),
        ("hcp_name", "TEXT"),
        ("tier", "TEXT"),
        ("specialty", "TEXT"),
        ("territory_id", "TEXT"),
    ],
    "calendar_dim": [
        ("month_start", "TEXT"),
        ("year", "INTEGER"),
        ("quarter", "TEXT"),
        ("half", "TEXT"),
        ("month_num", "INTEGER"),
        ("month_name", "TEXT"),
    ],
    "rx_fact": [
        ("month_start", "TEXT"),
        ("brand_id", "TEXT"),
        ("hcp_id", "TEXT"),
        ("trx", "INTEGER"),
        ("nbrx", "INTEGER"),
    ],
    "veeva_call_fact": [
        ("month_start", "TEXT"),
        ("brand_id", "TEXT"),
        ("rep_id", "TEXT"),
        ("hcp_id", "TEXT"),
        ("calls", "INTEGER"),
        ("channel", "TEXT"),
    ],
    "digital_engagement_fact": [
        ("month_start", "TEXT"),
        ("brand_id", "TEXT"),
        ("hcp_id", "TEXT"),
        ("channel", "TEXT"),
        ("impressions", "INTEGER"),
        ("engagement_clicks", "INTEGER"),
    ],
    "finance_fact": [
        ("month_start", "TEXT"),
        ("brand_id", "TEXT"),
        ("gross_sales_usd", "REAL"),
        ("net_sales_usd", "REAL"),
        ("promo_spend_usd", "REAL"),
    ],
    "inventory_fact": [
        ("month_start", "TEXT"),
        ("brand_id", "TEXT"),
        ("territory_id", "TEXT"),
        ("units_on_hand", "INTEGER"),
        ("units_shipped", "INTEGER"),
        ("stockout_days", "INTEGER"),
    ],
    "call_plan_fact": [
        ("cycle_id", "TEXT"),
        ("cycle_name", "TEXT"),
        ("cycle_start", "TEXT"),
        ("cycle_end", "TEXT"),
        ("brand_id", "TEXT"),
        ("hcp_id", "TEXT"),
        ("rep_id", "TEXT"),
        ("target_calls", "INTEGER"),
        ("priority_tier", "TEXT"),
        ("updated_at", "TEXT"),
    ],
}

INDEXES = [
    ("idx_rx_brand_month", "rx_fact", "brand_id, month_start"),
    ("idx_rx_hcp", "rx_fact", "hcp_id"),
    ("idx_call_brand_month", "veeva_call_fact", "brand_id, month_start"),
    ("idx_call_hcp", "veeva_call_fact", "hcp_id"),
    ("idx_digital_brand_month", "digital_engagement_fact", "brand_id, month_start"),
    ("idx_digital_hcp", "digital_engagement_fact", "hcp_id"),
    ("idx_call_plan_brand_cycle", "call_plan_fact", "brand_id, cycle_start"),
    ("idx_call_plan_hcp", "call_plan_fact", "hcp_id"),
]


def cast_value(value: str, sql_type: str):
    if value == "":
        return None
    if sql_type == "INTEGER":
        return int(value)
    if sql_type == "REAL":
        return float(value)
    return value


def load_table(conn: sqlite3.Connection, csv_path: Path, table_name: str) -> int:
    schema = TABLE_SCHEMAS[table_name]
    columns = [col for col, _ in schema]
    placeholders = ", ".join("?" for _ in columns)
    insert_sql = f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES ({placeholders})"

    rows = []
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            typed_row = tuple(cast_value(row[col], sql_type) for col, sql_type in schema)
            rows.append(typed_row)

    conn.executemany(insert_sql, rows)
    return len(rows)


def create_tables(conn: sqlite3.Connection) -> None:
    for table_name, schema in TABLE_SCHEMAS.items():
        columns_sql = ", ".join(f"{col} {sql_type}" for col, sql_type in schema)
        conn.execute(f"CREATE TABLE {table_name} ({columns_sql})")


def create_indexes(conn: sqlite3.Connection) -> None:
    for index_name, table_name, columns in INDEXES:
        conn.execute(f"CREATE INDEX {index_name} ON {table_name} ({columns})")


def build_sqlite(raw_dir: Path, db_path: Path) -> dict[str, int]:
    if not raw_dir.exists():
        raise FileNotFoundError(f"Raw data directory not found: {raw_dir}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    counts: dict[str, int] = {}
    with sqlite3.connect(str(db_path)) as conn:
        create_tables(conn)
        for table_name in TABLE_SCHEMAS:
            csv_path = raw_dir / f"{table_name}.csv"
            if not csv_path.exists():
                raise FileNotFoundError(f"Missing CSV for table {table_name}: {csv_path}")
            count = load_table(conn, csv_path, table_name)
            counts[table_name] = count
        create_indexes(conn)
        conn.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Build pharma_mvp.db from CSV files.")
    parser.add_argument(
        "--raw-dir",
        default=str(Path(__file__).resolve().parents[1] / "data" / "raw"),
        help="Directory containing raw CSV files.",
    )
    parser.add_argument(
        "--db-path",
        default=str(Path(__file__).resolve().parents[1] / "data" / "pharma_mvp.db"),
        help="Output SQLite database path.",
    )
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir).resolve()
    db_path = Path(args.db_path).resolve()

    counts = build_sqlite(raw_dir=raw_dir, db_path=db_path)
    print(f"Built SQLite DB at: {db_path}")
    for table_name in sorted(counts):
        print(f"- {table_name}: {counts[table_name]} rows")


if __name__ == "__main__":
    main()
