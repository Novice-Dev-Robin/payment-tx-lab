package com.example.paymentlab;

import java.util.*;
import org.springframework.stereotype.Service;
import static com.example.paymentlab.Models.*;

@Service
public class QueryService {
    final PaymentRepository repo;
    final Transactions tx;
    final LabProperties properties;
    final org.springframework.core.env.Environment environment;
    public QueryService(PaymentRepository repo, Transactions tx, LabProperties properties,
                        org.springframework.core.env.Environment environment) {
        this.repo=repo; this.tx=tx; this.properties=properties; this.environment=environment;
    }
    boolean testEnabled() {
        return properties.testOperationsEnabled() && environment.acceptsProfiles(org.springframework.core.env.Profiles.of("local","test"));
    }
    static boolean consistent(Payment p, Transfer t) {
        if (p.status() != PaymentStatus.SUCCEEDED) return t == null;
        return t != null && t.amount() == p.amount() && t.buyerWalletId().equals(p.buyerWalletId())
                && t.merchantWalletId().equals(p.merchantWalletId())
                && t.buyerBalanceBefore()-t.buyerBalanceAfter()==p.amount()
                && t.merchantBalanceAfter()-t.merchantBalanceBefore()==p.amount();
    }
    String confirmation(Payment p) {
        if (!consistent(p,repo.transfer(p.id()))) return "REQUIRED";
        long unconfirmed = repo.count("SELECT count(*) FROM payment_attempts WHERE payment_id=? AND outcome='UNCONFIRMED'",p.id());
        if (unconfirmed > 0) return "REQUIRED";
        return p.status() == PaymentStatus.PROCESSING ? "PENDING" : "CONFIRMED";
    }
    Detail detail(UUID id, String key, UUID requestId) {
        return tx.read(() -> {
            Payment p = id != null ? repo.payment(id) : repo.byKey(key).orElseThrow(ApiException::missingPayment);
            Transfer t = repo.transfer(p.id());
            ApiError error = consistent(p,t) ? null : error("INVARIANT_VIOLATION","결제와 금액 이동이 일치하지 않는다.","NONE");
            var wallets = repo.wallets().stream().filter(w -> w.id().equals(p.buyerWalletId()) || w.id().equals(p.merchantWalletId())).toList();
            return new Detail(requestId,p,t,wallets,null,false,confirmation(p),repo.snapshotTime(),error);
        });
    }
    static ApiError error(String code, String message, String retry) { return new ApiError(code,message,List.of(),retry); }
    public Validation validation() { return tx.read(this::validateSnapshot); }
    Validation validateSnapshot() {
        var wallets=repo.wallets(); var payments=repo.payments(); var transfers=repo.transfers();
        Map<UUID,Transfer> byPayment=new HashMap<>();
        Map<UUID,Long> incoming=new HashMap<>(), outgoing=new HashMap<>();
        List<Violation> violations=new ArrayList<>();
        for (Transfer t:transfers) {
            if (byPayment.put(t.paymentId(),t)!=null) violations.add(new Violation("DUPLICATE_TRANSFER",t.paymentId(),null));
            incoming.merge(t.merchantWalletId(),t.amount(),Long::sum);
            outgoing.merge(t.buyerWalletId(),t.amount(),Long::sum);
            if (t.buyerBalanceAfter()<0 || t.merchantBalanceAfter()<0 || t.buyerBalanceBefore()>1_000_000_000_000L
                    || t.merchantBalanceAfter()>1_000_000_000_000L) violations.add(new Violation("TRANSFER_BALANCE_RANGE",t.paymentId(),null));
        }
        Map<UUID,Wallet> byWallet=new HashMap<>();
        for (Wallet w:wallets) byWallet.put(w.id(),w);
        for (Payment p:payments) {
            if (!consistent(p,byPayment.get(p.id()))) violations.add(new Violation("PAYMENT_TRANSFER_MISMATCH",p.id(),null));
            if (!byWallet.get(p.buyerWalletId()).role().equals("BUYER") || !byWallet.get(p.merchantWalletId()).role().equals("MERCHANT"))
                violations.add(new Violation("WALLET_ROLE_MISMATCH",p.id(),null));
        }
        List<WalletCheck> checks=new ArrayList<>();
        long initial=0, current=0;
        for (Wallet w:wallets) {
            long in=incoming.getOrDefault(w.id(),0L),out=outgoing.getOrDefault(w.id(),0L);
            long expected=w.initialBalance()+in-out, diff=w.balance()-expected;
            initial+=w.initialBalance(); current+=w.balance();
            checks.add(new WalletCheck(w.id(),w.initialBalance(),in,out,expected,w.balance(),diff));
            if (diff!=0) violations.add(new Violation("WALLET_LEDGER_MISMATCH",null,w.id()));
            if (w.balance()<0 || w.balance()>1_000_000_000_000L) violations.add(new Violation("WALLET_BALANCE_RANGE",null,w.id()));
        }
        if (initial!=current) violations.add(new Violation("TOTAL_BALANCE_MISMATCH",null,null));
        repo.jdbc().query("""
            SELECT p.id FROM payments p WHERE p.status<>'PROCESSING'
            AND NOT EXISTS (SELECT 1 FROM payment_attempts a WHERE a.payment_id=p.id AND a.kind='EXECUTE'
                AND a.outcome=p.status AND a.finished_at IS NOT NULL)
            """, (org.springframework.jdbc.core.RowCallbackHandler) r -> violations.add(new Violation("RESULT_RECORD_MISSING",r.getObject(1,UUID.class),null)));
        long pending=payments.stream().filter(p->p.status()==PaymentStatus.PROCESSING).count();
        long unfinished=repo.count("SELECT count(*) FROM payment_attempts WHERE finished_at IS NULL");
        return new Validation(violations.isEmpty(),initial,current,List.copyOf(checks),List.copyOf(violations),pending,unfinished,repo.snapshotTime(),"DATABASE");
    }
    public Dashboard dashboard() {
        return tx.read(() -> {
            Map<PaymentStatus,Long> payments=new EnumMap<>(PaymentStatus.class);
            for (var status:PaymentStatus.values()) payments.put(status,0L);
            repo.jdbc().query("SELECT status,count(*) FROM payments GROUP BY status", (org.springframework.jdbc.core.RowCallbackHandler) r -> payments.put(PaymentStatus.valueOf(r.getString(1)),r.getLong(2)));
            Map<Outcome,Long> outcomes=new EnumMap<>(Outcome.class);
            for(var outcome:Outcome.values()) outcomes.put(outcome,0L);
            repo.jdbc().query("SELECT outcome,count(*) FROM payment_attempts GROUP BY outcome", (org.springframework.jdbc.core.RowCallbackHandler) r -> outcomes.put(Outcome.valueOf(r.getString(1)),r.getLong(2)));
            long total=outcomes.values().stream().mapToLong(Long::longValue).sum();
            long reconciliations=repo.count("SELECT count(*) FROM payment_attempts WHERE kind='RECONCILE'");
            return new Dashboard(repo.wallets(),payments,new AttemptCounts(total,total-reconciliations,reconciliations,outcomes),validateSnapshot(),repo.snapshotTime(),testEnabled());
        });
    }
}
