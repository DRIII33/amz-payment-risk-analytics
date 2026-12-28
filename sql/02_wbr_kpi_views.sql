-- ============================================================================
-- 02_wbr_kpi_views.sql
-- BigQuery Standard SQL analytical serving views for Weekly/Monthly Business
-- Reviews (WBR/MBR) and Looker Studio / Tableau executive dashboards.
-- Synced with live `driiiportfolio.payment_risk_dw` views (includes
-- `prime_legit_tx` denominator for exact weighted multi-day Prime FPR).
-- ============================================================================

-- 1. Daily WBR KPI Rollup (Volume, GMV, Fraud Rate, Block Rate, Prime FPR)
CREATE OR REPLACE VIEW `driiiportfolio.payment_risk_dw.vw_daily_wbr_kpis` AS
SELECT
  t.transaction_date,
  COUNT(*) AS total_tx,
  ROUND(SUM(t.amount_usd), 2) AS gross_gmv_usd,
  COUNTIF(t.is_fraud_label) AS fraud_tx,
  ROUND(SAFE_DIVIDE(COUNTIF(t.is_fraud_label), COUNT(*)) * 100, 3) AS fraud_rate_pct,
  ROUND(SUM(IF(t.is_fraud_label, t.amount_usd, 0)), 2) AS fraud_gmv_usd,
  COUNTIF(t.baseline_action = 'BLOCKED') AS blocked_tx,
  ROUND(SAFE_DIVIDE(COUNTIF(t.baseline_action = 'BLOCKED'), COUNT(*)) * 100, 3) AS block_rate_pct,
  COUNTIF(NOT t.is_fraud_label AND c.is_prime_member) AS prime_legit_tx,
  ROUND(
    SAFE_DIVIDE(
      COUNTIF(t.baseline_action = 'BLOCKED' AND NOT t.is_fraud_label AND c.is_prime_member),
      COUNTIF(NOT t.is_fraud_label AND c.is_prime_member)
    ) * 100,
    3
  ) AS prime_fpr_pct,
  COUNTIF(t.is_velocity_burst) AS burst_tx,
  COUNTIF(t.baseline_action = 'BLOCKED' AND NOT t.is_fraud_label AND c.is_prime_member) AS prime_fp_count
FROM `driiiportfolio.payment_risk_dw.fact_transactions` t
JOIN `driiiportfolio.payment_risk_dw.dim_customers` c
  ON t.customer_id = c.customer_id
GROUP BY t.transaction_date;

-- 2. Account Tenure & Prime Risk Matrix
CREATE OR REPLACE VIEW `driiiportfolio.payment_risk_dw.vw_tenure_prime_risk` AS
SELECT
  c.account_tier,
  c.is_prime_member,
  COUNT(*) AS total_tx,
  ROUND(SUM(t.amount_usd), 2) AS gross_gmv_usd,
  COUNTIF(t.is_fraud_label) AS fraud_tx,
  ROUND(SAFE_DIVIDE(COUNTIF(t.is_fraud_label), COUNT(*)) * 100, 3) AS fraud_rate_pct,
  ROUND(AVG(t.ml_risk_score), 4) AS avg_ml_risk_score,
  ROUND(
    SAFE_DIVIDE(
      COUNTIF(t.baseline_action = 'BLOCKED' AND NOT t.is_fraud_label),
      COUNTIF(NOT t.is_fraud_label)
    ) * 100,
    3
  ) AS baseline_fpr_pct,
  ROUND(AVG(c.historical_ltv_usd), 2) AS avg_customer_ltv_usd
FROM `driiiportfolio.payment_risk_dw.fact_transactions` t
JOIN `driiiportfolio.payment_risk_dw.dim_customers` c
  ON t.customer_id = c.customer_id
GROUP BY c.account_tier, c.is_prime_member;

-- 3. Weekly Category Exposure & Chargeback Summary
CREATE OR REPLACE VIEW `driiiportfolio.payment_risk_dw.vw_category_risk_summary` AS
SELECT
  t.product_category,
  COUNT(*) AS total_tx,
  ROUND(SUM(t.amount_usd), 2) AS gross_gmv_usd,
  COUNTIF(t.is_fraud_label) AS fraud_tx,
  ROUND(SAFE_DIVIDE(COUNTIF(t.is_fraud_label), COUNT(*)) * 100, 3) AS fraud_rate_pct,
  COUNT(cb.chargeback_id) AS chargeback_count,
  ROUND(COALESCE(SUM(cb.net_loss_usd), 0), 2) AS chargeback_net_loss_usd,
  ROUND(SAFE_DIVIDE(COALESCE(SUM(cb.net_loss_usd), 0), SUM(t.amount_usd)) * 10000, 2) AS loss_bps_of_gmv
FROM `driiiportfolio.payment_risk_dw.fact_transactions` t
LEFT JOIN `driiiportfolio.payment_risk_dw.fact_chargebacks` cb
  ON t.transaction_id = cb.transaction_id
GROUP BY t.product_category;
