"""
03_load_to_bigquery.py
----------------------
Production-ready, explicit-schema BigQuery loader for `driiiportfolio.payment_risk_dw`.

Design highlights:
- Uses strictly typed pandas DataFrames uploaded via `client.load_table_from_dataframe(...)`
  (explicit `date` for DATE columns, UTC `datetime64` for `transaction_ts`, `bool`, `int64`, `float64`).
- Defaults to unpartitioned clustered tables (`partition_field = None`) so historical
  dataset dates (2025-10-01 to 2026-03-31) are NOT silently purged by BigQuery Sandbox's
  60-day DAY-partition expiration policy. Pass `--enable-partitioning` on billed GCP projects
  without forced Sandbox expiration.
- Drops & recreates target tables via `client.delete_table(..., not_found_ok=True)` before
  loading so schema/clustering changes apply cleanly.
- Hard-stop post-load guard (`verify_loaded_table`) raises `RuntimeError` if `job.errors`
  is non-empty, `job.output_rows != len(df)`, or `table.num_rows != len(df)`.

Usage (local CLI or Google Colab):
    python3 python/03_load_to_bigquery.py --project driiiportfolio --dataset payment_risk_dw
    python3 python/03_load_to_bigquery.py --project driiiportfolio --dataset payment_risk_dw --enable-partitioning
    python3 python/03_load_to_bigquery.py --dry-run
"""

from __future__ import annotations

import argparse
from pathlib import Path
import pandas as pd

TABLE_SPECS: dict[str, dict] = {
    "dim_customers": {
        "dates": ["signup_date"],
        "timestamps": [],
        "bools": ["is_prime_member"],
        "ints": ["tenure_days"],
        "floats": ["historical_ltv_usd"],
        "strings": ["customer_id", "region", "account_tier"],
        "partition_field": None,
        "optional_partition_field": None,
        "clustering_fields": ["account_tier", "is_prime_member"],
    },
    "fact_transactions": {
        "dates": ["transaction_date"],
        "timestamps": ["transaction_ts"],
        "bools": ["is_velocity_burst", "is_fraud_label"],
        "ints": [],
        "floats": ["amount_usd", "ml_risk_score"],
        "strings": [
            "transaction_id",
            "customer_id",
            "product_category",
            "payment_method",
            "device_type",
            "burst_id",
            "baseline_action",
        ],
        # Sandbox-safe default: None (keeps clustering intact, prevents 60-day purge)
        "partition_field": None,
        "optional_partition_field": "transaction_date",
        "clustering_fields": ["product_category", "payment_method"],
    },
    "fact_chargebacks": {
        "dates": ["chargeback_date"],
        "timestamps": [],
        "bools": ["is_horizon_clamped"],
        "ints": [],
        "floats": [
            "disputed_amount_usd",
            "recovered_amount_usd",
            "chargeback_fee_usd",
            "net_loss_usd",
        ],
        "strings": [
            "chargeback_id",
            "transaction_id",
            "customer_id",
            "reason_code",
            "recovery_status",
        ],
        # Sandbox-safe default: None (keeps clustering intact, prevents 60-day purge)
        "partition_field": None,
        "optional_partition_field": "chargeback_date",
        "clustering_fields": ["reason_code", "recovery_status"],
    },
    "threshold_simulation": {
        "dates": [],
        "timestamps": [],
        "bools": ["prime_sev1_breach"],
        "ints": ["true_positives", "false_positives", "false_negatives", "true_negatives"],
        "floats": [
            "threshold",
            "block_rate_pct",
            "precision_pct",
            "recall_pct",
            "f1_score",
            "fp_rate_overall_pct",
            "fp_rate_prime_pct",
            "fp_rate_non_prime_pct",
            "fraud_saved_usd",
            "fraud_loss_missed_usd",
            "legit_gmv_blocked_usd",
            "margin_lost_usd",
            "net_profit_impact_usd",
            "prime_ltv_at_risk_usd",
            "non_prime_ltv_at_risk_usd",
            "baseline_fraud_loss_usd",
        ],
        "strings": [],
        "partition_field": None,
        "optional_partition_field": None,
        "clustering_fields": None,
    },
}


