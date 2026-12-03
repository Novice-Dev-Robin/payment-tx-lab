-- Run as payment_lab_app on a NEW, empty task database. Always rolls back.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO wallets(id, role, label, initial_balance, balance)
VALUES ('00000000-0000-4000-8000-000000000001', 'BUYER', 'permission-probe', 100, 100);
UPDATE wallets SET balance=99 WHERE id='00000000-0000-4000-8000-000000000001';
SELECT balance=99 AS updated FROM wallets WHERE id='00000000-0000-4000-8000-000000000001';
DELETE FROM wallets WHERE id='00000000-0000-4000-8000-000000000001';
ROLLBACK;
