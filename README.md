# Amazon Payment Risk Support (VAR) — Analytics & Decisioning Portfolio

End-to-end payment risk analytics warehouse, automated data quality gate, calibrated ML threshold optimizer, and Weekly Business Review (WBR) reporting suite tailored for **Amazon Business Analyst II – AMZ9666.8 (Seattle, WA)**.

Target cloud warehouse: **Google BigQuery** (`driiiportfolio.payment_risk_dw`).  
Execution tested locally in Python 3.11 + SQLite parity (`7/7` tests passed, `8/8` hard-stop DQ checks at `0` violations).

## Key Findings (Seed `42`, 250,000 Transactions)

| Metric | Baseline (`0.500`) | Optimal (`0.300`) | Delta |
| --- | ---: | ---: | ---: |
| Net Economic Impact vs. No-Model | \$44,957.43 | \$84,993.63 | +\$40,036.20 (+89.1%) |
| Fraud Loss Saved | \$76,074.03 | \$175,056.87 | +\$98,982.84 |
| Margin Lost (False Positives, 25% GM) | \$31,116.60 | \$90,063.24 | +\$58,946.64 |
| Recall / Precision | 6.95% / 33.66% | 17.33% / 29.11% | +10.38 pp recall |
| Prime FPR (Sev-1 Guardrail: `<= 2.5%`) | 0.062% | 0.301% | Pass (well below limit) |
| Prime LTV at Risk | \$111,455.98 | \$557,548.40 | Monitored via SOP |

- **Model Quality:** ROC-AUC **0.7908**, PR-AUC **0.1415** (10.1× lift over 1.398% base rate), Brier score **0.0132**.
- **Dataset Scale:** 50,000 customers, 250,000 transactions (**\$29,704,226.93** GMV), 3,496 fraud events, 2,699 chargebacks (**\$483,739.48** net loss; 608 horizon-clamped to `2026-03-31`).
- **Velocity Burst Signal:** 1,350 injected Card-Testing / ATO clusters (7,986 tx) exhibit a **19.25%** fraud rate vs. **0.81%** organic baseline (**23.8× lift**), surfacing **613 flagged accounts** (`>= 4` tx in 24h) inside the last 30 days.

## Portfolio Visuals

![WBR Executive Overview](assets/dashboard_wbr_overview.png)
![Threshold Profit Curve and Prime Guardrail](assets/threshold_profit_curve.png)

## Repository Architecture

```text
amz-payment-risk-analytics/
├── assets/
│   ├── dashboard_wbr_overview.png       # 2x2 WBR visual (trend, category, tenure/Prime, bursts)
│   └── threshold_profit_curve.png       # Profit curve + Prime vs. Non-Prime Sev-1 guardrail
├── data/
│   ├── threshold_simulation.csv         # Tracked threshold curve (0.05..0.95) for Looker Studio
│   └── threshold_summary.json           # Tracked summary metrics (ROC/PR/Brier/optimal points)
├── docs/
│   ├── SOP_Risk_Operations.md           # Sev-1 / Sev-2 escalation, Prime guardrail, rollback SOP
│   └── WORKFLOW_MAPPING.md              # End-to-end workflow map, JD traceability matrix, RACI
├── notebooks/
│   └── amz_payment_risk_colab.ipynb     # One-click Colab walkthrough + optional BigQuery load
├── python/
│   ├── 01_generate_payment_data.py      # Deterministic 250k tx generator w/ ATO velocity bursts
│   ├── 02_risk_model_evaluation.py      # Threshold optimizer, Prime FPR & LTV-at-risk, charts
│   └── 03_load_to_bigquery.py           # Explicit-schema loader for driiiportfolio.payment_risk_dw
├── sql/
│   ├── 01_ddl_schema.sql                # BigQuery DDL w/ partitioning, clustering & sim table
│   ├── 02_wbr_kpi_views.sql             # Daily WBR, tenure/Prime matrix, category risk views
│   ├── 03_dq_audit_checks.sql           # 8 hard-stop DQ checks (0 violations required)
│   └── 04_executive_deep_dives.sql      # Reproducible MAX(date)-anchored Deep Dives 1 & 2
└── tests/
    └── test_payment_risk.py             # 7 automated data/model/asset integrity tests
```

## Quickstart (Local or Google Colab)

```bash
pip install -r requirements.txt
python3 python/01_generate_payment_data.py
python3 python/02_risk_model_evaluation.py
python3 -m unittest discover -s tests -v

# Optional: load to BigQuery (`driiiportfolio.payment_risk_dw`)
python3 python/03_load_to_bigquery.py --project driiiportfolio --dataset payment_risk_dw
```

## Audit & Reproducibility Notes (`AUD-01..04`)

- **AUD-01 (Horizon Clamping):** `chargeback_date` values exceeding `END_DATE` (`2026-03-31`) are clamped and flagged via `is_horizon_clamped = TRUE` (608 rows).
- **AUD-02 (UTC Timestamp Format):** `transaction_ts` is exported as ISO-8601 UTC (`YYYY-MM-DD HH:MM:SS+00:00`) for strict BigQuery `TIMESTAMP` ingestion.
- **AUD-03 (Score Calibration):** `ml_risk_score` is generated from latent risk covariates plus independent Gaussian noise (zero post-event `chargeback_date` leakage).
- **AUD-04 (Execution Honesty):** Python scripts, unit tests, and SQL parity (all 8 DQ checks, WBR rollups, and Deep Dives 1 & 2) were executed and verified locally using Python 3.11 + SQLite. BigQuery-specific Standard SQL syntax (`CREATE SCHEMA`, `COUNTIF`, `SAFE_DIVIDE`, `PARTITION BY`, `CLUSTER BY`, `UNIX_SECONDS`) is audited statically.
