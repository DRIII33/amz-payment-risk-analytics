-- ============================================================================
-- 04_executive_deep_dives.sql
-- Executive Ad-Hoc Deep Dives for Amazon Payment Risk Support (VAR).
-- BUG 3 FIX: Anchors relative 30-day lookbacks to MAX(transaction_date) so
-- queries remain permanently reproducible regardless of execution date.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- DEEP DIVE 1: Chargeback Net Loss & Recovery Leakage by Reason Code
-- (Rolling 30-day window anchored to dataset MAX(transaction_date))
-- ----------------------------------------------------------------------------
WITH anchor AS (
  SELECT MAX(transaction_date) AS max_tx_date
  FROM `driiiportfolio.payment_risk_dw.fact_transactions`
)
SELECT
  cb.reason_code,
  cb.recovery_status,
  COUNT(*) AS chargeback_count,
  ROUND(SUM(cb.disputed_amount_usd), 2) AS gross_disputed_usd,
  ROUND(SUM(cb.recovered_amount_usd), 2) AS recovered_usd,
  ROUND(SUM(cb.chargeback_fee_usd), 2) AS fees_usd,
  ROUND(SUM(cb.net_loss_usd), 2) AS net_loss_usd,
  ROUND(SAFE_DIVIDE(SUM(cb.recovered_amount_usd), SUM(cb.disputed_amount_usd)) * 100, 2) AS recovery_rate_pct
FROM `driiiportfolio.payment_risk_dw.fact_chargebacks` cb
JOIN `driiiportfolio.payment_risk_dw.fact_transactions` t
  ON cb.transaction_id = t.transaction_id
CROSS JOIN anchor a
WHERE t.transaction_date >= DATE_SUB(a.max_tx_date, INTERVAL 30 DAY)
GROUP BY cb.reason_code, cb.recovery_status
ORDER BY net_loss_usd DESC;

-- ----------------------------------------------------------------------------
-- DEEP DIVE 2: 24-Hour Rolling Velocity Burst Detection (Card-Testing / ATO)
-- Surfaces accounts hitting >= 4 transactions within any 86,400-second window.
-- ----------------------------------------------------------------------------
WITH anchor AS (
  SELECT MAX(transaction_date) AS max_tx_date
  FROM `driiiportfolio.payment_risk_dw.fact_transactions`
),
windowed AS (
  SELECT
    t.customer_id,
    t.transaction_id,
    t.transaction_ts,
    t.product_category,
    t.amount_usd,
    t.is_fraud_label,
    t.ml_risk_score,
    COUNT(*) OVER (
      PARTITION BY t.customer_id
      ORDER BY UNIX_SECONDS(t.transaction_ts)
      RANGE BETWEEN 86400 PRECEDING AND CURRENT ROW
    ) AS tx_count_24h,
    SUM(t.amount_usd) OVER (
      PARTITION BY t.customer_id
      ORDER BY UNIX_SECONDS(t.transaction_ts)
      RANGE BETWEEN 86400 PRECEDING AND CURRENT ROW
    ) AS spend_24h_usd
  FROM `driiiportfolio.payment_risk_dw.fact_transactions` t
  CROSS JOIN anchor a
  WHERE t.transaction_date >= DATE_SUB(a.max_tx_date, INTERVAL 30 DAY)
)
SELECT
  w.customer_id,
  c.is_prime_member,
  c.account_tier,
  MAX(w.tx_count_24h) AS peak_tx_24h,
  ROUND(MAX(w.spend_24h_usd), 2) AS peak_spend_24h_usd,
  COUNTIF(w.is_fraud_label) AS confirmed_fraud_tx,
  ROUND(AVG(w.ml_risk_score), 4) AS avg_risk_score,
  STRING_AGG(DISTINCT w.product_category, ', ' ORDER BY w.product_category) AS categories_hit
FROM windowed w
JOIN `driiiportfolio.payment_risk_dw.dim_customers` c
  ON w.customer_id = c.customer_id
WHERE w.tx_count_24h >= 4
GROUP BY w.customer_id, c.is_prime_member, c.account_tier
ORDER BY peak_tx_24h DESC, peak_spend_24h_usd DESC
LIMIT 50;
