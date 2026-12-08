"""
Сервер навыка Яндекс.Алисы с Gemini + Serper поиск + Telegram.

Запуск на своём сервере:
    uvicorn server:app --host 0.0.0.0 --port 8000

HTTPS получается автоматически через Caddy или Nginx + certbot (см. DEPLOY.md).
"""

import os
import json
import time
import hashlib
import logging

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("alice-skill")

app = FastAPI(title="Alice + Gemini skill")

SYSTEM_PROMPT = (
    "Ты — Джарвис, голосовой ассистент на базе Gemini. Отвечай по-русски, "
    "коротко (1-3 предложения), по делу, с лёгкой иронией в духе Тони Старка. "
    "Если нужен свежий факт (новости, погода, цены, что вышло вчера/сегодня) — "
    "используй инструмент поиска. Не используй markdown."
)

# ---------- in-memory хранилище сессий (заменяет "Хранилище данных" Яндекса) ----------
_sessions: dict = {}          # session_id -> {"history": [...], "ts": ...}
_SESSION_TTL = 60 * 30        # 30 минут


def _get_session(session_id: str) -> list:
    now = time.time()
    s = _sessions.get(session_id)
    if not s or now - s["ts"] > _SESSION_TTL:
        _sessions[session_id] = {"history": [], "ts": now}
    return _sessions[session_id]["history"]


def _touch(session_id: str, history: list):
    _sessions[session_id] = {"history": history[-20:], "ts": time.time()}


# ---------- Gemini ----------
async def gemini_chat(history: list, user_text: str) -> str:
    """Вызов Gemini REST API с контекстом диалога."""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )
    contents = []
    for h in history:
        role = "user" if h["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": h["text"]}]})
    contents.append({"role": "user", "parts": [{"text": user_text}]})

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 300},
    }
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(url, json=payload)
        r.raise_for_status()
        data = r.json()
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError):
        raise RuntimeError(f"Неожиданный ответ Gemini: {json.dumps(data)[:300]}")


# ---------- Serper поиск ----------
async def web_search(query: str) -> str:
    url = "https://google.serper.dev/search"
    headers = {"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(url, headers=headers, json={"q": query, "gl": "ru", "hl": "ru"})
        r.raise_for_status()
        data = r.json()
    items = data.get("organic", [])[:5]
    if not items:
        return "Ничего не нашлось."
    return "\n".join(f"- {i['title']}: {i.get('snippet', '')}" for i in items)


NEEDS_SEARCH_HINTS = (
    "вчера", "сегодня", "сейчас", "новост", "погод", "курс", "цена",
    "вышел", "выходит", "выйдет", "какой фильм", "кто сейчас",
)


def should_search(text: str) -> bool:
    t = text.lower()
    return any(h in t for h in NEEDS_SEARCH_HINTS) and bool(SERPER_API_KEY)


# ---------- Telegram ----------
async def send_telegram(text: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError("Telegram не настроен")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "Markdown",
        })
        r.raise_for_status()


SEND_HINTS = ("телеграм", "telegram", "пришли мне", "отправь мне")


# ---------- Webhook Алисы ----------
@app.post("/")
@app.post("/api/webhook")
async def webhook(request: Request):
    body = await request.json()
    req = body.get("request", {})
    session = body.get("session", {})
    version = body.get("version", "1.0")

    user_text = req.get("command", "").strip()
    session_id = session.get("session_id") or session.get("dialog_id") or "default"

    log.info("session=%s text=%r", session_id, user_text)

    answer = ""
    try:
        lower = user_text.lower()

        if not user_text:
            answer = "Привет. Задайте вопрос. Могу помочь разобраться в теме или найти актуальную информацию."
        elif "начнем заново" in lower or "забудем" in lower:
            _sessions.pop(session_id, None)
            answer = "Хорошо, начинаем с чистого листа."
        elif any(h in lower for h in SEND_HINTS):
            history = _get_session(session_id)
            context = "\n".join(h["text"] for h in history[-4:])
            prompt = (
                f"Контекст разговора:\n{context}\n\n"
                f"Запрос пользователя: {user_text}\n\n"
                "Сформируй аккуратное текстовое сообщение для Telegram (например, список покупок)."
            )
            msg = await gemini_chat(history, prompt)
            await send_telegram(msg)
            answer = "Готово, отправил в Telegram."
        else:
            history = _get_session(session_id)
            if should_search(user_text):
                log.info("Serper search for: %r", user_text)
                found = await web_search(user_text)
                user_text = f"{user_text}\n\n[Данные из поиска в интернете]\n{found}"
            answer = await gemini_chat(history, user_text)

        # сохраняем контекст
        history = _get_session(session_id)
        history.append({"role": "user", "text": user_text})
        history.append({"role": "assistant", "text": answer})
        _touch(session_id, history)
    except Exception as e:
        log.exception("error")
        answer = "Сейчас не удалось получить ответ. Попробуйте еще раз."

    return JSONResponse({
        "version": version,
        "session": session,
        "response": {
            "text": answer,
            "tts": answer,
            "buttons": [],
            "end_session": False,
        },
        "session_state": {"sid": hashlib.md5(session_id.encode()).hexdigest()},
        "analytics": {},
    })


@app.get("/health")
async def health():
    return {
        "ok": True,
        "gemini": bool(GEMINI_API_KEY),
        "serper": bool(SERPER_API_KEY),
        "telegram": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
    }
