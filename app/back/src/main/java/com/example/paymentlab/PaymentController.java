package com.example.paymentlab;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import static com.example.paymentlab.Models.*;

@RestController
@RequestMapping("/api")
public class PaymentController {
    final PaymentService service; final QueryService queries; final PaymentRepository repo; final Transactions tx; final AdminGuard admin;
    public PaymentController(PaymentService service,QueryService queries,PaymentRepository repo,Transactions tx,AdminGuard admin) {
        this.service=service; this.queries=queries; this.repo=repo; this.tx=tx; this.admin=admin;
    }
    static ResponseEntity<PaymentResponse> response(Result result) {
        var builder=ResponseEntity.status(result.status());
        if (result.status()==202) builder.header("Retry-After","1");
        return builder.body(result.body());
    }
    @PostMapping("/payments")
    public ResponseEntity<PaymentResponse> pay(@RequestHeader(value="Idempotency-Key",required=false) String key,
            @Valid @RequestBody PaymentRequest body,HttpServletRequest request) {
        if (body.faultMode()==FaultMode.AFTER_BUYER_DEBIT) admin.requireTestEnvironment(request);
        return response(service.pay(key,body,RequestContextFilter.requestId(request)));
    }
    @GetMapping("/payments")
    public Page<Payment> list(@RequestParam(defaultValue="20") int limit,@RequestParam(required=false) PaymentStatus status,
                              @RequestParam(required=false) String cursor) {
        limit(limit); return tx.read(()->repo.paymentPage(limit,status,cursor));
    }
    static void limit(int limit) { if (limit<1 || limit>100) throw ApiException.invalid(); }
    @GetMapping("/payments/{id}")
    public ResponseEntity<Detail> detail(@PathVariable UUID id,HttpServletRequest request) {
        return detailResponse(queries.detail(id,null,RequestContextFilter.requestId(request)));
    }
    @GetMapping("/payments/by-key/{key}")
    public ResponseEntity<Detail> byKey(@PathVariable String key,HttpServletRequest request) {
        PaymentService.key(key); return detailResponse(queries.detail(null,key,RequestContextFilter.requestId(request)));
    }
    static ResponseEntity<Detail> detailResponse(Detail detail) { return ResponseEntity.status(detail.error()==null?200:409).body(detail); }
    @GetMapping("/payments/{id}/attempts")
    public Page<Attempt> attempts(@PathVariable UUID id,@RequestParam(defaultValue="20") int limit,
                                  @RequestParam(required=false) String cursor) {
        limit(limit); return tx.read(()->{ repo.payment(id); return repo.attemptPage(id,limit,cursor); });
    }
    @GetMapping("/dashboard") public Dashboard dashboard() { return queries.dashboard(); }
    @GetMapping("/validation") public Validation validation() { return queries.validation(); }
    @PostMapping("/payments/{id}/reconcile")
    public ResponseEntity<PaymentResponse> reconcile(@PathVariable UUID id,@Valid @RequestBody ConfirmRequest body,HttpServletRequest request) {
        admin.require(request);
        if (!"RECONCILE_PAYMENT".equals(body.confirm())) throw ApiException.invalid();
        return response(service.reconcile(id,RequestContextFilter.requestId(request)));
    }
    @PostMapping("/test-data/reset")
    public ResetResult reset(@Valid @RequestBody ConfirmRequest body,HttpServletRequest request) {
        admin.requireTestEnvironment(request);
        if (!"RESET_TEST_DATA".equals(body.confirm())) throw ApiException.invalid();
        return service.reset();
    }
    @GetMapping("/health/live") public Map<String,String> live() { return Map.of("status","UP"); }
    @GetMapping("/health/ready") public Map<String,String> ready() { repo.jdbc().queryForObject("SELECT 1",Integer.class); return Map.of("status","UP"); }
}
