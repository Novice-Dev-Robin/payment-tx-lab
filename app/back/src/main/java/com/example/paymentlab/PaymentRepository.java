package com.example.paymentlab;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;
import static com.example.paymentlab.Models.*;

@Repository
public class PaymentRepository {
    private final JdbcTemplate jdbc;
    private final ObjectMapper json;
    public PaymentRepository(JdbcTemplate jdbc, ObjectMapper json) { this.jdbc = jdbc; this.json = json; }
    public JdbcTemplate jdbc() { return jdbc; }

    static Instant instant(ResultSet r, String key) throws SQLException {
        var value = r.getTimestamp(key);
        return value == null ? null : value.toInstant();
    }
    static UUID uuid(ResultSet r, String key) throws SQLException { return r.getObject(key, UUID.class); }
    static final RowMapper<Payment> PAYMENT = (r, n) -> new Payment(uuid(r,"id"), r.getString("request_key"),
            uuid(r,"buyer_wallet_id"), uuid(r,"merchant_wallet_id"), r.getLong("amount"),
            FaultMode.valueOf(r.getString("fault_mode")), PaymentStatus.valueOf(r.getString("status")),
            r.getString("result_code"), instant(r,"created_at"), instant(r,"completed_at"));
    static final RowMapper<Wallet> WALLET = (r, n) -> new Wallet(uuid(r,"id"), r.getString("role"),
            r.getString("label"), r.getLong("initial_balance"), r.getLong("balance"), instant(r,"created_at"));
    static final RowMapper<Transfer> TRANSFER = (r,n) -> new Transfer(uuid(r,"id"), uuid(r,"payment_id"),
            uuid(r,"buyer_wallet_id"), uuid(r,"merchant_wallet_id"), r.getLong("amount"),
            r.getLong("buyer_balance_before"), r.getLong("buyer_balance_after"),
            r.getLong("merchant_balance_before"), r.getLong("merchant_balance_after"), instant(r,"created_at"));

