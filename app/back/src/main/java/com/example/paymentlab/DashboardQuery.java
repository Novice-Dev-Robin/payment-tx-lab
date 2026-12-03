package com.example.paymentlab;

import org.springframework.stereotype.Repository;
import static com.example.paymentlab.Models.*;

/** One PostgreSQL snapshot; return aggregates rather than mapping the complete ledger into Java. */
@Repository
public class DashboardQuery {
    private final PaymentRepository repo;
    public DashboardQuery(PaymentRepository repo) { this.repo = repo; }

    static final String SQL = """
        WITH w AS MATERIALIZED (SELECT * FROM wallets),
        p AS MATERIALIZED (SELECT id,status,amount,buyer_wallet_id,merchant_wallet_id FROM payments),
        t AS MATERIALIZED (SELECT * FROM transfers),
        a AS MATERIALIZED (SELECT payment_id,kind,outcome,finished_at FROM payment_attempts),
        movement AS (
            SELECT wallet_id,sum(incoming) incoming,sum(outgoing) outgoing FROM (
                SELECT merchant_wallet_id wallet_id,amount incoming,0::bigint outgoing FROM t
                UNION ALL SELECT buyer_wallet_id,0::bigint,amount FROM t
            ) m GROUP BY wallet_id
        ), checks AS (
            SELECT w.*,coalesce(m.incoming,0)::bigint incoming,coalesce(m.outgoing,0)::bigint outgoing,
                (w.initial_balance+coalesce(m.incoming,0)-coalesce(m.outgoing,0))::bigint expected
            FROM w LEFT JOIN movement m ON m.wallet_id=w.id
        ), totals AS (
            SELECT coalesce(sum(initial_balance),0)::bigint initial,coalesce(sum(balance),0)::bigint current FROM w
        ), violations(code,payment_id,wallet_id) AS (
            SELECT 'DUPLICATE_TRANSFER',payment_id,NULL::uuid FROM t GROUP BY payment_id HAVING count(*)>1
            UNION ALL
            SELECT 'TRANSFER_BALANCE_RANGE',payment_id,NULL::uuid FROM t
                WHERE buyer_balance_after<0 OR merchant_balance_after<0
                    OR buyer_balance_before>1000000000000 OR merchant_balance_after>1000000000000
            UNION ALL
            SELECT 'PAYMENT_TRANSFER_MISMATCH',p.id,NULL::uuid FROM p LEFT JOIN t ON t.payment_id=p.id
                WHERE NOT ((p.status='SUCCEEDED' AND t.id IS NOT NULL AND t.amount=p.amount
                    AND t.buyer_wallet_id=p.buyer_wallet_id AND t.merchant_wallet_id=p.merchant_wallet_id
                    AND t.buyer_balance_before-t.buyer_balance_after=p.amount
                    AND t.merchant_balance_after-t.merchant_balance_before=p.amount)
                    OR (p.status<>'SUCCEEDED' AND t.id IS NULL))
            UNION ALL
            SELECT 'WALLET_ROLE_MISMATCH',p.id,NULL::uuid FROM p JOIN w b ON b.id=p.buyer_wallet_id
                JOIN w m ON m.id=p.merchant_wallet_id WHERE b.role<>'BUYER' OR m.role<>'MERCHANT'
            UNION ALL
            SELECT 'WALLET_LEDGER_MISMATCH',NULL::uuid,id FROM checks WHERE balance<>expected
            UNION ALL
            SELECT 'WALLET_BALANCE_RANGE',NULL::uuid,id FROM checks WHERE balance<0 OR balance>1000000000000
            UNION ALL
            SELECT 'TOTAL_BALANCE_MISMATCH',NULL::uuid,NULL::uuid FROM totals WHERE initial<>current
            UNION ALL
            SELECT 'RESULT_RECORD_MISSING',p.id,NULL::uuid FROM p WHERE p.status<>'PROCESSING'
                AND NOT EXISTS (SELECT 1 FROM a WHERE a.payment_id=p.id AND a.kind='EXECUTE'
                    AND a.outcome=p.status AND a.finished_at IS NOT NULL)
        ), payment_counts AS (
            SELECT s.status,coalesce(c.n,0) n FROM (VALUES ('PROCESSING'),('SUCCEEDED'),('REJECTED'),('ROLLED_BACK'),('FAILED')) s(status)
            LEFT JOIN (SELECT status,count(*) n FROM p GROUP BY status) c USING(status)
        ), outcome_counts AS (
            SELECT s.outcome,coalesce(c.n,0) n FROM (VALUES ('STARTED'),('SUCCEEDED'),('REJECTED'),('ROLLED_BACK'),('FAILED'),
                ('REPLAYED'),('IN_PROGRESS'),('KEY_CONFLICT'),('UNCONFIRMED'),('RECONCILED')) s(outcome)
            LEFT JOIN (SELECT outcome,count(*) n FROM a GROUP BY outcome) c USING(outcome)
        )
        SELECT jsonb_build_object(
            'wallets',(SELECT coalesce(jsonb_agg(jsonb_build_object('id',id,'role',role,'label',label,
                'initialBalance',initial_balance,'balance',balance,'createdAt',created_at) ORDER BY role,id),'[]'::jsonb) FROM w),
            'paymentCounts',(SELECT jsonb_object_agg(status,n) FROM payment_counts),
            'attemptCounts',jsonb_build_object('total',(SELECT count(*) FROM a),
                'paymentRequests',(SELECT count(*) FROM a WHERE kind<>'RECONCILE'),
                'reconciliations',(SELECT count(*) FROM a WHERE kind='RECONCILE'),
                'byOutcome',(SELECT jsonb_object_agg(outcome,n) FROM outcome_counts)),
            'validation',jsonb_build_object('valid',NOT EXISTS(SELECT 1 FROM violations),
                'initialTotal',totals.initial,'currentTotal',totals.current,
                'walletChecks',(SELECT coalesce(jsonb_agg(jsonb_build_object('walletId',id,'initialBalance',initial_balance,
                    'incoming',incoming,'outgoing',outgoing,'expectedBalance',expected,'actualBalance',balance,
                    'difference',balance-expected) ORDER BY role,id),'[]'::jsonb) FROM checks),
                'violations',(SELECT coalesce(jsonb_agg(jsonb_build_object('code',code,'paymentId',payment_id,'walletId',wallet_id)
                    ORDER BY code,payment_id,wallet_id),'[]'::jsonb) FROM violations),
                'pendingPayments',(SELECT count(*) FROM p WHERE status='PROCESSING'),
                'unfinishedAttempts',(SELECT count(*) FROM a WHERE finished_at IS NULL),
                'checkedAt',transaction_timestamp(),'source','DATABASE'),
            'observedAt',transaction_timestamp(),'testOperationsEnabled',?
        )::text FROM totals
        """;

    Dashboard load(boolean testEnabled) {
        return repo.decode(repo.jdbc().queryForObject(SQL, String.class, testEnabled), Dashboard.class);
    }
}
