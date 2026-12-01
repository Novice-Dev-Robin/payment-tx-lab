package com.example.paymentlab;

import jakarta.validation.Validator;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Service;
import static com.example.paymentlab.Models.*;

@Service
public class PaymentService {
    private static final org.slf4j.Logger log=org.slf4j.LoggerFactory.getLogger(PaymentService.class);
    private final PaymentRepository repo;
    private final Transactions tx;
    private final QueryService queries;
    private final LabProperties properties;
    private final Validator validator;
    public PaymentService(PaymentRepository repo, Transactions tx, QueryService queries, LabProperties properties, Validator validator) {
        this.repo=repo; this.tx=tx; this.queries=queries; this.properties=properties; this.validator=validator;
    }
    record Registration(Payment payment, UUID attemptId, UUID token, boolean owner, boolean conflict) {}
    // 이 예외가 TransactionTemplate 밖으로 그대로 전달된 경우에만 rollback 완료를 확인한 것이다.
    static class ConfirmedAbort extends RuntimeException {
        final PaymentStatus status; final String code;
        ConfirmedAbort(PaymentStatus status,String code) { this.status=status; this.code=code; }
    }
    static void key(String value) {
        if (value == null || !value.matches("[A-Za-z0-9_-]{8,128}")) throw ApiException.invalid();
    }
    void validate(PaymentRequest r) {
        if (r==null || !validator.validate(r).isEmpty()) throw ApiException.invalid();
    }
    static Stage observed(String name) { return new Stage(name,Instant.now(),"EXECUTION_OBSERVATION"); }
    static Stage committed(String name) { return new Stage(name,Instant.now(),"COMMITTED_RESULT"); }
    void roles(PaymentRequest r, boolean locked) {
        if (r.buyerWalletId().equals(r.merchantWalletId())) throw ApiException.invalid();
        Wallet buyer=repo.wallet(r.buyerWalletId(),locked), merchant=repo.wallet(r.merchantWalletId(),locked);
        if (!buyer.role().equals("BUYER") || !merchant.role().equals("MERCHANT"))
            throw new ApiException(422,"WALLET_ROLE_MISMATCH","구매자와 가맹점의 지갑 역할을 확인해야 한다.","FIX_INPUT");
    }
    Registration register(String key,PaymentRequest r, UUID requestId) {
        return tx.write(() -> {
            tx.sharedLock();
            Optional<Payment> existing=repo.byKey(key);
            boolean owner=false; UUID token=UUID.randomUUID();
            if (existing.isEmpty()) {
                repo.requireConsistentDataset();
                roles(r,false);
                owner=repo.insertPayment(UUID.randomUUID(),key,r,token)==1;
            }
            Payment p=repo.byKey(key).orElseThrow();
            boolean conflict=!p.sameContent(r);
            Outcome outcome=owner ? Outcome.STARTED : conflict ? Outcome.KEY_CONFLICT :
                    p.status()==PaymentStatus.PROCESSING ? Outcome.IN_PROGRESS : Outcome.REPLAYED;
            UUID attempt=repo.insertAttempt(p,requestId,owner?"EXECUTE":conflict?"CONFLICT":"REPLAY",owner?token:null,r,
                    outcome,conflict?"KEY_CONFLICT":null,properties.instanceId(),List.of(observed("REQUEST_REGISTERED")));
            return new Registration(p,attempt,token,owner,conflict);
        });
    }
    public Result pay(String key,PaymentRequest request,UUID requestId) {
        key(key); validate(request);
        Registration registration;
        try { registration=register(key,request,requestId); }
        catch (ApiException e) { throw e; }
        catch (RuntimeException e) { return unconfirmed(requestId,null,null); }
        if (registration.conflict()) return response(requestId,registration,409,false,"KEY_CONFLICT");
        if (!registration.owner()) return response(requestId,registration,
                registration.payment().status()==PaymentStatus.PROCESSING?202:200,true,null);
        List<Stage> stages=new ArrayList<>();
        stages.add(committed("REQUEST_REGISTRATION_COMMITTED"));
        try {
            execute(registration,request,stages);
        } catch (ConfirmedAbort e) {
            // T2가 끝난 뒤 T3를 시작한다. 외부 트랜잭션이나 REQUIRES_NEW 중첩은 없다.
            try { finalizeAbort(registration,e,stages); }
            catch (RuntimeException recordingFailure) { return recover(requestId,registration); }
        } catch (RuntimeException uncertain) {
            // SQL/commit/rollback 통신 예외를 결제 실패로 추정하지 않는다.
            return recover(requestId,registration);
        }
        return response(requestId,registration,0,false,null);
    }
    void execute(Registration r,PaymentRequest request,List<Stage> stages) {
        tx.write(() -> {
            try { executeWithinTransaction(r,request,stages); }
            catch (ConfirmedAbort expected) { throw expected; }
            catch (RuntimeException beforeCommit) {
                // 콜백 안의 오류를 표시한다. commit/rollback 통신 오류는 이 경계를 통과하지 않는다.
                stages.add(observed("EXECUTION_ERROR_OBSERVED"));
                log.warn("execution aborted paymentId={} exceptionType={}",r.payment().id(),beforeCommit.getClass().getName());
                throw new ConfirmedAbort(PaymentStatus.FAILED,"EXECUTION_FAILED");
            }
            return null;
        });
    }
    void executeWithinTransaction(Registration r,PaymentRequest request,List<Stage> stages) {
            tx.sharedLock();
            Payment p=repo.lockPayment(r.payment().id(),false);
            if (p.status()!=PaymentStatus.PROCESSING || !r.token().equals(repo.token(p.id()))) return;
            stages.add(observed("PAYMENT_LOCK_ACQUIRED"));
            var ids=new ArrayList<>(List.of(p.buyerWalletId(),p.merchantWalletId()));
            ids.sort(Comparator.comparing(UUID::toString));
            Map<UUID,Wallet> wallets=new HashMap<>();
            for (UUID id:ids) wallets.put(id,repo.wallet(id,true));
            Wallet buyer=wallets.get(p.buyerWalletId()),merchant=wallets.get(p.merchantWalletId());
            stages.add(observed("WALLETS_LOCK_ACQUIRED"));
            if (!buyer.role().equals("BUYER") || !merchant.role().equals("MERCHANT"))
                throw new ConfirmedAbort(PaymentStatus.REJECTED,"WALLET_ROLE_MISMATCH");
            if (buyer.balance()<p.amount()) throw new ConfirmedAbort(PaymentStatus.REJECTED,"INSUFFICIENT_BALANCE");
            if (merchant.balance()>1_000_000_000_000L-p.amount()) throw new ConfirmedAbort(PaymentStatus.REJECTED,"BALANCE_LIMIT_EXCEEDED");
            int debited=repo.jdbc().update("UPDATE wallets SET balance=balance-? WHERE id=? AND balance>=?",p.amount(),p.buyerWalletId(),p.amount());
            if (debited!=1) throw new IllegalStateException("Unexpected debit row count");
            stages.add(observed("BUYER_DEBIT_EXECUTED"));
            if (request.faultMode()==FaultMode.AFTER_BUYER_DEBIT) throw new ConfirmedAbort(PaymentStatus.ROLLED_BACK,"INJECTED_ROLLBACK");
            int credited=repo.jdbc().update("UPDATE wallets SET balance=balance+? WHERE id=? AND balance<=?",p.amount(),p.merchantWalletId(),1_000_000_000_000L-p.amount());
            if (credited!=1) throw new IllegalStateException("Unexpected credit row count");
            stages.add(observed("MERCHANT_CREDIT_EXECUTED"));
            repo.jdbc().update("""
                INSERT INTO transfers(id,payment_id,buyer_wallet_id,merchant_wallet_id,amount,
                    buyer_balance_before,buyer_balance_after,merchant_balance_before,merchant_balance_after)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,UUID.randomUUID(),p.id(),p.buyerWalletId(),p.merchantWalletId(),p.amount(),buyer.balance(),buyer.balance()-p.amount(),merchant.balance(),merchant.balance()+p.amount());
            stages.add(observed("TRANSFER_INSERT_EXECUTED"));
            repo.complete(p.id(),PaymentStatus.SUCCEEDED,"PAYMENT_SUCCEEDED");
            stages.add(observed("SUCCESS_STATUS_UPDATED"));
            // 성공 전용 단계는 별도 복사본에 넣는다. 마지막 SQL이 실패해도 T3에 커밋 단계로 남지 않는다.
            var successStages=new ArrayList<>(stages);
            successStages.add(committed("PAYMENT_AND_TRANSFER_RECORDED"));
            repo.finishAttempt(r.attemptId(),Outcome.SUCCEEDED,null,PaymentStatus.SUCCEEDED,successStages);
    }
    void finalizeAbort(Registration r,ConfirmedAbort failure,List<Stage> stages) {
        stages.add(observed("EXECUTION_ROLLBACK_CONFIRMED"));
        tx.write(() -> {
            tx.sharedLock();
            Payment p=repo.lockPayment(r.payment().id(),false);
            if (p.status()!=PaymentStatus.PROCESSING || !r.token().equals(repo.token(p.id()))) return null;
            if (repo.transfer(p.id())!=null) throw new ApiException(409,"INVARIANT_VIOLATION","금액 이동 불일치다.","NONE");
            repo.complete(p.id(),failure.status,failure.code);
            repo.finishAttempt(r.attemptId(),Outcome.valueOf(failure.status.name()),failure.code,failure.status,stages);
            return null;
        });
    }
    Result response(UUID requestId,Registration r,int requestedStatus,boolean replay,String forcedCode) {
        try {
            return tx.read(() -> {
                Payment p=repo.payment(r.payment().id());
                if (!QueryService.consistent(p,repo.transfer(p.id())))
                    return new Result(409,new PaymentResponse(requestId,p,r.attemptId(),replay,"REQUIRED",repo.snapshotTime(),
                            QueryService.error("INVARIANT_VIOLATION","결제와 금액 이동이 일치하지 않는다.","NONE")));
                int status=requestedStatus;
                if (status==0) status=switch(p.status()) {
                    case SUCCEEDED -> 201; case REJECTED -> 422; case ROLLED_BACK -> 409; case FAILED -> 503; case PROCESSING -> 202;
                };
                if (status==202 && p.status()!=PaymentStatus.PROCESSING) status=200;
                String code=forcedCode;
                if (code==null && !replay && p.status()!=PaymentStatus.SUCCEEDED && p.status()!=PaymentStatus.PROCESSING) code=p.resultCode();
                ApiError error=code==null?null:QueryService.error(code,message(code),forcedCode!=null?"FIX_INPUT":"NEW_KEY");
                return new Result(status,new PaymentResponse(requestId,p,r.attemptId(),replay,queries.confirmation(p),repo.snapshotTime(),error));
            });
        } catch (RuntimeException failure) { return unconfirmed(requestId,r.payment(),r.attemptId()); }
    }
    static String message(String code) {
        return switch(code) {
            case "INSUFFICIENT_BALANCE" -> "구매자 잔액이 부족하다.";
            case "BALANCE_LIMIT_EXCEEDED" -> "가맹점 잔액 상한을 초과한다.";
            case "INJECTED_ROLLBACK" -> "차감 직후 오류 주입으로 전체 롤백했다.";
            case "KEY_CONFLICT" -> "같은 요청 키에 다른 결제 내용을 사용할 수 없다.";
            default -> "결제 결과 코드를 확인해야 한다.";
        };
    }
    Result recover(UUID requestId,Registration r) {
        try {
            Payment current=tx.read(()->repo.payment(r.payment().id()));
            if (current.status()!=PaymentStatus.PROCESSING) return response(requestId,r,200,false,null);
        } catch (RuntimeException ignored) { /* DB 확인 불가. 원래 키로 조회한다. */ }
        return unconfirmed(requestId,r.payment(),r.attemptId());
    }
    static Result unconfirmed(UUID requestId,Payment p,UUID attemptId) {
        return new Result(503,new PaymentResponse(requestId,p,attemptId,false,"REQUIRED",Instant.now(),
                QueryService.error("RESULT_UNCONFIRMED","결과 확인이 필요하다. 같은 요청 키로 조회해야 한다.","QUERY_SAME_KEY")));
    }
    public Result reconcile(UUID id,UUID requestId) {
        try {
            return tx.write(() -> {
                tx.sharedLock();
                Payment p=repo.lockPayment(id,true);
                if (!QueryService.consistent(p,repo.transfer(id)))
                    throw new ApiException(409,"INVARIANT_VIOLATION","결제와 금액 이동이 일치하지 않는다.","NONE");
                if (p.status()==PaymentStatus.PROCESSING) {
                    repo.complete(id,PaymentStatus.FAILED,"EXECUTION_INTERRUPTED");
                    var unfinished=repo.jdbc().queryForList("SELECT id,stages FROM payment_attempts WHERE payment_id=? AND outcome IN ('STARTED','UNCONFIRMED')",id);
                    for (var row:unfinished) {
                        var stages=new ArrayList<>(repo.stages(row.get("stages").toString()));
                        stages.add(observed("EXECUTION_OWNERSHIP_TERMINATED"));
                        repo.finishAttempt((UUID)row.get("id"),Outcome.FAILED,"EXECUTION_INTERRUPTED",PaymentStatus.FAILED,stages);
                    }
                    p=repo.payment(id);
                }
                UUID attempt=repo.insertAttempt(p,requestId,"RECONCILE",null,p.payload(),Outcome.RECONCILED,null,properties.instanceId(),List.of(observed("DATABASE_RESULT_CHECKED")));
                return new Result(200,new PaymentResponse(requestId,p,attempt,false,"CONFIRMED",repo.snapshotTime(),null));
            });
        } catch (ApiException e) { throw e; }
        catch (RuntimeException unknown) {
            if (lockUnavailable(unknown)) return observeBusy(id,requestId);
            log.warn("reconcile unavailable requestId={} exceptionType={} causeType={}",requestId,unknown.getClass().getName(),
                    unknown.getCause()==null?"none":unknown.getCause().getClass().getName());
            return unconfirmed(requestId,null,null);
        }
    }
    static boolean lockUnavailable(Throwable error) {
        // PostgreSQL NOWAIT는 55P03이다. Spring의 예외 하위 분류만으로 판단하지 않는다.
        for (Throwable cause=error;cause!=null;cause=cause.getCause()) {
            if (cause instanceof java.sql.SQLException sql && "55P03".equals(sql.getSQLState())) return true;
        }
        return false;
    }
    Result observeBusy(UUID id,UUID requestId) {
        // 실패한 트랜잭션을 먼저 끝낸 뒤 새 트랜잭션에서 실제 관측을 기록한다.
        try {
            return tx.write(() -> {
                tx.sharedLock(); Payment p=repo.payment(id);
                UUID attempt=repo.insertAttempt(p,requestId,"RECONCILE",null,p.payload(),Outcome.IN_PROGRESS,null,properties.instanceId(),List.of(observed("PAYMENT_LOCK_BUSY")));
                return new Result(202,new PaymentResponse(requestId,p,attempt,false,"PENDING",repo.snapshotTime(),null));
            });
        } catch (RuntimeException unknown) {
            log.warn("reconcile observation unavailable requestId={} exceptionType={}",requestId,unknown.getClass().getName());
            return unconfirmed(requestId,null,null);
        }
    }
    public ResetResult reset() {
        return tx.write(() -> {
            tx.exclusiveLock();
            String database=repo.jdbc().queryForObject("SELECT current_database()",String.class);
            if (properties.testDatabaseName()==null || properties.testDatabaseName().isBlank()
                    || !properties.testDatabaseName().equals(database))
                throw new ApiException(403,"TEST_OPERATION_DISABLED","초기화 대상 전용 DB가 명시적으로 지정되지 않았다.","NONE");
            if (repo.count("SELECT count(*) FROM payments WHERE status='PROCESSING'")>0
                    || repo.count("SELECT count(*) FROM payment_attempts WHERE finished_at IS NULL")>0)
                throw new ApiException(409,"RESET_BLOCKED","미완료 결제나 시도의 결과를 먼저 확인해야 한다.","NONE");
            repo.jdbc().update("DELETE FROM payment_attempts");
            repo.jdbc().update("DELETE FROM transfers");
            repo.jdbc().update("DELETE FROM payments");
            repo.jdbc().update("DELETE FROM wallets");
            repo.jdbc().update("INSERT INTO wallets(id,role,label,initial_balance,balance) VALUES (?,'BUYER','구매자',100000,100000),(?,'MERCHANT','가맹점',0,0)",UUID.randomUUID(),UUID.randomUUID());
            return new ResetResult(repo.wallets(),100000,repo.snapshotTime());
        });
    }
}
