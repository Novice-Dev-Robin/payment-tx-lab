package com.example.paymentlab;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;

@SpringBootApplication
@EnableConfigurationProperties(LabProperties.class)
public class PaymentLabApplication {
    public static void main(String[] args) {
        SpringApplication.run(PaymentLabApplication.class, args);
    }
}
