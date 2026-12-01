package com.example.paymentlab;

import java.util.List;
import static com.example.paymentlab.Models.*;

public class ApiException extends RuntimeException {
    final int status;
    final ApiError error;
    public ApiException(int status, String code, String message, String retry) {
        super(code);
        this.status = status;
        this.error = new ApiError(code, message, List.of(), retry);
    }
    static ApiException invalid() {
        return new ApiException(400, "INVALID_REQUEST", "요청 형식을 확인해야 한다.", "FIX_INPUT");
    }
    static ApiException missingPayment() {
        return new ApiException(404, "PAYMENT_NOT_FOUND", "현재 관측 시점에 결제를 찾을 수 없다.", "QUERY_SAME_KEY");
    }
}
