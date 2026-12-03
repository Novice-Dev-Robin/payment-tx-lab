package com.example.paymentlab;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.IntFunction;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.Duration;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import static com.example.paymentlab.Models.*;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class PaymentIntegrationTest {
    @DynamicPropertySource
    static void database(DynamicPropertyRegistry r) {
        String url=System.getenv("PAYMENT_TEST_DB_URL");
        String name=System.getenv("PAYMENT_TEST_DB_NAME");
        if (url==null || name==null || !name.matches("payment_lab_test_[a-z0-9_]+") || !url.endsWith("/"+name))
            throw new IllegalStateException("Run scripts/test-postgres.sh or provide a dedicated PAYMENT_TEST_DB_URL and PAYMENT_TEST_DB_NAME");
        String user=Objects.requireNonNull(System.getenv("PAYMENT_TEST_DB_USER"));
        String password=Objects.requireNonNullElse(System.getenv("PAYMENT_TEST_DB_PASSWORD"),"");
        r.add("spring.datasource.url",()->url); r.add("spring.datasource.username",()->user); r.add("spring.datasource.password",()->password);
        r.add("spring.flyway.url",()->url); r.add("spring.flyway.user",()->user); r.add("spring.flyway.password",()->password);
        r.add("lab.test-database-name",()->name); r.add("lab.test-operations-enabled",()->true);
        r.add("lab.admin-token",()->"integration-test-only-token");
    }
    @Autowired PaymentService service;
    @Autowired PaymentRepository repo;
    @Autowired Transactions tx;
    @Autowired QueryService queries;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    UUID buyer,merchant;
    @BeforeEach void reset() {
        // 미확정 기록을 만드는 케이스도 독립시킨다. 전용 DB 이름은 컨텍스트 시작 전에 검사한다.
        tx.write(()-> { tx.exclusiveLock(); repo.jdbc().update("DELETE FROM payment_attempts"); repo.jdbc().update("DELETE FROM transfers"); repo.jdbc().update("DELETE FROM payments"); return null; });
        var result=service.reset();
        buyer=result.wallets().stream().filter(w->w.role().equals("BUYER")).findFirst().orElseThrow().id();
        merchant=result.wallets().stream().filter(w->w.role().equals("MERCHANT")).findFirst().orElseThrow().id();
    }
    PaymentRequest request(long amount,FaultMode fault) { return new PaymentRequest(buyer,merchant,amount,fault); }
    Result pay(String key,long amount,FaultMode fault) { return service.pay(key,request(amount,fault),UUID.randomUUID()); }
    void balances(long buyerBalance,long merchantBalance,long transfers) {
        assertThat(repo.wallet(buyer,false).balance()).isEqualTo(buyerBalance);
        assertThat(repo.wallet(merchant,false).balance()).isEqualTo(merchantBalance);
        assertThat(repo.count("SELECT count(*) FROM transfers")).isEqualTo(transfers);
        // API 집계와 별개로 실제 DB ledger와 성공 건수를 대조한다.
        assertThat(repo.count("SELECT count(*) FROM payments WHERE status='SUCCEEDED'")).isEqualTo(transfers);
        assertThat(repo.count("SELECT count(*) FROM wallets WHERE balance<0")).isZero();
        assertThat(repo.count("SELECT sum(balance) FROM wallets")).isEqualTo(100000);
        assertThat(queries.validation().violations()).isEmpty();
    }
    @Test void normalPaymentCommitsTogether() {
        var result=pay("normal-0001",10000,FaultMode.NONE);
        assertThat(result.status()).isEqualTo(201); assertThat(result.body().payment().status()).isEqualTo(PaymentStatus.SUCCEEDED);
        var transfer=repo.transfer(result.body().payment().id());
        assertThat(transfer.buyerBalanceBefore()).isEqualTo(100000); assertThat(transfer.buyerBalanceAfter()).isEqualTo(90000);
        assertThat(repo.attemptPage(result.body().payment().id(),20,null).items().getFirst().outcome()).isEqualTo(Outcome.SUCCEEDED);
        balances(90000,10000,1);
    }
    @Test void responseMetadataLinksPostToStoredAttemptAndGetHasItsOwnRequestId() throws Exception {
        var response=mvc.perform(post("/api/payments").header("Idempotency-Key","metadata-normal-0001")
                .header("X-Request-Id","untrusted-client-id")
                .contentType("application/json").content(json.writeValueAsString(request(100,FaultMode.NONE))))
                .andExpect(status().isCreated()).andExpect(header().string("X-App-Instance","local-01")).andReturn().getResponse();
        var body=json.readTree(response.getContentAsString());
        String requestId=response.getHeader("X-Request-Id");
        assertThat(requestId).isEqualTo(body.get("requestId").asText()).isNotEqualTo("untrusted-client-id");
        UUID paymentId=UUID.fromString(body.get("payment").get("id").asText());
        var attempt=repo.attemptPage(paymentId,20,null).items().getFirst();
        assertThat(attempt.requestId().toString()).isEqualTo(requestId);
        assertThat(attempt.id().toString()).isEqualTo(body.get("attemptId").asText());
        assertThat(attempt.instanceId()).isEqualTo(response.getHeader("X-App-Instance"));
        var lookup=mvc.perform(get("/api/payments/"+paymentId)).andExpect(status().isOk())
                .andExpect(header().string("X-App-Instance","local-01")).andReturn().getResponse();
        assertThat(lookup.getHeader("X-Request-Id")).isNotEqualTo(requestId);
        assertThat(repo.attemptPage(paymentId,20,null).items()).hasSize(1);
        balances(99900,100,1);
    }
    @Test void insufficientBalanceIsRecordedAfterRollback() {
        var result=pay("reject-0001",100001,FaultMode.NONE);
        assertThat(result.status()).isEqualTo(422); assertThat(result.body().payment().resultCode()).isEqualTo("INSUFFICIENT_BALANCE");
        assertThat(repo.count("SELECT count(*) FROM payment_attempts WHERE outcome='REJECTED'")).isEqualTo(1);
        balances(100000,0,0);
    }
    @Test void faultImmediatelyAfterDebitRollsEverythingBackAndPreservesObservation() {
        var result=pay("rollback-0001",10000,FaultMode.AFTER_BUYER_DEBIT);
        assertThat(result.status()).isEqualTo(409); assertThat(result.body().payment().status()).isEqualTo(PaymentStatus.ROLLED_BACK);
        var attempt=repo.attemptPage(result.body().payment().id(),20,null).items().getFirst();
        assertThat(attempt.outcome()).isEqualTo(Outcome.ROLLED_BACK);
        assertThat(attempt.stages()).extracting(Stage::name).contains("BUYER_DEBIT_EXECUTED","EXECUTION_ROLLBACK_CONFIRMED").doesNotContain("MERCHANT_CREDIT_EXECUTED");
        balances(100000,0,0);
    }
    @Test void confirmedSqlFailureRollsBackBalancesAndPreservesFailedAttempt() {
        repo.jdbc().execute("ALTER TABLE payment_attempts ADD CONSTRAINT integration_failure CHECK (outcome<>'SUCCEEDED')");
        try {
            var result=pay("sql-failure-0001",777,FaultMode.NONE);
            assertThat(result.status()).isEqualTo(503);
            assertThat(result.body().confirmation()).isEqualTo("CONFIRMED");
            assertThat(result.body().payment().status()).isEqualTo(PaymentStatus.FAILED);
            assertThat(result.body().error().code()).isEqualTo("EXECUTION_FAILED");
            var attempt=repo.attemptPage(result.body().payment().id(),20,null).items().getFirst();
            assertThat(attempt.outcome()).isEqualTo(Outcome.FAILED);
            assertThat(attempt.stages()).extracting(Stage::name).contains("BUYER_DEBIT_EXECUTED","MERCHANT_CREDIT_EXECUTED",
                    "TRANSFER_INSERT_EXECUTED","SUCCESS_STATUS_UPDATED","EXECUTION_ROLLBACK_CONFIRMED")
                    .doesNotContain("PAYMENT_AND_TRANSFER_RECORDED");
            balances(100000,0,0);
        } finally {repo.jdbc().execute("ALTER TABLE payment_attempts DROP CONSTRAINT integration_failure");}
    }
    @Test void sameKeyRepeatsExistingResultAndFailedKeyIsNotReexecuted() {
        var first=pay("replay-0001",10000,FaultMode.NONE); var second=pay("replay-0001",10000,FaultMode.NONE);
        assertThat(second.status()).isEqualTo(200); assertThat(second.body().replayed()).isTrue();
        assertThat(second.body().payment().id()).isEqualTo(first.body().payment().id());
        var rejected=pay("replay-reject-0001",100001,FaultMode.NONE); var rejectedReplay=pay("replay-reject-0001",100001,FaultMode.NONE);
        assertThat(rejectedReplay.status()).isEqualTo(200); assertThat(rejectedReplay.body().payment().status()).isEqualTo(PaymentStatus.REJECTED);
        assertThat(rejectedReplay.body().payment().id()).isEqualTo(rejected.body().payment().id());
        balances(90000,10000,1);
    }
    @Test void sameKeyChangedAmountWalletOrFaultConflicts() {
        pay("conflict-0001",10000,FaultMode.NONE);
        var requests=List.of(request(9999,FaultMode.NONE),new PaymentRequest(merchant,buyer,10000L,FaultMode.NONE),
                new PaymentRequest(buyer,buyer,10000L,FaultMode.NONE),new PaymentRequest(buyer,UUID.randomUUID(),10000L,FaultMode.NONE),
                request(10000,FaultMode.AFTER_BUYER_DEBIT));
        for(var r:requests) {
            var result=service.pay("conflict-0001",r,UUID.randomUUID());
            assertThat(result.status()).isEqualTo(409); assertThat(result.body().error().code()).isEqualTo("KEY_CONFLICT");
        }
        assertThat(repo.count("SELECT count(*) FROM payment_attempts WHERE outcome='KEY_CONFLICT'")).isEqualTo(5);
        balances(90000,10000,1);
    }
    List<Result> concurrent(int count,IntFunction<Result> operation) throws Exception {
        try(var pool=Executors.newFixedThreadPool(count)) {
            CountDownLatch ready=new CountDownLatch(count),start=new CountDownLatch(1);
            List<Future<Result>> futures=new ArrayList<>();
            for(int i=0;i<count;i++) { int index=i; futures.add(pool.submit(()-> {ready.countDown(); start.await(); return operation.apply(index);})); }
            assertThat(ready.await(10,TimeUnit.SECONDS)).isTrue(); start.countDown();
            List<Result> results=new ArrayList<>();
            for(var future:futures) results.add(future.get(30,TimeUnit.SECONDS));
            return results;
        }
    }
    @Test void sameKeyTwentyConcurrentRequestsExecuteOnce() throws Exception {
        var results=concurrent(20,i->pay("concurrent-same-0001",10000,FaultMode.NONE));
        assertThat(results).allSatisfy(r->assertThat(r.status()).isIn(200,201,202));
        assertThat(results.stream().map(r->r.body().payment().id()).distinct().count()).isEqualTo(1);
        assertThat(repo.count("SELECT count(*) FROM payments")).isEqualTo(1);
        assertThat(repo.count("SELECT count(*) FROM payment_attempts")).isEqualTo(20);
        balances(90000,10000,1);
    }
    @Test void differentKeysConcurrentPaymentsNeverOverspend() throws Exception {
        var results=concurrent(20,i->pay("concurrent-distinct-"+i,8000,FaultMode.NONE));
        assertThat(results).filteredOn(r->r.status()==201).hasSize(12);
        assertThat(results).filteredOn(r->r.status()==422).hasSize(8);
        assertThat(repo.count("SELECT count(*) FROM payments")).isEqualTo(20);
        balances(4000,96000,12);
    }
    @Test void httpInputValidationAndAdminRestrictions() throws Exception {
        String valid=json.writeValueAsString(request(10000,FaultMode.NONE));
        for(String invalid:List.of(valid.replace("10000","0"),valid.replace("10000","1.5"),valid.replace("10000","\"10000\""),valid.replace("10000","1000000001"),valid.replace("10000","null"),valid.replace("\"NONE\"","\"UNKNOWN\""),valid.replace("}",",\"extra\":1}"),valid.replace(merchant.toString(),buyer.toString()))) {
            mvc.perform(post("/api/payments").header("Idempotency-Key","invalid-0001").contentType("application/json").content(invalid))
                    .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        }
        mvc.perform(post("/api/payments").contentType("application/json").content(valid)).andExpect(status().isBadRequest());
        mvc.perform(post("/api/test-data/reset").with(r->{r.setRemoteAddr("192.0.2.1");return r;}).contentType("application/json").content("{\"confirm\":\"RESET_TEST_DATA\"}"))
                .andExpect(status().isForbidden());
        mvc.perform(post("/api/payments").header("Idempotency-Key","fault-disabled-0001").with(r->{r.setRemoteAddr("192.0.2.1");r.addHeader("X-Forwarded-For","127.0.0.1");return r;}).contentType("application/json").content(valid.replace("NONE","AFTER_BUYER_DEBIT")))
                .andExpect(status().isForbidden());
        mvc.perform(post("/api/payments/"+UUID.randomUUID()+"/reconcile").contentType("application/json").content("{\"confirm\":\"RECONCILE_PAYMENT\"}"))
                .andExpect(status().isForbidden());
        mvc.perform(post("/api/test-data/reset").header("X-Lab-Admin-Token","integration-test-only-token").with(r->{r.setRemoteAddr("192.0.2.1");r.addHeader("X-Forwarded-For","127.0.0.1");return r;}).contentType("application/json").content("{\"confirm\":\"RESET_TEST_DATA\"}"))
                .andExpect(status().isForbidden());
        assertThat(repo.count("SELECT count(*) FROM payments")).isZero();
    }
    @Test void faultInjectionWithoutTokenExecutesAndPreservesRollback() throws Exception {
        String body=json.writeValueAsString(request(10000,FaultMode.AFTER_BUYER_DEBIT));
        var result=mvc.perform(post("/api/payments").header("Idempotency-Key","no-token-rollback-0001")
                        .contentType("application/json").content(body))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("INJECTED_ROLLBACK"))
                .andExpect(jsonPath("$.payment.status").value("ROLLED_BACK"))
                .andExpect(jsonPath("$.confirmation").value("CONFIRMED")).andReturn();
        UUID id=UUID.fromString(json.readTree(result.getResponse().getContentAsString()).get("payment").get("id").asText());
        var attempt=repo.attemptPage(id,20,null).items().getFirst();
        assertThat(attempt.outcome()).isEqualTo(Outcome.ROLLED_BACK);
        assertThat(attempt.stages()).extracting(Stage::name).contains("BUYER_DEBIT_EXECUTED","EXECUTION_ROLLBACK_CONFIRMED");
        mvc.perform(post("/api/payments").header("Idempotency-Key","no-token-rollback-0001")
                        .contentType("application/json").content(body))
                .andExpect(status().isOk()).andExpect(jsonPath("$.replayed").value(true))
                .andExpect(jsonPath("$.payment.status").value("ROLLED_BACK"));
        balances(100000,0,0);
    }
    @Test void httpLifecycleAndPaginationMatchContract() throws Exception {
        var first=mvc.perform(post("/api/payments").header("Idempotency-Key","http-normal-0001").contentType("application/json").content(json.writeValueAsString(request(10000,FaultMode.NONE))));
        first.andExpect(status().isCreated()).andExpect(header().string("Cache-Control","no-store")).andExpect(header().exists("X-Request-Id"))
                .andExpect(jsonPath("$.confirmation").value("CONFIRMED"));
        pay("http-normal-0002",1000,FaultMode.NONE);
        var page=mvc.perform(get("/api/payments?limit=1")).andExpect(status().isOk()).andExpect(jsonPath("$.items.length()").value(1)).andReturn();
        String cursor=json.readTree(page.getResponse().getContentAsString()).get("nextCursor").asText();
        mvc.perform(get("/api/payments").param("limit","1").param("cursor",cursor)).andExpect(status().isOk()).andExpect(jsonPath("$.nextCursor").isEmpty());
        mvc.perform(get("/api/payments/by-key/http-normal-0001")).andExpect(status().isOk()).andExpect(jsonPath("$.transfer.buyerBalanceBefore").value(100000)).andExpect(jsonPath("$.wallets.length()").value(2));
        mvc.perform(get("/api/dashboard")).andExpect(status().isOk()).andExpect(jsonPath("$.paymentCounts.SUCCEEDED").value(2)).andExpect(jsonPath("$.validation.valid").value(true));
        mvc.perform(get("/api/payments?limit=0")).andExpect(status().isBadRequest());
        mvc.perform(get("/api/payments?cursor=invalid")).andExpect(status().isBadRequest());
        mvc.perform(get("/api/payments?status=BAD")).andExpect(status().isBadRequest());
    }
    @Test void registrationInterruptedReconcileTerminatesOwnershipAndResetIsBlocked() throws Exception {
        var r=service.register("interrupted-0001",request(10000,FaultMode.NONE),UUID.randomUUID());
        assertThatThrownBy(service::reset).isInstanceOf(ApiException.class).extracting(e->((ApiException)e).error.code()).isEqualTo("RESET_BLOCKED");
        mvc.perform(post("/api/test-data/reset").contentType("application/json").content("{\"confirm\":\"RESET_TEST_DATA\"}"))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.error.code").value("RESET_BLOCKED"));
        assertThat(repo.count("SELECT count(*) FROM payments WHERE status='PROCESSING'")).isEqualTo(1);
        var result=service.reconcile(r.payment().id(),UUID.randomUUID());
        assertThat(result.body().payment().status()).isEqualTo(PaymentStatus.FAILED);
        assertThat(result.body().payment().resultCode()).isEqualTo("EXECUTION_INTERRUPTED");
        service.execute(r,request(10000,FaultMode.NONE),new ArrayList<>());
        balances(100000,0,0);
        assertThat(queries.dashboard().attemptCounts().reconciliations()).isEqualTo(1);
        assertThat(service.reset().initialTotal()).isEqualTo(100000);
    }
    @Test void resetWithoutTokenClearsCommittedTestDataAndCreatesNewWallets() throws Exception {
        UUID oldPayment=pay("before-reset-0001",10000,FaultMode.NONE).body().payment().id();
        mvc.perform(post("/api/test-data/reset").contentType("application/json").content("{\"confirm\":\"RESET_TEST_DATA\"}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.initialTotal").value(100000))
                .andExpect(jsonPath("$.wallets.length()").value(2));
        assertThat(repo.count("SELECT count(*) FROM payments")).isZero();
        assertThat(repo.count("SELECT count(*) FROM transfers")).isZero();
        assertThat(repo.count("SELECT count(*) FROM payment_attempts")).isZero();
        var wallets=repo.wallets();
        assertThat(wallets).extracting(Wallet::id).doesNotContain(buyer,merchant);
        assertThat(wallets.stream().filter(w->w.role().equals("BUYER")).findFirst().orElseThrow().balance()).isEqualTo(100000);
        assertThat(wallets.stream().filter(w->w.role().equals("MERCHANT")).findFirst().orElseThrow().balance()).isZero();
        assertThat(queries.validation().valid()).isTrue();
        mvc.perform(get("/api/payments/"+oldPayment)).andExpect(status().isNotFound());
    }
    @Test void resetWithoutValidConfirmationPreservesExistingData() throws Exception {
        pay("invalid-reset-confirm-0001",10000,FaultMode.NONE);
        mvc.perform(post("/api/test-data/reset").contentType("application/json").content("{\"confirm\":\"WRONG\"}"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        assertThat(repo.count("SELECT count(*) FROM payments")).isEqualTo(1);
        assertThat(repo.count("SELECT count(*) FROM payment_attempts")).isEqualTo(1);
        balances(90000,10000,1);
    }
    @Test void reconcileReportsBusyWithoutTerminatingActiveExecution() throws Exception {
        var r=service.register("busy-execution-0001",request(10000,FaultMode.NONE),UUID.randomUUID());
        CountDownLatch locked=new CountDownLatch(1),release=new CountDownLatch(1);
        try(var pool=Executors.newSingleThreadExecutor()) {
            Future<?> holding=pool.submit(()->tx.write(()-> {tx.sharedLock();repo.lockPayment(r.payment().id(),false);locked.countDown();try {release.await(10,TimeUnit.SECONDS);} catch(InterruptedException e) {Thread.currentThread().interrupt();throw new IllegalStateException(e);}return null;}));
            assertThat(locked.await(10,TimeUnit.SECONDS)).isTrue();
            try {var result=service.reconcile(r.payment().id(),UUID.randomUUID());assertThat(result.status()).isEqualTo(202);assertThat(result.body().payment().status()).isEqualTo(PaymentStatus.PROCESSING);}
            finally {release.countDown();}
            holding.get(10,TimeUnit.SECONDS);
        }
        service.execute(r,request(10000,FaultMode.NONE),new ArrayList<>());
        balances(90000,10000,1);
    }
    @Test void resetSerializesWithExecutionAndNeverDeletesProcessingRows() throws Exception {
        CountDownLatch locked=new CountDownLatch(1),release=new CountDownLatch(1);
        try(var pool=Executors.newFixedThreadPool(2)) {
            Future<?> registration=pool.submit(()->tx.write(()-> {tx.sharedLock();var payload=request(10000,FaultMode.NONE);UUID token=UUID.randomUUID();UUID id=UUID.randomUUID();repo.insertPayment(id,"reset-race-0001",payload,token);locked.countDown();try {release.await(10,TimeUnit.SECONDS);}catch(InterruptedException e){Thread.currentThread().interrupt();throw new IllegalStateException(e);}return null;}));
            assertThat(locked.await(10,TimeUnit.SECONDS)).isTrue();
            Future<ResetResult> reset=pool.submit(service::reset);
            release.countDown(); registration.get(10,TimeUnit.SECONDS);
            assertThatThrownBy(()->reset.get(10,TimeUnit.SECONDS)).hasCauseInstanceOf(ApiException.class);
        }
        assertThat(repo.count("SELECT count(*) FROM payments WHERE status='PROCESSING'")).isEqualTo(1);
    }
    @Test void validationDetectsDirectDatabaseCorruption() {
        pay("validation-0001",10000,FaultMode.NONE);
        repo.jdbc().update("UPDATE wallets SET balance=balance+1 WHERE id=?",buyer);
        assertThat(queries.validation().valid()).isFalse();
        assertThat(queries.validation().violations()).extracting(Violation::code).contains("WALLET_LEDGER_MISMATCH","TOTAL_BALANCE_MISMATCH");
        assertThatThrownBy(()->pay("validation-blocked-0002",1000,FaultMode.NONE)).isInstanceOf(ApiException.class)
                .extracting(e->((ApiException)e).error.code()).isEqualTo("INVARIANT_VIOLATION");
        assertThat(repo.count("SELECT count(*) FROM payments")).isEqualTo(1);
    }
    void dashboardMatchesIndependentValidation() {
        var dashboard=queries.dashboard();
        var reference=queries.validation();
        assertThat(dashboard.wallets()).isEqualTo(repo.wallets());
        assertThat(dashboard.validation()).usingRecursiveComparison().ignoringFields("checkedAt","violations").isEqualTo(reference);
        assertThat(dashboard.validation().violations()).containsExactlyInAnyOrderElementsOf(reference.violations());
        assertThat(dashboard.validation().checkedAt()).isEqualTo(dashboard.observedAt());
        for (var status:PaymentStatus.values())
            assertThat(dashboard.paymentCounts().get(status)).isEqualTo(repo.count("SELECT count(*) FROM payments WHERE status=?",status.name()));
        for (var outcome:Outcome.values())
            assertThat(dashboard.attemptCounts().byOutcome().get(outcome)).isEqualTo(repo.count("SELECT count(*) FROM payment_attempts WHERE outcome=?",outcome.name()));
        assertThat(dashboard.attemptCounts().total()).isEqualTo(repo.count("SELECT count(*) FROM payment_attempts"));
        assertThat(dashboard.attemptCounts().reconciliations()).isEqualTo(repo.count("SELECT count(*) FROM payment_attempts WHERE kind='RECONCILE'"));
        assertThat(dashboard.attemptCounts().paymentRequests()).isEqualTo(dashboard.attemptCounts().total()-dashboard.attemptCounts().reconciliations());
    }
    @Test void aggregatedDashboardMatchesLedgerForEmptyMixedAndPendingResults() {
        dashboardMatchesIndependentValidation();
        for (int i=0;i<50;i++) pay("dashboard-normal-"+i,1,FaultMode.NONE);
        pay("dashboard-rollback-0001",10,FaultMode.AFTER_BUYER_DEBIT);
        pay("dashboard-rejected-0001",100000,FaultMode.NONE);
        pay("dashboard-normal-0",1,FaultMode.NONE);
        var result=pay("dashboard-reconcile-0001",1,FaultMode.NONE);
        service.reconcile(result.body().payment().id(),UUID.randomUUID());
        service.register("dashboard-pending-0001",request(1,FaultMode.NONE),UUID.randomUUID());
        dashboardMatchesIndependentValidation();
        assertThat(queries.dashboard().validation().pendingPayments()).isEqualTo(1);
    }
    @Test void aggregatedDashboardDetectsBalanceAndPaymentCorruptionWithoutCaching() {
        var payment=pay("dashboard-corruption-0001",100,FaultMode.NONE).body().payment();
        dashboardMatchesIndependentValidation();
        repo.jdbc().update("UPDATE wallets SET balance=balance+1 WHERE id=?",buyer);
        repo.jdbc().update("UPDATE payments SET amount=amount+1 WHERE id=?",payment.id());
        dashboardMatchesIndependentValidation();
        assertThat(queries.dashboard().validation().violations()).extracting(Violation::code)
            .contains("WALLET_LEDGER_MISMATCH","TOTAL_BALANCE_MISMATCH","PAYMENT_TRANSFER_MISMATCH");
    }
    @Test void aggregatedDashboardDetectsMissingResultAndRoleMismatch() {
        pay("dashboard-missing-0001",100,FaultMode.NONE);
        repo.jdbc().update("DELETE FROM payment_attempts");
        repo.jdbc().update("UPDATE wallets SET role='MERCHANT' WHERE id=?",buyer);
        dashboardMatchesIndependentValidation();
        assertThat(queries.dashboard().validation().violations()).extracting(Violation::code)
            .contains("RESULT_RECORD_MISSING","WALLET_ROLE_MISMATCH");
    }
    record Node(Process process,int port) implements AutoCloseable {
        public void close() {
            process.destroy();
            try { if (!process.waitFor(10,TimeUnit.SECONDS)) {process.destroyForcibly();process.waitFor(5,TimeUnit.SECONDS);} }
            catch(InterruptedException e) {process.destroyForcibly();Thread.currentThread().interrupt();}
        }
    }
    Node startNode(String instance) throws Exception {
        int port;
        try(var socket=new ServerSocket(0,1,InetAddress.getLoopbackAddress())) {port=socket.getLocalPort();}
        Path logs=Path.of("build","test-processes"); Files.createDirectories(logs);
        ProcessBuilder builder=new ProcessBuilder(Path.of(System.getProperty("java.home"),"bin","java").toString(),
                "-jar",Objects.requireNonNull(System.getProperty("paymentLab.jar")),"--server.port="+port);
        var env=builder.environment();
        env.put("DB_URL",System.getenv("PAYMENT_TEST_DB_URL"));env.put("DB_USER",System.getenv("PAYMENT_TEST_DB_USER"));
        env.put("DB_PASSWORD",Objects.requireNonNullElse(System.getenv("PAYMENT_TEST_DB_PASSWORD"),""));
        env.put("SPRING_PROFILES_ACTIVE","test");env.put("APP_INSTANCE_ID",instance);env.put("SERVER_ADDRESS","127.0.0.1");
        env.put("LAB_TEST_OPERATIONS_ENABLED","false");env.put("DB_MIGRATION_ENABLED","false");
        env.remove("LAB_ADMIN_TOKEN");
        Node node=new Node(builder.redirectErrorStream(true).redirectOutput(logs.resolve(instance+".log").toFile()).start(),port);
        HttpClient client=HttpClient.newBuilder().connectTimeout(Duration.ofMillis(500)).build();
        long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(30);
        try {
            while (System.nanoTime()<deadline && node.process().isAlive()) {
                try {
                    var response=client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+"/api/health/ready")).timeout(Duration.ofSeconds(1)).build(),HttpResponse.BodyHandlers.discarding());
                    if(response.statusCode()==200) return node;
                } catch(java.io.IOException unavailable) { /* 아직 시작 중이다. */ }
                Thread.sleep(100);
            }
            throw new IllegalStateException("Child JVM did not become ready. See build/test-processes/"+instance+".log");
        } catch(Exception e) {node.close();throw e;}
    }
    @Test void twoIndependentJvmProcessesShareIdempotencyAndRecoverLostHttpResponse() throws Exception {
        try(Node first=startNode("cross-01");Node second=startNode("cross-02")) {
            HttpClient client=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
            String payload=json.writeValueAsString(request(10000,FaultMode.NONE));
            var results=concurrent(20,i->{
                int port=(i%2==0?first:second).port();
                try {
                    var response=client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+"/api/payments"))
                            .timeout(Duration.ofSeconds(15)).header("Content-Type","application/json").header("Idempotency-Key","two-process-same-0001")
                            .POST(HttpRequest.BodyPublishers.ofString(payload)).build(),HttpResponse.BodyHandlers.ofString());
                    var body=json.readValue(response.body(),PaymentResponse.class);
                    assertThat(response.headers().firstValue("X-App-Instance")).contains(i%2==0?"cross-01":"cross-02");
                    assertThat(response.headers().firstValue("X-Request-Id")).contains(body.requestId().toString());
                    var stored=repo.attemptPage(body.payment().id(),100,null).items().stream().filter(a->a.id().equals(body.attemptId())).findFirst().orElseThrow();
                    assertThat(stored.instanceId()).isEqualTo(response.headers().firstValue("X-App-Instance").orElseThrow());
                    assertThat(stored.requestId()).isEqualTo(body.requestId());
                    return new Result(response.statusCode(),body);
                } catch(Exception e) {throw new IllegalStateException(e);}
            });
            assertThat(results).allSatisfy(r->assertThat(r.status()).isIn(200,201,202));
            assertThat(repo.count("SELECT count(*) FROM payments")).isEqualTo(1);
            assertThat(repo.count("SELECT count(*) FROM payment_attempts")).isEqualTo(20);
            assertThat(repo.count("SELECT count(DISTINCT instance_id) FROM payment_attempts")).isEqualTo(2);
            balances(90000,10000,1);
            // 요청 바이트를 모두 전송한 뒤 응답을 읽지 않고 TCP 연결을 닫는다.
            String lostPayload=json.writeValueAsString(request(1000,FaultMode.NONE));
            byte[] bytes=lostPayload.getBytes(StandardCharsets.UTF_8);
            try(Socket socket=new Socket("127.0.0.1",first.port())) {
                String headers="POST /api/payments HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nIdempotency-Key: lost-response-0001\r\nContent-Length: "+bytes.length+"\r\nConnection: close\r\n\r\n";
                socket.getOutputStream().write(headers.getBytes(StandardCharsets.US_ASCII));socket.getOutputStream().write(bytes);socket.getOutputStream().flush();socket.shutdownOutput();
            }
            long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(10);
            while(System.nanoTime()<deadline && repo.byKey("lost-response-0001").filter(p->p.status()==PaymentStatus.SUCCEEDED).isEmpty()) Thread.sleep(50);
            var replay=client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+second.port()+"/api/payments"))
                    .timeout(Duration.ofSeconds(10)).header("Content-Type","application/json").header("Idempotency-Key","lost-response-0001")
                    .POST(HttpRequest.BodyPublishers.ofString(lostPayload)).build(),HttpResponse.BodyHandlers.ofString());
            assertThat(replay.statusCode()).isEqualTo(200);
            assertThat(json.readValue(replay.body(),PaymentResponse.class).replayed()).isTrue();
            balances(89000,11000,2);
            // 테스트 관리 기능을 끈 별도 프로세스에서 오류 주입은 허용되지 않는다.
            var disabled=client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+first.port()+"/api/payments"))
                    .header("Content-Type","application/json").header("Idempotency-Key","disabled-process-0001")
                    .POST(HttpRequest.BodyPublishers.ofString(payload.replace("NONE","AFTER_BUYER_DEBIT"))).build(),HttpResponse.BodyHandlers.ofString());
            assertThat(disabled.statusCode()).isEqualTo(403);
            var disabledReset=client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+first.port()+"/api/test-data/reset"))
                    .header("Content-Type","application/json")
                    .POST(HttpRequest.BodyPublishers.ofString("{\"confirm\":\"RESET_TEST_DATA\"}")).build(),HttpResponse.BodyHandlers.ofString());
            assertThat(disabledReset.statusCode()).isEqualTo(403);
            balances(89000,11000,2);
        }
    }
}
