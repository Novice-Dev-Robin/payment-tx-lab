package com.example.paymentlab;

import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.springframework.stereotype.Component;

@Component
public class AdminGuard {
    private final LabProperties properties;
    private final QueryService queries;
    public AdminGuard(LabProperties properties,QueryService queries) { this.properties=properties; this.queries=queries; }
    public void requireTestEnvironment(HttpServletRequest request) {
        if (!queries.testEnabled() || properties.adminAddresses()==null
                || !properties.adminAddresses().contains(request.getRemoteAddr()))
            throw new ApiException(403,"TEST_OPERATION_DISABLED","테스트 동작이 허용되지 않았다.","NONE");
    }
    public void require(HttpServletRequest request) {
        requireTestEnvironment(request);
        String supplied=request.getHeader("X-Lab-Admin-Token");
        if (properties.adminToken()==null || properties.adminToken().isBlank()
                || supplied==null || supplied.length()>1024
                || !MessageDigest.isEqual(properties.adminToken().getBytes(StandardCharsets.UTF_8),supplied.getBytes(StandardCharsets.UTF_8)))
            throw new ApiException(403,"TEST_OPERATION_DISABLED","테스트 관리 동작이 허용되지 않았다.","NONE");
    }
}
