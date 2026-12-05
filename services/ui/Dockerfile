# M1 Web UI — build context: services/ui
FROM node:22.12-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY --chown=101:101 docker-entrypoint.sh /docker-entrypoint-ui.sh
USER root
RUN apk upgrade --no-cache && chown -R 101:101 /usr/share/nginx/html
USER 101
EXPOSE 8080
# run through sh: works even when git lost the exec bit (Windows checkout)
ENTRYPOINT ["/bin/sh", "/docker-entrypoint-ui.sh"]