    <T> Optional<T> one(String sql, RowMapper<T> mapper, Object... args) {
        return jdbc.query(sql, mapper, args).stream().findFirst();
    }
    Optional<Payment> byKey(String key) { return one("SELECT * FROM payments WHERE request_key=?", PAYMENT, key); }
    Payment payment(UUID id) {
        return one("SELECT * FROM payments WHERE id=?", PAYMENT, id).orElseThrow(ApiException::missingPayment);
    }
    Payment lockPayment(UUID id, boolean nowait) {
        return one("SELECT * FROM payments WHERE id=? FOR NO KEY UPDATE" + (nowait ? " NOWAIT" : ""), PAYMENT, id)
                .orElseThrow(ApiException::missingPayment);
    }
    UUID token(UUID id) { return jdbc.queryForObject("SELECT execution_token FROM payments WHERE id=?", UUID.class, id); }
    List<Wallet> wallets() { return jdbc.query("SELECT * FROM wallets ORDER BY role,id", WALLET); }
    Wallet wallet(UUID id, boolean lock) {
        return one("SELECT * FROM wallets WHERE id=?" + (lock ? " FOR NO KEY UPDATE" : ""), WALLET, id)
                .orElseThrow(() -> new ApiException(404, "WALLET_NOT_FOUND", "지갑을 찾을 수 없다.", "FIX_INPUT"));
    }
    Transfer transfer(UUID id) {
        return one("SELECT * FROM transfers WHERE payment_id=?", TRANSFER, id).orElse(null);
    }
    List<Transfer> transfers() { return jdbc.query("SELECT * FROM transfers", TRANSFER); }
    List<Payment> payments() { return jdbc.query("SELECT * FROM payments", PAYMENT); }
    Instant snapshotTime() { return jdbc.queryForObject("SELECT transaction_timestamp()", java.sql.Timestamp.class).toInstant(); }
    long count(String sql, Object... args) { return Objects.requireNonNull(jdbc.queryForObject(sql, Long.class, args)); }
    void requireConsistentDataset() {
        // 단일 SQL 스냅샷으로 검사해 다른 결제의 정상 커밋 중간 상태를 오인하지 않는다.
        Boolean invalid=jdbc.queryForObject("""
            SELECT EXISTS (
                SELECT 1 FROM wallets w WHERE w.balance <> w.initial_balance
                    + COALESCE((SELECT sum(t.amount) FROM transfers t WHERE t.merchant_wallet_id=w.id),0)
                    - COALESCE((SELECT sum(t.amount) FROM transfers t WHERE t.buyer_wallet_id=w.id),0)
                UNION ALL
                SELECT 1 FROM payments p
                    JOIN wallets b ON b.id=p.buyer_wallet_id JOIN wallets m ON m.id=p.merchant_wallet_id
                    LEFT JOIN transfers t ON t.payment_id=p.id
                WHERE b.role<>'BUYER' OR m.role<>'MERCHANT'
                    OR ((p.status='SUCCEEDED') <> (t.id IS NOT NULL))
                    OR (t.id IS NOT NULL AND (t.amount<>p.amount OR t.buyer_wallet_id<>p.buyer_wallet_id
                        OR t.merchant_wallet_id<>p.merchant_wallet_id))
                    OR (p.status<>'PROCESSING' AND NOT EXISTS (SELECT 1 FROM payment_attempts a
                        WHERE a.payment_id=p.id AND a.kind='EXECUTE' AND a.outcome=p.status AND a.finished_at IS NOT NULL))
            )
            """,Boolean.class);
        if (Boolean.TRUE.equals(invalid))
            throw new ApiException(409,"INVARIANT_VIOLATION","데이터 불일치가 있어 새 결제 실험을 중단한다.","NONE");
    }
    int insertPayment(UUID id, String key, PaymentRequest r, UUID token) {
        return jdbc.update("""
            INSERT INTO payments(id,request_key,buyer_wallet_id,merchant_wallet_id,amount,fault_mode,status,execution_token)
            VALUES (?,?,?,?,?,?,'PROCESSING',?) ON CONFLICT(request_key) DO NOTHING
            """, id,key,r.buyerWalletId(),r.merchantWalletId(),r.amount(),r.faultMode().name(),token);
    }
    String encode(Object value) {
        try { return json.writeValueAsString(value); }
        catch (Exception e) { throw new IllegalStateException("Cannot encode internal record", e); }
    }
    <T> T decode(String value, Class<T> type) {
        try { return json.readValue(value,type); }
        catch (Exception e) { throw new IllegalStateException("Cannot decode stored record", e); }
    }
    List<Stage> stages(String value) {
        try { return json.readValue(value, new TypeReference<List<Stage>>() {}); }
        catch (Exception e) { throw new IllegalStateException("Cannot decode stored stages", e); }
    }
    UUID insertAttempt(Payment p, UUID requestId, String kind, UUID token, PaymentRequest payload,
                       Outcome outcome, String code, String instance, List<Stage> stages) {
        UUID id = UUID.randomUUID();
        jdbc.update("""
            INSERT INTO payment_attempts(id,payment_id,request_id,kind,execution_token,request_payload,outcome,
                error_code,observed_payment_status,instance_id,stages,finished_at)
            VALUES (?,?,?,?,?,?::jsonb,?,?,?,?,?::jsonb,
                CASE WHEN ? THEN NULL ELSE clock_timestamp() END)
            """, id,p.id(),requestId,kind,token,encode(payload),outcome.name(),code,p.status().name(),instance,
                encode(stages),outcome == Outcome.STARTED || outcome == Outcome.UNCONFIRMED);
        return id;
    }
    void finishAttempt(UUID id, Outcome outcome, String code, PaymentStatus observed, List<Stage> stages) {
        jdbc.update("""
            UPDATE payment_attempts SET outcome=?,error_code=?,observed_payment_status=?,stages=?::jsonb,
                finished_at=clock_timestamp(),execution_token=NULL WHERE id=? AND outcome IN ('STARTED','UNCONFIRMED')
            """, outcome.name(),code,observed.name(),encode(stages),id);
    }
    void complete(UUID id, PaymentStatus status, String code) {
        jdbc.update("UPDATE payments SET status=?, result_code=?, completed_at=clock_timestamp(),execution_token=NULL WHERE id=?",
                status.name(),code,id);
    }
    RowMapper<Attempt> attemptMapper() {
        return (r,n) -> new Attempt(uuid(r,"id"),uuid(r,"payment_id"),uuid(r,"request_id"),r.getString("kind"),
                decode(r.getString("request_payload"),PaymentRequest.class), Outcome.valueOf(r.getString("outcome")),
                r.getString("error_code"),PaymentStatus.valueOf(r.getString("observed_payment_status")),
                r.getString("instance_id"),stages(r.getString("stages")),instant(r,"started_at"),instant(r,"finished_at"));
    }
    static record Cursor(Instant at, UUID id) {
        static Cursor parse(String encoded) {
            if (encoded == null) return null;
            try {
                if (encoded.length() > 256) throw new IllegalArgumentException();
                String[] parts = new String(Base64.getUrlDecoder().decode(encoded), java.nio.charset.StandardCharsets.US_ASCII).split("\\|",-1);
                if (parts.length != 2) throw new IllegalArgumentException();
                return new Cursor(Instant.parse(parts[0]),UUID.fromString(parts[1]));
            } catch (RuntimeException e) { throw ApiException.invalid(); }
        }
        String encode() {
            return Base64.getUrlEncoder().withoutPadding().encodeToString((at + "|" + id).getBytes(java.nio.charset.StandardCharsets.US_ASCII));
        }
    }
    Page<Payment> paymentPage(int limit, PaymentStatus status, String cursorValue) {
        Cursor cursor = Cursor.parse(cursorValue);
        String sql = "SELECT * FROM payments WHERE true";
        List<Object> args = new ArrayList<>();
        if (status != null) { sql += " AND status=?"; args.add(status.name()); }
        if (cursor != null) { sql += " AND (created_at,id)<(?::timestamptz,?)"; args.add(cursor.at().toString()); args.add(cursor.id()); }
        sql += " ORDER BY created_at DESC,id DESC LIMIT ?"; args.add(limit+1);
        List<Payment> rows = jdbc.query(sql,PAYMENT,args.toArray());
        boolean more = rows.size() > limit;
        List<Payment> items = List.copyOf(rows.subList(0,Math.min(limit,rows.size())));
        var last = items.isEmpty() ? null : items.getLast();
        return new Page<>(items,more ? new Cursor(last.createdAt(),last.id()).encode() : null);
    }
    Page<Attempt> attemptPage(UUID paymentId, int limit, String cursorValue) {
        Cursor cursor = Cursor.parse(cursorValue);
        String sql = "SELECT * FROM payment_attempts WHERE payment_id=?";
        List<Object> args = new ArrayList<>(); args.add(paymentId);
        if (cursor != null) { sql += " AND (started_at,id)<(?::timestamptz,?)"; args.add(cursor.at().toString()); args.add(cursor.id()); }
        sql += " ORDER BY started_at DESC,id DESC LIMIT ?"; args.add(limit+1);
        List<Attempt> rows = jdbc.query(sql,attemptMapper(),args.toArray());
        boolean more = rows.size() > limit;
        List<Attempt> items = List.copyOf(rows.subList(0,Math.min(limit,rows.size())));
        var last = items.isEmpty() ? null : items.getLast();
        return new Page<>(items, more ? new Cursor(last.startedAt(),last.id()).encode() : null);
    }
}
