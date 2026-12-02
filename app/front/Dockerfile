# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS build
WORKDIR /workspace
COPY app/front/package.json app/front/package-lock.json ./
RUN npm ci
COPY app/front/index.html app/front/tsconfig.json app/front/tsconfig.node.json app/front/vite.config.ts ./
COPY app/front/src ./src
COPY app/front/public ./public
# This image is for a VPN-restricted experiment environment, never a public service.
ARG VITE_ENABLE_TEST_ACTIONS=false
ENV VITE_DATA_SOURCE=api VITE_ENABLE_TEST_ACTIONS=${VITE_ENABLE_TEST_ACTIONS}
RUN npm run build

FROM nginx:stable-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
COPY --from=build /workspace/dist /usr/share/nginx/html
COPY config/nginx/default.conf.template /etc/nginx/templates/default.conf.template
ENV NGINX_ENVSUBST_FILTER=^APP_UPSTREAM_
EXPOSE 80

