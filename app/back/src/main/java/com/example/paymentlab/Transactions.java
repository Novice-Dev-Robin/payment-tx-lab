package com.example.paymentlab;

import java.util.function.Supplier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class Transactions {
    // 동일 DB를 쓰는 모든 앱 프로세스가 공유하는 데이터셋 잠금이다.
    static final long DATASET_LOCK = 7_221_615_001L;
    private final TransactionTemplate write;
    private final TransactionTemplate read;
    private final JdbcTemplate jdbc;

    public Transactions(PlatformTransactionManager manager, JdbcTemplate jdbc) {
        this.jdbc = jdbc;
        write = new TransactionTemplate(manager);
        write.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        write.setTimeout(15);
        read = new TransactionTemplate(manager);
        read.setReadOnly(true);
        read.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
        read.setTimeout(15);
    }
    public <T> T write(Supplier<T> action) {
        return write.execute(status -> {
            jdbc.execute("SET LOCAL lock_timeout = '3s'");
            jdbc.execute("SET LOCAL statement_timeout = '10s'");
            return action.get();
        });
    }
    public <T> T read(Supplier<T> action) { return read.execute(status -> action.get()); }
    public void sharedLock() { jdbc.execute("SELECT pg_advisory_xact_lock_shared(" + DATASET_LOCK + ")"); }
    public void exclusiveLock() { jdbc.execute("SELECT pg_advisory_xact_lock(" + DATASET_LOCK + ")"); }
}
