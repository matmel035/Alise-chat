# Деплой на своём сервере (HTTPS через Caddy — самый простой способ)

SSH не даёт HTTPS сам по себе — SSH это доступ к серверу. HTTPS получается так:
домен → reverse-proxy (Caddy/Nginx) → бесплатный сертификат Let's Encrypt.

**Важно:** Яндекс.Диалоги требуют, чтобы webhook был доступен из интернета по
HTTPS на порту 443 с валидным сертификатом. Поэтому нужен публичный IP и домен
(A-запись), указывающий на ваш сервер.

## Вариант A: Caddy (рекомендую, HTTPS автоматически, без настроек)

```bash
# 1. Установить проект
sudo mkdir -p /opt/alice-skill && cd /opt/alice-skill
# скопируйте сюда файлы проекта (git clone или scp)

# 2. Python-окружение
python3 -m venv venv
venv/bin/pip install -r requirements.txt

# 3. Ключи
cp .env.example .env && nano .env   # вписать GEMINI_API_KEY, SERPER_API_KEY...

# 4. Сервис systemd (автозапуск + перезапуск при падении)
sudo cp alice-skill.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now alice-skill
curl http://127.0.0.1:8000/health   # должно быть {"ok":true,...}

# 5. Caddy — сам выдаст и будет продлевать сертификат Let's Encrypt
# /etc/caddy/Caddyfile:
```

```
your-domain.com {
    reverse_proxy 127.0.0.1:8000
}
```

```bash
sudo systemctl reload caddy
```

Webhook для Яндекс.Диалогов: `https://your-domain.com/api/webhook`

## Вариант B: Nginx + certbot

```bash
sudo apt install nginx certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

location-блок:
```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
}
```

## Чек-лист, если Алиса не видит сервер

1. Открыты порты 80 и 443 (фаервол хостинга + `ufw allow 80,443`).
2. Домен указывает на IP сервера (A-запись).
3. `curl https://your-domain.com/health` работает извне.
4. В Яндекс.Диалогах URL именно `https://` (не http).
5. Сертификат валидный (проверить на https://ssl-tools.net).

## Тест webhook без Алисы

```bash
curl -X POST https://your-domain.com/api/webhook \
  -H "Content-Type: application/json" \
  -d '{"version":"1.0","session":{"message_id":1,"session_id":"test","user_id":"test","skill_id":"test"},"request":{"command":"Сколько будет 25 умножить на 4?","original_utterance":"Сколько будет 25 умножить на 4?","type":"SimpleUtterance"}}'
```
