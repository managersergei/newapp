# Образ хаба SpinNest. Контекст сборки — папка app/.
# Собирает клиент (vite) и запускает сервер (node:http), который отдаёт
# client/dist и обрабатывает /api/*.
FROM node:22-alpine
WORKDIR /srv/app
COPY . .
RUN cd client && npm ci --no-audit --no-fund 2>/dev/null || (cd client && npm install) \
    && cd client && npm run build
ENV PORT=3000
EXPOSE 3000
# BOT_TOKEN — включает проверку Telegram initData (без него DEV-режим).
# ADMIN_IDS — список Telegram-ID через запятую, кому доступна /api/stats.
CMD ["node", "server/index.js"]
