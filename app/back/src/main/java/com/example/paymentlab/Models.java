package com.example.paymentlab;

import jakarta.validation.constraints.*;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

public final class Models {
    private Models() {}
    public enum FaultMode { NONE, AFTER_BUYER_DEBIT }
    public enum PaymentStatus { PROCESSING, SUCCEEDED, REJECTED, ROLLED_BACK, FAILED }
    public enum Outcome { STARTED, SUCCEEDED, REJECTED, ROLLED_BACK, FAILED, REPLAYED, IN_PROGRESS, KEY_CONFLICT, UNCONFIRMED, RECONCILED }
    public record PaymentRequest(@NotNull UUID buyerWalletId, @NotNull UUID merchantWalletId,
                                 @NotNull @Min(1) @Max(1_000_000_000) Long amount,
                                 @NotNull FaultMode faultMode) {}
    public record ConfirmRequest(@NotNull String confirm) {}
    public record Payment(UUID id, String requestKey, UUID buyerWalletId, UUID merchantWalletId,
                          long amount, FaultMode faultMode, PaymentStatus status, String resultCode,
                          Instant createdAt, Instant completedAt) {
        boolean sameContent(PaymentRequest r) {
            return buyerWalletId.equals(r.buyerWalletId()) && merchantWalletId.equals(r.merchantWalletId())
                    && amount == r.amount() && faultMode == r.faultMode();
        }
        PaymentRequest payload() { return new PaymentRequest(buyerWalletId, merchantWalletId, amount, faultMode); }
    }
    public record Wallet(UUID id, String role, String label, long initialBalance, long balance, Instant createdAt) {}
    public record Transfer(UUID id, UUID paymentId, UUID buyerWalletId, UUID merchantWalletId, long amount,
                           long buyerBalanceBefore, long buyerBalanceAfter, long merchantBalanceBefore,
                           long merchantBalanceAfter, Instant createdAt) {}
    public record Stage(String name, Instant observedAt, String scope) {}
    public record Attempt(UUID id, UUID paymentId, UUID requestId, String kind, PaymentRequest requestPayload,
                          Outcome outcome, String errorCode, PaymentStatus observedPaymentStatus,
                          String instanceId, List<Stage> stages, Instant startedAt, Instant finishedAt) {}
    public record FieldError(String field, String code) {}
    public record ApiError(String code, String message, List<FieldError> fieldErrors, String retryAction) {}
    public record PaymentResponse(UUID requestId, Payment payment, UUID attemptId, boolean replayed,
                                  String confirmation, Instant observedAt, ApiError error) {}
    public record Detail(UUID requestId, Payment payment, Transfer transfer, List<Wallet> wallets,
                         UUID attemptId, boolean replayed, String confirmation, Instant observedAt, ApiError error) {}
    public record Page<T>(List<T> items, String nextCursor) {}
    public record WalletCheck(UUID walletId, long initialBalance, long incoming, long outgoing,
                              long expectedBalance, long actualBalance, long difference) {}
    public record Violation(String code, UUID paymentId, UUID walletId) {}
    public record Validation(boolean valid, long initialTotal, long currentTotal, List<WalletCheck> walletChecks,
                             List<Violation> violations, long pendingPayments, long unfinishedAttempts,
                             Instant checkedAt, String source) {}
    public record AttemptCounts(long total, long paymentRequests, long reconciliations, Map<Outcome, Long> byOutcome) {}
    public record Dashboard(List<Wallet> wallets, Map<PaymentStatus, Long> paymentCounts,
                            AttemptCounts attemptCounts, Validation validation, Instant observedAt,
                            boolean testOperationsEnabled) {}
    public record ResetResult(List<Wallet> wallets, long initialTotal, Instant observedAt) {}
    public record Result(int status, PaymentResponse body) {}
}
