package com.example.paymentlab;

import jakarta.servlet.http.HttpServletRequest;
import java.time.Instant;
import java.util.List;
import org.springframework.dao.DataAccessException;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;
import static com.example.paymentlab.Models.*;

@RestControllerAdvice
public class ApiAdvice {
    ResponseEntity<PaymentResponse> error(HttpServletRequest request,int status,ApiError error,String confirmation) {
        return ResponseEntity.status(status).body(new PaymentResponse(RequestContextFilter.requestId(request),null,null,false,confirmation,Instant.now(),error));
    }
    @ExceptionHandler(ApiException.class)
    ResponseEntity<PaymentResponse> api(ApiException e,HttpServletRequest request) {
        return error(request,e.status,e.error,e.error.code().equals("INVARIANT_VIOLATION")?"REQUIRED":"CONFIRMED");
    }
    @ExceptionHandler(MethodArgumentNotValidException.class)
    ResponseEntity<PaymentResponse> validation(MethodArgumentNotValidException e,HttpServletRequest request) {
        var fields=e.getBindingResult().getFieldErrors().stream().map(f->new FieldError(f.getField(),"INVALID_VALUE")).distinct().toList();
        return error(request,400,new ApiError("INVALID_REQUEST","입력값을 확인해야 한다.",fields,"FIX_INPUT"),"CONFIRMED");
    }
    @ExceptionHandler({HttpMessageNotReadableException.class,MethodArgumentTypeMismatchException.class})
    ResponseEntity<PaymentResponse> malformed(Exception e,HttpServletRequest request) { return api(ApiException.invalid(),request); }
    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    ResponseEntity<PaymentResponse> method(Exception e,HttpServletRequest request) { return error(request,405,ApiException.invalid().error,"CONFIRMED"); }
    @ExceptionHandler(HttpMediaTypeNotSupportedException.class)
    ResponseEntity<PaymentResponse> media(Exception e,HttpServletRequest request) { return error(request,415,ApiException.invalid().error,"CONFIRMED"); }
    @ExceptionHandler(NoResourceFoundException.class)
    ResponseEntity<PaymentResponse> missing(Exception e,HttpServletRequest request) { return error(request,404,QueryService.error("PAYMENT_NOT_FOUND","경로를 찾을 수 없다.","NONE"),"CONFIRMED"); }
    @ExceptionHandler({DataAccessException.class,org.springframework.transaction.TransactionException.class})
    ResponseEntity<PaymentResponse> database(Exception e,HttpServletRequest request) {
        return error(request,503,QueryService.error("RESULT_UNCONFIRMED","DB 결과 확인이 필요하다.","QUERY_SAME_KEY"),"REQUIRED");
    }
    @ExceptionHandler(Exception.class)
    ResponseEntity<PaymentResponse> unknown(Exception e,HttpServletRequest request) {
        return error(request,503,new ApiError("RESULT_UNCONFIRMED","결과 확인이 필요하다.",List.of(),"QUERY_SAME_KEY"),"REQUIRED");
    }
}
