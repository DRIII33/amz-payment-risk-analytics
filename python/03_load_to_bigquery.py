"""
03_load_to_bigquery.py
----------------------
Explicit-schema BigQuery loader for `driiiportfolio.payment_risk_dw`.
Prevents CSV `autodetect` type drift across IDs, timestamps, booleans, and floats.

Usage (local CLI or Google Colab):
    python3 python/03_load_to_bigquery.py --project driiiportfolio --dataset payment_risk_dw
"""

from __future__ import annotations

import argparse
from pathlib import Path


def get_schemas():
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


def load_tables(project: str, dataset: str, data_dir: Path, dry_run: bool = False) -> None:
    if dry_run:
        for name in ("dim_customers", "fact_transactions", "fact_chargebacks", "threshold_simulation"):
            csv_path = data_dir / f"{name}.csv"
            print(f"[DRY RUN] Would load {csv_path} -> {project}.{dataset}.{name} (exists={csv_path.exists()})")
        return

    from google.cloud import bigquery

    client = bigquery.Client(project=project)
    dataset_ref = f"{project}.{dataset}"
    client.create_dataset(dataset_ref, exists_ok=True)
    schemas = get_schemas()

    clustering = {
        "fact_transactions": ["product_category", "payment_method"],
        "fact_chargebacks": ["reason_code", "recovery_status"],
    }
    partitioning = {
        "fact_transactions": "transaction_date",
        "fact_chargebacks": "chargeback_date",
    }

    for table_name, schema in schemas.items():
        csv_path = data_dir / f"{table_name}.csv"
        if not csv_path.exists():
            raise FileNotFoundError(f"Missing {csv_path}. Run python/01_generate_payment_data.py & 02_risk_model_evaluation.py first.")

        table_id = f"{dataset_ref}.{table_name}"
        job_config = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.CSV,
            skip_leading_rows=1,
            schema=schema,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
            autodetect=False,
        )
        if table_name in partitioning:
            job_config.time_partitioning = bigquery.TimePartitioning(
                type_=bigquery.TimePartitioningType.DAY,
                field=partitioning[table_name],
            )
        if table_name in clustering:
            job_config.clustering_fields = clustering[table_name]

        with open(csv_path, "rb") as f:
            job = client.load_table_from_file(f, table_id, job_config=job_config)
        job.result()
        table = client.get_table(table_id)
        print(f"Loaded {table.num_rows:>10,} rows -> {table_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load payment risk CSVs to BigQuery with explicit schemas.")
    parser.add_argument("--project", default="driiiportfolio", help="GCP project ID")
    parser.add_argument("--dataset", default="payment_risk_dw", help="BigQuery dataset ID")
    parser.add_argument("--data-dir", default="data", help="Directory containing generated CSV files")
    parser.add_argument("--dry-run", action="store_true", help="Validate file paths without calling BigQuery API")
    args = parser.parse_args()
    load_tables(args.project, args.dataset, Path(args.data_dir), dry_run=args.dry_run)


if __name__ == "__main__":
    main()
