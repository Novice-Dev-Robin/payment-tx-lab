package com.example.paymentlab;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.UUID;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

@Component("labRequestContextFilter")
public class RequestContextFilter extends OncePerRequestFilter {
    private final LabProperties properties;
    public RequestContextFilter(LabProperties properties) { this.properties=properties; }
    static final String ATTRIBUTE = RequestContextFilter.class.getName();
    static UUID requestId(HttpServletRequest request) { return (UUID) request.getAttribute(ATTRIBUTE); }
    @Override
    protected void doFilterInternal(HttpServletRequest request,HttpServletResponse response,FilterChain chain)
            throws ServletException,IOException {
        UUID id=UUID.randomUUID();
        request.setAttribute(ATTRIBUTE,id);
        response.setHeader("X-Request-Id",id.toString());
        response.setHeader("X-App-Instance",properties.instanceId());
        response.setHeader("Cache-Control","no-store");
        chain.doFilter(request,response);
    }
}
