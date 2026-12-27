-- ============================================================================
-- 03_dq_audit_checks.sql
-- Hard-Stop Data Quality Gate for `driiiportfolio.payment_risk_dw`.
-- Pipeline MUST halt downstream WBR/MBR publication if any check returns
-- violation_count > 0.
-- ============================================================================

WITH dq_checks AS (
  -- 1. Duplicate primary keys on fact_transactions
  SELECT
    'DUP_TX_PK' AS check_name,
    'CRITICAL' AS severity,
    COUNT(*) AS violation_count
  FROM (
    SELECT transaction_id
    FROM `driiiportfolio.payment_risk_dw.fact_transactions`
    GROUP BY transaction_id
    HAVING COUNT(*) > 1
  )

  UNION ALL

  -- 2. Orphan foreign keys (transactions -> customers)
  SELECT
    'ORPHAN_TX_CUSTOMER_FK',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_transactions` t
  LEFT JOIN `driiiportfolio.payment_risk_dw.dim_customers` c
    ON t.customer_id = c.customer_id
  WHERE c.customer_id IS NULL

  UNION ALL

  -- 3. Orphan foreign keys (chargebacks -> transactions)
  SELECT
    'ORPHAN_CB_TX_FK',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_chargebacks` cb
  LEFT JOIN `driiiportfolio.payment_risk_dw.fact_transactions` t
    ON cb.transaction_id = t.transaction_id
  WHERE t.transaction_id IS NULL

  UNION ALL

  -- 4. Non-positive transaction amounts
  SELECT
    'NEGATIVE_OR_ZERO_AMOUNT',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_transactions`
  WHERE amount_usd <= 0

  UNION ALL

  -- 5. BUG 6 addition: ML risk score out of [0, 1] bounds
  SELECT
    'ML_RISK_SCORE_OUT_OF_RANGE',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_transactions`
  WHERE ml_risk_score < 0.0 OR ml_risk_score > 1.0 OR IS_NAN(ml_risk_score)

  UNION ALL

  -- 6. BUG 6 addition: Null critical fields across fact_transactions
  SELECT
    'NULL_CRITICAL_FIELDS',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_transactions`
  WHERE transaction_id IS NULL
     OR customer_id IS NULL
     OR transaction_ts IS NULL
     OR transaction_date IS NULL
     OR amount_usd IS NULL
     OR ml_risk_score IS NULL
     OR is_fraud_label IS NULL

  UNION ALL

  -- 7. BUG 6 addition: Chargeback dates exceeding dataset horizon (AUD-01)
  SELECT
    'FUTURE_CHARGEBACK_DATES',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_chargebacks` cb
  CROSS JOIN (
    SELECT MAX(transaction_date) AS max_tx_date
    FROM `driiiportfolio.payment_risk_dw.fact_transactions`
  ) h
  WHERE cb.chargeback_date > h.max_tx_date

  UNION ALL

  -- 8. Chargeback filed before the underlying transaction date
  SELECT
    'CHARGEBACK_BEFORE_TX_DATE',
    'CRITICAL',
    COUNT(*)
  FROM `driiiportfolio.payment_risk_dw.fact_chargebacks` cb
  JOIN `driiiportfolio.payment_risk_dw.fact_transactions` t
    ON cb.transaction_id = t.transaction_id
  WHERE cb.chargeback_date < t.transaction_date
)
SELECT
  check_name,
  severity,
  violation_count,
  IF(violation_count = 0, 'PASS', 'FAIL_HARD_STOP') AS status
FROM dq_checks
ORDER BY check_name;
