-- ============================================================================
-- 01_ddl_schema.sql
-- BigQuery Standard SQL DDL for `driiiportfolio.payment_risk_dw`
-- Includes partitioning, clustering on `fact_chargebacks` (reason_code,
-- recovery_status), and `threshold_simulation` DDL for Looker Studio.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS `driiiportfolio.payment_risk_dw`
OPTIONS (
  location = 'US',
  description = 'Amazon Business Analyst II (Payment Risk Support - VAR) Analytics Warehouse'
);

CREATE OR REPLACE TABLE `driiiportfolio.payment_risk_dw.dim_customers` (
  customer_id STRING NOT NULL OPTIONS (description = 'Surrogate customer primary key (CUST-xxxxxx)'),
  signup_date DATE NOT NULL OPTIONS (description = 'Account creation date'),
  tenure_days INT64 NOT NULL OPTIONS (description = 'Account age in days as of dataset horizon'),
  is_prime_member BOOL NOT NULL OPTIONS (description = 'Prime membership indicator'),
  historical_ltv_usd FLOAT64 NOT NULL OPTIONS (description = 'Estimated historical customer LTV in USD'),
  region STRING NOT NULL OPTIONS (description = 'Geographic region bucket'),
  account_tier STRING NOT NULL OPTIONS (description = 'NEW_ACCOUNT (<30d), DEVELOPING (30-179d), ESTABLISHED (180d+)')
)
CLUSTER BY account_tier, is_prime_member
OPTIONS (description = 'Customer risk & value dimension table (50k accounts)');

CREATE OR REPLACE TABLE `driiiportfolio.payment_risk_dw.fact_transactions` (
  transaction_id STRING NOT NULL OPTIONS (description = 'Transaction primary key (TX-xxxxxxx)'),
  customer_id STRING NOT NULL OPTIONS (description = 'Foreign key -> dim_customers.customer_id'),
  transaction_ts TIMESTAMP NOT NULL OPTIONS (description = 'UTC transaction timestamp (ISO-8601)'),
  transaction_date DATE NOT NULL OPTIONS (description = 'Transaction date partition key'),
  amount_usd FLOAT64 NOT NULL OPTIONS (description = 'Gross transaction amount in USD'),
  product_category STRING NOT NULL OPTIONS (description = 'Merchant category cluster key'),
  payment_method STRING NOT NULL OPTIONS (description = 'Payment instrument type cluster key'),
  device_type STRING NOT NULL OPTIONS (description = 'Checkout device surface'),
  is_velocity_burst BOOL NOT NULL OPTIONS (description = 'True if part of an injected ATO/card-testing burst'),
  burst_id STRING NOT NULL OPTIONS (description = 'Burst cluster identifier or NONE'),
  ml_risk_score FLOAT64 NOT NULL OPTIONS (description = 'Calibrated model fraud probability [0.0001, 0.9999]'),
  is_fraud_label BOOL NOT NULL OPTIONS (description = 'Confirmed ground-truth fraud label'),
  baseline_action STRING NOT NULL OPTIONS (description = 'Decision at baseline threshold 0.50 (BLOCKED/APPROVED)')
)
PARTITION BY transaction_date
CLUSTER BY product_category, payment_method
OPTIONS (description = 'Payment transaction fact table (250k events) partitioned by day');

CREATE OR REPLACE TABLE `driiiportfolio.payment_risk_dw.fact_chargebacks` (
  chargeback_id STRING NOT NULL OPTIONS (description = 'Chargeback primary key (CB-xxxxxx)'),
  transaction_id STRING NOT NULL OPTIONS (description = 'Foreign key -> fact_transactions.transaction_id'),
  customer_id STRING NOT NULL OPTIONS (description = 'Foreign key -> dim_customers.customer_id'),
  chargeback_date DATE NOT NULL OPTIONS (description = 'Chargeback filing date clamped to horizon END_DATE'),
  reason_code STRING NOT NULL OPTIONS (description = 'Dispute reason code cluster key'),
  recovery_status STRING NOT NULL OPTIONS (description = 'UNRECOVERED, RECOVERED, or PENDING_DISPUTE cluster key'),
  disputed_amount_usd FLOAT64 NOT NULL OPTIONS (description = 'Disputed transaction amount in USD'),
  recovered_amount_usd FLOAT64 NOT NULL OPTIONS (description = 'Recovered funds in USD'),
  chargeback_fee_usd FLOAT64 NOT NULL OPTIONS (description = 'Fixed processor dispute fee in USD ($15.00)'),
  net_loss_usd FLOAT64 NOT NULL OPTIONS (description = 'Net financial loss = disputed + fee - recovered'),
  is_horizon_clamped BOOL NOT NULL OPTIONS (description = 'True when simulated chargeback lag exceeded END_DATE')
)
PARTITION BY chargeback_date
CLUSTER BY reason_code, recovery_status
OPTIONS (description = 'Chargeback & dispute recovery fact table clustered for reason/recovery analysis');

CREATE OR REPLACE TABLE `driiiportfolio.payment_risk_dw.threshold_simulation` (
  threshold FLOAT64 NOT NULL,
  true_positives INT64 NOT NULL,
  false_positives INT64 NOT NULL,
  false_negatives INT64 NOT NULL,
  true_negatives INT64 NOT NULL,
  block_rate_pct FLOAT64 NOT NULL,
  precision_pct FLOAT64 NOT NULL,
  recall_pct FLOAT64 NOT NULL,
  f1_score FLOAT64 NOT NULL,
  fp_rate_overall_pct FLOAT64 NOT NULL,
  fp_rate_prime_pct FLOAT64 NOT NULL,
  fp_rate_non_prime_pct FLOAT64 NOT NULL,
  prime_sev1_breach BOOL NOT NULL,
  fraud_saved_usd FLOAT64 NOT NULL,
  fraud_loss_missed_usd FLOAT64 NOT NULL,
  legit_gmv_blocked_usd FLOAT64 NOT NULL,
  margin_lost_usd FLOAT64 NOT NULL,
  net_profit_impact_usd FLOAT64 NOT NULL,
  prime_ltv_at_risk_usd FLOAT64 NOT NULL,
  non_prime_ltv_at_risk_usd FLOAT64 NOT NULL,
  baseline_fraud_loss_usd FLOAT64 NOT NULL
)
OPTIONS (description = 'Pre-computed threshold profit & Prime Sev-1 guardrail curve for Looker Studio');
