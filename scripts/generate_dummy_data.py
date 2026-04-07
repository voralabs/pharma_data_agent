"""Generate deterministic dummy CSV datasets for the pharma MVP."""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SEED = 20260222


def month_starts(start_year: int, start_month: int, end_year: int, end_month: int) -> list[date]:
    months: list[date] = []
    y = start_year
    m = start_month
    while (y < end_year) or (y == end_year and m <= end_month):
        months.append(date(y, m, 1))
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1
    return months


def quarter_of_month(month: int) -> int:
    return ((month - 1) // 3) + 1


def half_of_month(month: int) -> str:
    return "H1" if month <= 6 else "H2"


def month_name(month: int) -> str:
    names = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    return names[month - 1]


def quarter_start_end(year: int, quarter: int) -> tuple[date, date]:
    start_month = (quarter - 1) * 3 + 1
    start = date(year, start_month, 1)
    if quarter == 4:
        end = date(year, 12, 31)
    else:
        next_start = date(year, start_month + 3, 1)
        end = next_start - timedelta(days=1)
    return start, end


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"No rows provided for {path}")
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def generate_data(output_dir: Path, seed: int = SEED) -> dict[str, int]:
    rng = random.Random(seed)

    brands = [
        {
            "brand_id": "BR001",
            "brand_name": "Dexavir",
            "therapeutic_area": "HR+/HER2- advanced or metastatic breast cancer",
            "competitors": "Ibrance|Verzenio",
            "launch_year": 2017,
            "trx_price_usd": 14200,
        },
        {
            "brand_id": "BR002",
            "brand_name": "Nabinix",
            "therapeutic_area": "Metastatic castration-resistant prostate cancer",
            "competitors": "Xtandi|Jevtana",
            "launch_year": 2022,
            "trx_price_usd": 18500,
        },
    ]
    brand_by_id = {b["brand_id"]: b for b in brands}

    territories: list[dict[str, str]] = []
    for i in range(1, 25):
        if i <= 6:
            region = "Northeast"
        elif i <= 12:
            region = "South"
        elif i <= 18:
            region = "Midwest"
        else:
            region = "West"
        territories.append(
            {
                "territory_id": f"T{i:02d}",
                "territory_name": f"Territory-{i:02d}",
                "region": region,
            }
        )
    territory_factor = {
        t["territory_id"]: round(rng.uniform(0.9, 1.12), 4) for t in territories
    }

    reps: list[dict[str, str]] = []
    for i in range(1, 27):
        territory = territories[(i - 1) % len(territories)]
        reps.append(
            {
                "rep_id": f"R{i:03d}",
                "rep_name": f"Rep_{i:03d}",
                "territory_id": territory["territory_id"],
                "region": territory["region"],
                "hire_date": date(2021 + ((i + 1) % 4), ((i * 3) % 12) + 1, 1).isoformat(),
            }
        )
    rep_by_id = {r["rep_id"]: r for r in reps}

    dexavir_rep_ids = [r["rep_id"] for r in reps[:16]]
    nabinix_rep_ids = [r["rep_id"] for r in reps[12:24]]
    brand_assignments = {
        "BR001": dexavir_rep_ids,
        "BR002": nabinix_rep_ids,
    }

    brand_rep_assignment_rows: list[dict[str, str]] = []
    for brand in brands:
        for rep_id in brand_assignments[brand["brand_id"]]:
            brand_rep_assignment_rows.append(
                {
                    "brand_id": brand["brand_id"],
                    "rep_id": rep_id,
                    "assignment_start": "2024-01-01",
                    "assignment_end": "",
                }
            )

    reps_by_brand_territory: dict[tuple[str, str], list[str]] = defaultdict(list)
    for brand_id, rep_ids in brand_assignments.items():
        for rep_id in rep_ids:
            territory_id = rep_by_id[rep_id]["territory_id"]
            reps_by_brand_territory[(brand_id, territory_id)].append(rep_id)

    hcp_rows: list[dict[str, str]] = []
    hcp_tiers: list[str] = []
    tier_targets = [("T1", 80), ("T2", 120), ("T3", 160)]
    hcp_id_num = 1
    for tier, count in tier_targets:
        for _ in range(count):
            territory = territories[rng.randrange(len(territories))]
            specialty = rng.choices(
                ["Oncology", "Hematology-Oncology", "Urology", "Internal Medicine"],
                weights=[0.48, 0.3, 0.17, 0.05],
                k=1,
            )[0]
            hcp_id = f"H{hcp_id_num:04d}"
            hcp_rows.append(
                {
                    "hcp_id": hcp_id,
                    "hcp_name": f"HCP_{hcp_id_num:04d}",
                    "tier": tier,
                    "specialty": specialty,
                    "territory_id": territory["territory_id"],
                }
            )
            hcp_tiers.append(tier)
            hcp_id_num += 1

    t2_hcps = [h["hcp_id"] for h in hcp_rows if h["tier"] == "T2"]
    rng.shuffle(t2_hcps)
    high_nbrx_t2 = set(t2_hcps[: int(len(t2_hcps) * 0.32)])

    months = month_starts(2024, 1, 2025, 12)
    calendar_rows = [
        {
            "month_start": d.isoformat(),
            "year": d.year,
            "quarter": f"Q{quarter_of_month(d.month)}",
            "half": half_of_month(d.month),
            "month_num": d.month,
            "month_name": month_name(d.month),
        }
        for d in months
    ]

    calls_quarter_mult = {
        "Dexavir": {
            (2024, 1): 0.95,
            (2024, 2): 1.00,
            (2024, 3): 1.03,
            (2024, 4): 1.06,
            (2025, 1): 1.08,
            (2025, 2): 1.12,
            (2025, 3): 0.93,
            (2025, 4): 0.86,
        },
        "Nabinix": {
            (2024, 1): 0.88,
            (2024, 2): 0.92,
            (2024, 3): 0.97,
            (2024, 4): 1.01,
            (2025, 1): 1.05,
            (2025, 2): 1.10,
            (2025, 3): 1.16,
            (2025, 4): 1.27,
        },
    }
    digital_quarter_mult = {
        "Dexavir": {
            (2024, 1): 0.96,
            (2024, 2): 1.00,
            (2024, 3): 1.04,
            (2024, 4): 1.07,
            (2025, 1): 1.09,
            (2025, 2): 1.13,
            (2025, 3): 0.95,
            (2025, 4): 0.89,
        },
        "Nabinix": {
            (2024, 1): 0.91,
            (2024, 2): 0.95,
            (2024, 3): 1.00,
            (2024, 4): 1.04,
            (2025, 1): 1.08,
            (2025, 2): 1.13,
            (2025, 3): 1.18,
            (2025, 4): 1.30,
        },
    }
    trx_quarter_mult = {
        "Dexavir": {
            (2024, 1): 0.96,
            (2024, 2): 1.00,
            (2024, 3): 1.04,
            (2024, 4): 1.08,
            (2025, 1): 1.14,
            (2025, 2): 1.19,
            (2025, 3): 1.06,
            (2025, 4): 0.95,
        },
        "Nabinix": {
            (2024, 1): 0.86,
            (2024, 2): 0.90,
            (2024, 3): 0.95,
            (2024, 4): 1.00,
            (2025, 1): 1.05,
            (2025, 2): 1.11,
            (2025, 3): 1.18,
            (2025, 4): 1.34,
        },
    }

    calls_base = {
        "Dexavir": {"T1": 2.4, "T2": 1.6, "T3": 0.9},
        "Nabinix": {"T1": 1.9, "T2": 1.2, "T3": 0.75},
    }
    trx_base = {
        "Dexavir": {"T1": 24.0, "T2": 11.5, "T3": 4.8},
        "Nabinix": {"T1": 18.5, "T2": 8.7, "T3": 3.9},
    }
    digital_base = {"T1": 520.0, "T2": 340.0, "T3": 200.0}
    nbrx_ratio = {"T1": 0.20, "T2": 0.34, "T3": 0.24}

    veeva_call_rows: list[dict[str, Any]] = []
    digital_rows: list[dict[str, Any]] = []
    rx_rows: list[dict[str, Any]] = []

    month_brand_agg: dict[tuple[str, str], dict[str, float]] = defaultdict(
        lambda: {"trx": 0.0, "calls": 0.0, "impressions": 0.0}
    )
    month_brand_territory_trx: dict[tuple[str, str, str], float] = defaultdict(float)

    for dt in months:
        yq = (dt.year, quarter_of_month(dt.month))
        month_key = dt.isoformat()
        for brand in brands:
            brand_id = brand["brand_id"]
            brand_name = brand["brand_name"]
            for hcp in hcp_rows:
                hcp_id = hcp["hcp_id"]
                tier = hcp["tier"]
                territory_id = hcp["territory_id"]
                territory_mult = territory_factor[territory_id]

                # Rep selection from same territory when possible.
                rep_pool = reps_by_brand_territory.get((brand_id, territory_id), [])
                if not rep_pool:
                    rep_pool = brand_assignments[brand_id]
                rep_id = rep_pool[rng.randrange(len(rep_pool))]

                calls_mult = calls_quarter_mult[brand_name][yq]
                if brand_name == "Dexavir" and dt.year == 2025 and yq[1] in (3, 4) and tier == "T1":
                    calls_mult *= 0.88
                if brand_name == "Nabinix" and dt.year == 2025 and yq[1] == 4 and tier == "T1":
                    calls_mult *= 1.10

                expected_calls = calls_base[brand_name][tier] * calls_mult * territory_mult
                calls = int(max(0, round(rng.gauss(expected_calls, max(0.2, expected_calls * 0.28)))))
                call_channel = rng.choice(["in_person", "virtual", "phone"])
                veeva_call_rows.append(
                    {
                        "month_start": month_key,
                        "brand_id": brand_id,
                        "rep_id": rep_id,
                        "hcp_id": hcp_id,
                        "calls": calls,
                        "channel": call_channel,
                    }
                )

                digital_mult = digital_quarter_mult[brand_name][yq]
                if brand_name == "Dexavir" and dt.year == 2025 and yq[1] in (3, 4) and tier == "T1":
                    digital_mult *= 0.9
                if brand_name == "Nabinix" and dt.year == 2025 and yq[1] == 4 and tier == "T1":
                    digital_mult *= 1.12

                channels = ["email_newsletter", "banner_ad"]
                if rng.random() < 0.22:
                    channels.append("webinar_promo")

                total_clicks = 0
                total_impressions = 0
                for channel in channels:
                    channel_mult = {
                        "email_newsletter": 1.0,
                        "banner_ad": 1.18,
                        "webinar_promo": 0.65,
                    }[channel]
                    ctr = {
                        "email_newsletter": 0.040,
                        "banner_ad": 0.024,
                        "webinar_promo": 0.055,
                    }[channel]
                    expected_impressions = digital_base[tier] * channel_mult * digital_mult * territory_mult
                    impressions = int(
                        max(
                            25,
                            round(rng.gauss(expected_impressions, max(12.0, expected_impressions * 0.22))),
                        )
                    )
                    engagement = int(max(0, round(impressions * ctr * rng.uniform(0.82, 1.18))))
                    digital_rows.append(
                        {
                            "month_start": month_key,
                            "brand_id": brand_id,
                            "hcp_id": hcp_id,
                            "channel": channel,
                            "impressions": impressions,
                            "engagement_clicks": engagement,
                        }
                    )
                    total_clicks += engagement
                    total_impressions += impressions

                rx_mult = trx_quarter_mult[brand_name][yq]
                if brand_name == "Nabinix" and dt.year == 2025 and yq[1] == 4 and tier == "T1":
                    rx_mult *= 1.11

                expected_trx = (
                    trx_base[brand_name][tier]
                    * rx_mult
                    * territory_mult
                    * (1.0 + (0.05 * calls))
                    * (1.0 + (0.00085 * total_clicks))
                    * (1.0 + (0.00006 * total_impressions))
                )
                trx = int(max(0, round(rng.gauss(expected_trx, max(0.6, expected_trx * 0.15)))))

                nbrx_mult = rng.uniform(0.85, 1.18)
                if brand_name == "Dexavir" and dt.year == 2025 and hcp_id in high_nbrx_t2:
                    nbrx_mult *= 2.10
                if brand_name == "Nabinix" and dt.year == 2025 and yq[1] == 4 and tier == "T1":
                    nbrx_mult *= 1.12
                nbrx = int(max(0, round(trx * nbrx_ratio[tier] * nbrx_mult)))
                nbrx = min(nbrx, trx)

                rx_rows.append(
                    {
                        "month_start": month_key,
                        "brand_id": brand_id,
                        "hcp_id": hcp_id,
                        "trx": trx,
                        "nbrx": nbrx,
                    }
                )

                month_brand_agg[(month_key, brand_id)]["trx"] += trx
                month_brand_agg[(month_key, brand_id)]["calls"] += calls
                month_brand_agg[(month_key, brand_id)]["impressions"] += total_impressions
                month_brand_territory_trx[(month_key, brand_id, territory_id)] += trx

    finance_rows: list[dict[str, Any]] = []
    for dt in months:
        month_key = dt.isoformat()
        for brand in brands:
            brand_id = brand["brand_id"]
            agg = month_brand_agg[(month_key, brand_id)]
            gross = agg["trx"] * brand["trx_price_usd"] * rng.uniform(1.01, 1.05)
            net = gross * rng.uniform(0.72, 0.79)
            promo_spend = (
                agg["calls"] * rng.uniform(165, 215)
                + agg["impressions"] * rng.uniform(0.06, 0.095)
                + rng.uniform(15000, 38000)
            )
            finance_rows.append(
                {
                    "month_start": month_key,
                    "brand_id": brand_id,
                    "gross_sales_usd": round(gross, 2),
                    "net_sales_usd": round(net, 2),
                    "promo_spend_usd": round(promo_spend, 2),
                }
            )

    inventory_rows: list[dict[str, Any]] = []
    on_hand: dict[tuple[str, str], int] = {}
    for brand in brands:
        for t in territories:
            on_hand[(brand["brand_id"], t["territory_id"])] = rng.randint(1400, 2400)

    for dt in months:
        month_key = dt.isoformat()
        for brand in brands:
            brand_id = brand["brand_id"]
            for t in territories:
                territory_id = t["territory_id"]
                key = (month_key, brand_id, territory_id)
                demand_units = int(month_brand_territory_trx[key] * 28 + rng.randint(80, 260))
                units_shipped = int(demand_units * rng.uniform(1.02, 1.18))
                prev = on_hand[(brand_id, territory_id)]
                current = max(60, prev + units_shipped - demand_units + rng.randint(-120, 120))
                stockout_days = 0 if current > 500 else rng.randint(1, 6)
                inventory_rows.append(
                    {
                        "month_start": month_key,
                        "brand_id": brand_id,
                        "territory_id": territory_id,
                        "units_on_hand": current,
                        "units_shipped": units_shipped,
                        "stockout_days": stockout_days,
                    }
                )
                on_hand[(brand_id, territory_id)] = current

    call_plan_rows: list[dict[str, Any]] = []
    cycle_defs: list[tuple[int, int]] = [
        (2025, 1),
        (2025, 2),
        (2025, 3),
        (2025, 4),
        (2026, 1),
        (2026, 2),
    ]
    for brand in brands:
        brand_id = brand["brand_id"]
        brand_code = brand["brand_name"].upper()[:4]
        for year, quarter in cycle_defs:
            start, end = quarter_start_end(year, quarter)
            cycle_name = f"{year}-Q{quarter}"
            cycle_id = f"{brand_code}-{year}Q{quarter}"
            for hcp in hcp_rows:
                tier = hcp["tier"]
                include = False
                if tier == "T1":
                    include = True
                elif tier == "T2":
                    include = rng.random() < 0.62
                elif tier == "T3":
                    include = rng.random() < 0.14
                if not include:
                    continue

                territory_id = hcp["territory_id"]
                rep_pool = reps_by_brand_territory.get((brand_id, territory_id), [])
                if not rep_pool:
                    rep_pool = brand_assignments[brand_id]
                rep_id = rep_pool[rng.randrange(len(rep_pool))]
                target_calls = {
                    "T1": rng.randint(7, 11),
                    "T2": rng.randint(4, 8),
                    "T3": rng.randint(1, 4),
                }[tier]
                updated_at = (start + timedelta(days=rng.randint(5, 40))).isoformat()
                call_plan_rows.append(
                    {
                        "cycle_id": cycle_id,
                        "cycle_name": cycle_name,
                        "cycle_start": start.isoformat(),
                        "cycle_end": end.isoformat(),
                        "brand_id": brand_id,
                        "hcp_id": hcp["hcp_id"],
                        "rep_id": rep_id,
                        "target_calls": target_calls,
                        "priority_tier": tier,
                        "updated_at": updated_at,
                    }
                )

    brand_rows = [
        {
            "brand_id": b["brand_id"],
            "brand_name": b["brand_name"],
            "therapeutic_area": b["therapeutic_area"],
            "competitors": b["competitors"],
            "launch_year": b["launch_year"],
        }
        for b in brands
    ]

    territory_rows = territories
    rep_rows = reps

    outputs = {
        "brand_dim.csv": brand_rows,
        "territory_dim.csv": territory_rows,
        "rep_dim.csv": rep_rows,
        "brand_rep_assignment.csv": brand_rep_assignment_rows,
        "hcp_dim.csv": hcp_rows,
        "calendar_dim.csv": calendar_rows,
        "rx_fact.csv": rx_rows,
        "veeva_call_fact.csv": veeva_call_rows,
        "digital_engagement_fact.csv": digital_rows,
        "finance_fact.csv": finance_rows,
        "inventory_fact.csv": inventory_rows,
        "call_plan_fact.csv": call_plan_rows,
    }

    counts: dict[str, int] = {}
    for filename, rows in outputs.items():
        write_csv(output_dir / filename, rows)
        counts[filename] = len(rows)

    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic pharma MVP dummy CSV datasets.")
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[1] / "data" / "raw"),
        help="Directory where CSV files will be written.",
    )
    parser.add_argument("--seed", type=int, default=SEED, help="Random seed.")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    counts = generate_data(output_dir=output_dir, seed=args.seed)

    print(f"Generated CSV files in: {output_dir}")
    for name in sorted(counts):
        print(f"- {name}: {counts[name]} rows")


if __name__ == "__main__":
    main()