def get_schemas() -> dict:
    from google.cloud import bigquery

    return {
        "dim_customers": [
            bigquery.SchemaField("customer_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("signup_date", "DATE", mode="REQUIRED"),
            bigquery.SchemaField("tenure_days", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("is_prime_member", "BOOL", mode="REQUIRED"),
            bigquery.SchemaField("historical_ltv_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("region", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("account_tier", "STRING", mode="REQUIRED"),
        ],
        "fact_transactions": [
            bigquery.SchemaField("transaction_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("customer_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("transaction_ts", "TIMESTAMP", mode="REQUIRED"),
            bigquery.SchemaField("transaction_date", "DATE", mode="REQUIRED"),
            bigquery.SchemaField("amount_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("product_category", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("payment_method", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("device_type", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("is_velocity_burst", "BOOL", mode="REQUIRED"),
            bigquery.SchemaField("burst_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("ml_risk_score", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("is_fraud_label", "BOOL", mode="REQUIRED"),
            bigquery.SchemaField("baseline_action", "STRING", mode="REQUIRED"),
        ],
        "fact_chargebacks": [
            bigquery.SchemaField("chargeback_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("transaction_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("customer_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("chargeback_date", "DATE", mode="REQUIRED"),
            bigquery.SchemaField("reason_code", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("recovery_status", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("disputed_amount_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("recovered_amount_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("chargeback_fee_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("net_loss_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("is_horizon_clamped", "BOOL", mode="REQUIRED"),
        ],
        "threshold_simulation": [
            bigquery.SchemaField("threshold", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("true_positives", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("false_positives", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("false_negatives", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("true_negatives", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("block_rate_pct", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("precision_pct", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("recall_pct", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("f1_score", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("fp_rate_overall_pct", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("fp_rate_prime_pct", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("fp_rate_non_prime_pct", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("prime_sev1_breach", "BOOL", mode="REQUIRED"),
            bigquery.SchemaField("fraud_saved_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("fraud_loss_missed_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("legit_gmv_blocked_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("margin_lost_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("net_profit_impact_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("prime_ltv_at_risk_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("non_prime_ltv_at_risk_usd", "FLOAT64", mode="REQUIRED"),
            bigquery.SchemaField("baseline_fraud_loss_usd", "FLOAT64", mode="REQUIRED"),
        ],
    }


def read_and_type_csv(csv_path: Path, table_name: str) -> pd.DataFrame:
    """Read CSV and coerce every column to its strict BigQuery-compatible dtype."""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Missing {csv_path}. Run python/01_generate_payment_data.py & 02_risk_model_evaluation.py first."
        )
    spec = TABLE_SPECS[table_name]
    df = pd.read_csv(csv_path)
    if len(df) == 0:
        raise RuntimeError(f"HARD STOP: {csv_path} contains 0 rows!")

    for col in spec["dates"]:
        df[col] = pd.to_datetime(df[col]).dt.date
    for col in spec["timestamps"]:
        df[col] = pd.to_datetime(df[col], utc=True)
    for col in spec["bools"]:
        df[col] = df[col].astype(bool)
    for col in spec["ints"]:
        df[col] = df[col].astype("int64")
    for col in spec["floats"]:
        df[col] = df[col].astype("float64")
    for col in spec["strings"]:
        df[col] = df[col].astype(str)

    return df


def verify_loaded_table(table_name: str, expected_rows: int, job, table) -> None:
    """Hard-stop post-load guard: never allow silent 0-row or partial loads."""
    if job.errors:
        raise RuntimeError(f"BigQuery load errors for {table_name}: {job.errors}")
    if expected_rows <= 0:
        raise RuntimeError(f"Expected row count for {table_name} must be > 0, got {expected_rows}")
    if job.output_rows != expected_rows:
        raise RuntimeError(
            f"Row count mismatch on {table_name}: job.output_rows={job.output_rows} != expected={expected_rows}"
        )
    if table.num_rows != expected_rows:
        raise RuntimeError(
            f"Table metadata mismatch on {table_name}: table.num_rows={table.num_rows} != expected={expected_rows}"
        )


def load_tables(
    project: str,
    dataset: str,
    data_dir: Path,
    dry_run: bool = False,
    enable_partitioning: bool = False,
) -> None:
    if dry_run:
        for table_name, spec in TABLE_SPECS.items():
            csv_path = data_dir / f"{table_name}.csv"
            df = read_and_type_csv(csv_path, table_name)
            pfield = spec["optional_partition_field"] if enable_partitioning else spec["partition_field"]
            pinfo = f"partition={pfield}" if pfield else "partition=NONE (sandbox-safe)"
            cinfo = f"cluster={spec['clustering_fields']}" if spec["clustering_fields"] else "cluster=NONE"
            print(
                f"[DRY RUN] {table_name:<22} | {len(df):>10,} typed rows | {pinfo} | {cinfo} "
                f"-> {project}.{dataset}.{table_name}"
            )
        return

    from google.cloud import bigquery

    client = bigquery.Client(project=project)
    dataset_ref = f"{project}.{dataset}"
    client.create_dataset(dataset_ref, exists_ok=True)
    schemas = get_schemas()

    for table_name, spec in TABLE_SPECS.items():
        csv_path = data_dir / f"{table_name}.csv"
        df = read_and_type_csv(csv_path, table_name)
        table_id = f"{dataset_ref}.{table_name}"

        job_config = bigquery.LoadJobConfig(
            schema=schemas[table_name],
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        pfield = spec["optional_partition_field"] if enable_partitioning else spec["partition_field"]
        if pfield:
            job_config.time_partitioning = bigquery.TimePartitioning(
                type_=bigquery.TimePartitioningType.DAY,
                field=pfield,
            )
        if spec["clustering_fields"]:
            job_config.clustering_fields = spec["clustering_fields"]

        # Drop existing table so schema/partition/clustering changes apply cleanly
        client.delete_table(table_id, not_found_ok=True)

        job = client.load_table_from_dataframe(df, table_id, job_config=job_config)
        job.result()
        table = client.get_table(table_id)
        verify_loaded_table(table_name, len(df), job, table)

        print(
            f"PASS | {table_name:<22} | {table.num_rows:>10,} rows "
            f"(job.output_rows={job.output_rows:,}, partition={pfield or 'NONE'}) -> {table_id}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load typed pandas DataFrames to BigQuery with Sandbox-safe unpartitioned default & hard-stop checks."
    )
    parser.add_argument("--project", default="driiiportfolio", help="GCP project ID")
    parser.add_argument("--dataset", default="payment_risk_dw", help="BigQuery dataset ID")
    parser.add_argument("--data-dir", default="data", help="Directory containing generated CSV files")
    parser.add_argument(
        "--enable-partitioning",
        action="store_true",
        help="Enable DAY partitioning on fact tables (use only on billed GCP projects without 60-day Sandbox purge).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate CSV typing & row counts without calling BigQuery API",
    )
    args = parser.parse_args()
    load_tables(
        args.project,
        args.dataset,
        Path(args.data_dir),
        dry_run=args.dry_run,
        enable_partitioning=args.enable_partitioning,
    )


if __name__ == "__main__":
    main()
