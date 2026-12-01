package com.example.paymentlab;

import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("lab")
public record LabProperties(String instanceId, boolean testOperationsEnabled, String adminToken,
                            List<String> adminAddresses, String testDatabaseName) {
    public LabProperties {
        if (instanceId == null || !instanceId.matches("[A-Za-z0-9_-]{1,32}")) {
            throw new IllegalArgumentException("APP_INSTANCE_ID must contain 1..32 ASCII identifier characters");
        }
    }
}
