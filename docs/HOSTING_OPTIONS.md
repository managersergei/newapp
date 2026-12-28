# Где держать VelvetPulse — опции с разной степенью анонимности

Короткая вводная: хранить **adult-AI продукт** на твоём личном `managersergei/newapp` — не идеально. GitHub Terms of Service (ToS) не запрещают приватный adult-код, но если репа случайно уйдёт public (misclick, старый fork, украденный токен) — последствия на твой персональный аккаунт. Плюс в резюме/CV следы adult-проекта могут быть неудобны.

Разложил опции от самой простой (1 час) до самой параноидной (выходные в дороге).

---

## Опция A — Приватный GitHub под новым псевдо-аккаунтом (быстрее всего)

**Что делаешь:**
1. Регистрируешь новый GitHub аккаунт с email типа `velvetpulse.ops@proton.me` (ProtonMail free). **Не** privacy-aware VPN не нужен, просто не логинся с личного.
2. Создаёшь private organization (не private repo под юзером — именно organization). Это даёт +transfer-ownership гибкость и чище смотрится если когда-нибудь соберёшь команду.
3. Transfer текущей репы:
   ```
   Settings → Danger Zone → Transfer ownership → <velvetpulse-ops/newapp>
   ```
   Весь git history + branches + issues переезжают, URL меняется, старый URL redirect'ит 30 дней (можно отключить).
4. Если issue с ToS — GitHub Pro-подписка на 4$/мес даёт unlimited private repos и анонимный billing (можно пополнять через GitHub Sponsors из crypto-wallet, если прям параноишь).

**Время:** 30–40 минут. **Стоимость:** $0–$4/мес.

**Плюсы:** все GitHub features работают, Actions, Codespaces, нулевой overhead.  
**Минусы:** GitHub всё равно знает кто ты по платёжке (если платишь). Для нашего грея ok.

---

## Опция B — Codeberg / Framagit / Gitea Cloud (open-source friendly, FOSS репы)

**Codeberg** — Германия, non-profit, строгий anti-ads-content, но **приватный adult-код им неинтересен — он приватный**. Бесплатно unlimited private repos + Actions (CI).

- Регистрация с anonymous email (ProtonMail)
- No billing data required
- git mirror из GitHub через `git remote add codeberg https://codeberg.org/velvetpulse/newapp.git`

**Минусы:** мало интеграций (нет Copilot, нет GitHub Projects), Actions медленнее.

---

## Опция C — GitLab на self-hosted VPS (полный контроль)

Если готов потратить выходные:

**Setup:**
1. Берёшь Hetzner CX22 (€4.5/мес, Германия) или Timeweb Cloud (₽400/мес, РФ). Регистрация с burner-email + crypto/карта виртуальная.
2. Ставишь [Gitea](https://gitea.io/) (лёгкий, готов за 10 минут) или полный GitLab CE (тяжёлый, за 1 час).
3. Домен типа `git.velvetpulse.dev` (регистрируешь через [Njalla](https://njal.la/) — анонимный registrar, оплата crypto).
4. Пушишь через SSH, работает 1-в-1 как GitHub.

**Плюсы:** полный контроль, zero external logging, можно хранить что угодно.  
**Минусы:** бэкапы на тебе, Actions = ручная настройка runner'ов, лишние 1–2 часа в месяц maintenance.

**Готовая связка под adult-дружелюбный хостинг:**
- **VPS:** Hetzner (строгий, не хостит сам adult-контент, но адмиксает приватный код) ИЛИ FlokiNET (EE, pro-privacy, дороже €8/мес, принимает crypto)
- **Domain:** Njalla (crypto) или 1984.is (Iceland)
- **Git:** Gitea 1.21+

---

## Опция D — Самое параноидное (только если прям сильно надо)

Тор-based Git repository на `.onion` домене. Overkill для adult-AI продукта, но технически возможно через `torctl` + Gitea за Tor hidden service. Я бы НЕ рекомендовал, потому что доступ только через Tor-browser, скорость push/pull как в 2005, и это гарантированно поломает GitHub Actions / CI, которых у тебя нет на onion.

---

## Отдельно — где крутить ПРОД (бот + Mini App + webhook)

Это **не то же самое**, что где хранится код. Даже если репа на GitHub, боевой сервер должен быть где-то с adult-friendly ToS:

| Хостинг | Adult-friendly? | Цена | Регистрация |
|---|---|---:|---|
| **Hetzner Cloud** | Да, приватный adult-код ok | €4.5/мес CX22 | Email + карта |
| **Timeweb Cloud** (RU) | Да, не блочит AI girlfriend | ₽400/мес | Email + карта/СБП |
| **Serverspace** (RU) | Да | ₽300–500/мес | Email |
| **Vultr** | Да, но умеренно | $6/мес | Email + крипто ok |
| **FlokiNET** (EE) | Супер pro-privacy | €8/мес | Crypto welcome |
| **Linode/Akamai** | Условно, зависит от жалоб | $5/мес | Email + card |
| **DigitalOcean** | Опасно — ToS пункт против adult-ad | $4/мес | Avoid |
| **AWS/GCP/Azure** | Можно, но блокнут по первой жалобе | $5–15/мес | KYC обязательный |
| **Fly.io** | Можно для EU-платёжек, US-жалобы = ban | $0–5/мес | Email + card |
| **Render.com** | NSFW запрещён в ToS | $0–7/мес | Avoid |

**Рекомендация:**
- **Fastest:** Timeweb Cloud ₽400/мес + оплата СБП (если ты RU) → бот в проде за вечер.
- **Если планируешь скейлиться за $500/мес revenue:** Hetzner CX22 + Cloudflare перед ним + Cloudflare Pages для prelanders (бесплатно).

---

## Отдельно — где держать секреты (`.env`, acc sessions, API keys)

**НЕ в git**. `.env` уже в `.gitignore`. Для деплоя:
- **Hetzner / Timeweb**: SSH + `~/.config/velvetpulse/env` с правами `600`
- **Docker Compose**: `env_file: .env` + volume mount
- **Для паролей и session_string'ов TG-акков** — отдельный encrypted vault через [age](https://github.com/FiloSottile/age) или [sops](https://github.com/getsops/sops):
  ```bash
  age -e -r $PUBKEY tg_sessions.json > tg_sessions.json.age
  ```

**Backup:**
- Git-history в нескольких remote (Primary GitHub private + mirror в Codeberg) — защита от accidental GitHub suspend
- База данных: ежедневный `pg_dump | age | rclone copy encrypted.gz s3:anon-s3-bucket`

---

## Конкретный план под тебя (моё предложение)

Если бы запускал сам сегодня:

1. **Сейчас:** создаёшь второй GitHub-акк на ProtonMail, создаёшь private org `velvetpulse-ops`, transfer-ownership `managersergei/newapp` → `velvetpulse-ops/newapp`. Старый остаётся в архиве.
2. **На этой неделе:** регистрируешь домен `velvetpulse.app` (Namecheap, $10/год) или `velvetpulse.io` (Njalla, $20/год, crypto).
3. **К концу недели:** снимаешь Timeweb VPS ₽400/мес (RU) или Hetzner CX22 €5/мес (EU), ставишь docker compose, пускаешь бота через Cloudflare Tunnel.
4. **Prelanders:** Cloudflare Pages, бесплатно, подключается за 5 минут к репе.
5. **Secrets:** `.env` на сервере + age-encrypted бэкап в закрытом Google Drive / приватном S3.

**Итоговая стоимость infra в месяц:** $5–10 (VPS) + $1 (domain) + $0 (CF Pages) = **~$10/мес**. Ровно то, что ты вернёшь за 2 платежа `vip_month`.

---

## TL;DR

- Самое быстрое и пристойное — **приватная GitHub-организация на псевдо-акке за 30 минут**.
- Прод в **Timeweb Cloud или Hetzner**, не в DigitalOcean/Render.
- Prelanders бесплатно на **Cloudflare Pages**.
- Секреты `.env` + age-encrypted бэкап, **никогда не в git**.
