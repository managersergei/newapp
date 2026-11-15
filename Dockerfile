# Образ хаба SpinNest. Контекст сборки — корень репы.
# Собирает клиент (vite) и запускает сервер (node:http), который отдаёт
# client/dist и обрабатывает /api/*.
FROM node:22-alpine
WORKDIR /srv
COPY . .
RUN cd app/client && (npm ci --no-audit --no-fund 2>/dev/null || npm install) && npm run build
ENV PORT=3000
EXPOSE 3000
WORKDIR /srv/app
CMD ["node", "server/index.js"]
