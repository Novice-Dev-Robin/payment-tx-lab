-- setup-local-db.py가 만든 새 전용 DB의 스키마 마이그레이션 이후 관리 계정으로 적용한다.
-- 기존 데이터 삭제·기존 계정 비밀번호 변경·일반 DB의 권한 변경은 수행하지 않는다.
DO $$ BEGIN
    IF current_database() <> 'payment_lab_local' THEN
        RAISE EXCEPTION 'This script is restricted to payment_lab_local';
    END IF;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE
    ON wallets, payments, transfers, payment_attempts TO payment_lab_app;
REVOKE ALL ON flyway_schema_history FROM payment_lab_app;
