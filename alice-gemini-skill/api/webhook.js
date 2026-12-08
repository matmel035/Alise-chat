// Опционально: серверless-версия для Vercel (Node 18+, без внешних зависимостей)
// Разместите как /api/webhook.js в проекте на Vercel, переменные окружения:
// GEMINI_API_KEY, SERPER_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

const sessions = new Map(); // контекст живёт пока тёплый инстанс (для демо достаточно)

const SYSTEM_PROMPT =
  'Ты — Джарвис, голосовой ассистент на базе Gemini. Отвечай по-русски, коротко (1-3 предложения), по делу, с лёгкой иронией. Не используй markdown.';

async function gemini(history, text, key) {
  const contents = history.map((h) => ({
    role: h.role === 'user' ? 'user' : 'model',
    parts: [{ text: h.text }],
  }));
  contents.push({ role: 'user', parts: [{ text }] });
  const r = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${key}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
        contents,
        generationConfig: { temperature: 0.7, maxOutputTokens: 300 },
      }),
    }
  );
  const data = await r.json();
  return data?.candidates?.[0]?.content?.parts?.[0]?.text?.trim() || '';
}

async function search(query, key) {
  const r = await fetch('https://google.serper.dev/search', {
    method: 'POST',
    headers: { 'X-API-KEY': key, 'Content-Type': 'application/json' },
    body: JSON.stringify({ q: query, gl: 'ru', hl: 'ru' }),
  });
  const d = await r.json();
  return (d.organic || [])
    .slice(0, 5)
    .map((i) => `- ${i.title}: ${i.snippet || ''}`)
    .join('\n');
}

async function sendTelegram(text, token, chatId) {
  await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ chat_id: chatId, text }),
  });
}

export default async function handler(req, res) {
  // GET /api/webhook?health=1 — простая проверка, что сервер жив
  if (req.method === 'GET') {
    return res.status(200).json({ ok: true, gemini: !!process.env.GEMINI_API_KEY });
  }
  try {
    const body = req.body;
    const userText = (body.request?.command || '').trim();
    const sid = body.session?.session_id || 'default';
    const entry = sessions.get(sid) || { history: [], ts: Date.now() };
    if (Date.now() - entry.ts > 30 * 60 * 1000) entry.history = [];
    const history = entry.history;

    let answer;
    const lower = userText.toLowerCase();
    if (!userText) {
      answer = 'Привет. Задайте вопрос. Могу помочь разобраться в теме или найти актуальную информацию.';
    } else if (/телеграм|telegram|пришли мне/.test(lower) && process.env.TELEGRAM_BOT_TOKEN) {
      const msg = await gemini(history, `Контекст:\n${history.slice(-4).map((h) => h.text).join('\n')}\n\nЗапрос: ${userText}\nСформируй сообщение для Telegram.`, process.env.GEMINI_API_KEY);
      await sendTelegram(msg, process.env.TELEGRAM_BOT_TOKEN, process.env.TELEGRAM_CHAT_ID);
      answer = 'Готово, отправил в Telegram.';
    } else {
      let prompt = userText;
      if (/(вчера|сегодня|сейчас|новост|погод|курс|цена|вышел)/.test(lower) && process.env.SERPER_API_KEY) {
        prompt += `\n\n[Данные из поиска]\n${await search(userText, process.env.SERPER_API_KEY)}`;
      }
      answer = await gemini(history, prompt, process.env.GEMINI_API_KEY);
    }

    history.push({ role: 'user', text: userText }, { role: 'assistant', text: answer });
    entry.history = history.slice(-20);
    entry.ts = Date.now();
    sessions.set(sid, entry);

    res.status(200).json({
      version: body.version || '1.0',
      session: body.session,
      response: { text: answer, tts: answer, end_session: false },
    });
  } catch (e) {
    console.error(e);
    res.status(200).json({
      version: req.body?.version || '1.0',
      session: req.body?.session,
      response: { text: 'Сейчас не удалось получить ответ. Попробуйте еще раз.', end_session: false },
    });
  }
}
