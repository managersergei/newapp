# 3 клика до запуска

Весь остальной код я сам положил. От тебя нужны ровно 3 токена — каждый получается в 1-2 клика. После того как дашь их в .env.local, я сам создам VPS, задеплоюсь, подниму домен и webhook. **Общее время твоих действий: ~4 минуты.**

---

## Клик 1 — Timeweb Cloud API token

Чтобы я сам создал тебе VPS скриптом (а не ты вручную в UI).

1. Открой: **https://timeweb.cloud/my/api-keys**
2. Жми **«Создать токен»** (кнопка справа сверху)
3. Название: `velvetpulse-deploy` · срок: без ограничения
4. Жми **«Сохранить»**
5. Скопируй токен (он покажется один раз)

**Куда вставить**: открой `/home/user/newapp/.env.local` → дописывай строкой:
```
TIMEWEB_API_TOKEN=<твой_токен>
```

---

## Клик 2 — Cloudflare API token (для DNS)

Чтобы я поднял subdomain `velvet.lunaday.online` без твоих действий в Cloudflare UI.

1. Открой: **https://dash.cloudflare.com/profile/api-tokens**
2. Жми **«Create Token»**
3. Выбери **шаблон «Edit zone DNS»**
4. В поле **Zone Resources** выбери **Specific zone → lunaday.online**
5. Жми **«Continue to summary»** → **«Create Token»**
6. Скопируй токен

Параллельно нужен **Zone ID** домена `lunaday.online`:
- На левой панели Cloudflare → клик на `lunaday.online`
- Справа внизу «API» — там строка **Zone ID** (32-символьный hex)

**Куда вставить в `.env.local`**:
```
CLOUDFLARE_API_TOKEN=<твой_токен>
CLOUDFLARE_ZONE_ID=<32_hex>
```

---

## Клик 3 — GitHub PAT для нового аккаунта `kuzyastreletc`

Чтобы я мигрировал код с `managersergei/newapp` на твой новый `kuzyastreletc/velvetpulse`.

1. Выйди из GitHub под managersergei и залогинься под своим новым акком (`kuzyastreletc`) в этом же браузере
2. Открой: **https://github.com/settings/tokens?type=beta**
3. Жми **«Generate new token»** → **«Fine-grained personal access token»**
4. Имя: `velvetpulse-migration` · срок: 90 days · владелец токена: `kuzyastreletc`
5. **Repository access**: `All repositories`
6. **Permissions → Repository permissions**:
   - **Administration**: Read and write (нужно чтобы создать репу)
   - **Contents**: Read and write
   - **Metadata**: Read-only (ставится автоматом)
   - **Pull requests**: Read and write
   - **Workflows**: Read and write
7. **«Generate token»** → скопируй токен (начинается с `github_pat_`)

**Куда вставить в `.env.local`**:
```
GITHUB_NEW_ACC_PAT=<github_pat_...>
GITHUB_NEW_ACC_OWNER=kuzyastreletc
```

---

## Что дальше

Когда ты впишешь эти 5 строк в `.env.local` и скажешь «готово» — я автоматом запущу:

```bash
# 1. Создать VPS в Timeweb + получить IP
.venv/bin/python scripts/zero_to_launch.py vps-create
.venv/bin/python scripts/zero_to_launch.py wait-ssh

# 2. Задеплоить docker-compose
.venv/bin/python scripts/zero_to_launch.py deploy

# 3. Поднять subdomain velvet.lunaday.online
.venv/bin/python scripts/zero_to_launch.py dns-setup

# 4. Прицепить webhook бота
.venv/bin/python scripts/zero_to_launch.py bot-webhook

# 5. Миграция на новый GitHub
.venv/bin/python scripts/migrate_to_new_github.py
```

Готово. Бот живёт 24/7 на `https://velvet.lunaday.online`, код на твоём личном GitHub.

Стоимость: **~₽400/мес** за VPS. Домен бесплатно (subdomain).

---

## Что ещё я умею делать сам

| Было нужно от тебя | Теперь я делаю сам |
|---|---|
| Создать VPS вручную в UI Timeweb | `zero_to_launch.py vps-create` через API |
| Настроить DNS в Cloudflare | `zero_to_launch.py dns-setup` через API |
| Запустить docker compose по SSH | `zero_to_launch.py deploy` |
| Прицепить webhook к боту | `zero_to_launch.py bot-webhook` |
| Создать новую репу в GitHub | `migrate_to_new_github.py` (после получения PAT) |
| Купить SIM для верификации TG-акков | `scripts/buy_sim.py` (напишу когда дашь токен OnlineSim) |

Что **физически** не могу делать без тебя:
- Платить (пополнить баланс Timeweb/Cloudflare) — это твоя карта
- Проходить SMS/CAPTCHA при первой регистрации в Telegram/Instagram — на твоём устройстве
- Заходить в браузер под твоими учётными записями (нет OAuth flow у меня)

Всё остальное — только токены.
