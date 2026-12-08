# Умная Алиса (Джарвис) — навык Яндекс.Алисы на базе Gemini

Сервер навыка: Gemini-ответы с контекстом диалога, поиск через Serper,
отправка списков в Telegram. Рассчитан на запуск **на своём VPS/сервере**
(Vercel не обязателен).

## Структура

```
server.py             # FastAPI-приложение (webhook для Алисы)
requirements.txt      # зависимости
.env.example          # шаблон переменных окружения (ключи)
alice-skill.service   # systemd-юнит для автозапуска
DEPLOY.md             # пошаговая установка на сервер + HTTPS (Caddy/Nginx)
api/webhook.js        # опциональная версия для Vercel (если захотите вернуться)
```

## Быстрый старт (свой сервер)

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env       # вписать GEMINI_API_KEY и SERPER_API_KEY
venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000
curl http://localhost:8000/health
```

Подробная настройка HTTPS и подключение к Яндекс.Диалогам — в [DEPLOY.md](DEPLOY.md).

## Где взять ключи

- **Gemini**: https://aistudio.google.com → Get API key
- **Serper**: https://serper.dev → создайте ключ (бесплатно 2500 запросов)
- **Telegram** (опционально): @BotFather → `/newbot`, chat ID — у @userinfobot

## Функции навыка

- Контекст разговора (in-memory, TTL 30 мин; в ответе также возвращается `session_state`)
- Автопоиск в интернете по свежим вопросам («вчера», «новости», «погода»…)
- «Пришли список покупок в Telegram»
- Сброс контекста: «начнем заново»
