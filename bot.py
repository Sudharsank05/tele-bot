"""Personal Telegram chatbot powered by Groq. Needs only Python 3.9+ (no pip installs).

Run:  python bot.py      Settings are read from a .env file next to this script.
"""
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_env(path):
    """Read KEY=value lines; real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env(HERE / ".env")

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
MY_TELEGRAM_ID = os.environ.get("MY_TELEGRAM_ID", "")
MODEL = os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b"
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT") or (
    "You are my personal assistant on Telegram. Be concise and use plain text, not Markdown."
)
TELEGRAM_URL = os.environ.get("TELEGRAM_URL") or "https://api.telegram.org"
GROQ_URL = os.environ.get("GROQ_URL") or "https://api.groq.com/openai/v1"
HISTORY_MESSAGES = 20  # how many past messages the model sees

db = sqlite3.connect(HERE / "chat.db")
db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, role TEXT, content TEXT)")


def post(url, payload, headers=None, timeout=60):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "personal-telegram-bot/1.0",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def telegram(method, **params):
    return post(f"{TELEGRAM_URL}/bot{TELEGRAM_TOKEN}/{method}", params)["result"]


def send(chat_id, text):
    for i in range(0, len(text), 4000):  # Telegram's limit is 4096 characters
        telegram("sendMessage", chat_id=chat_id, text=text[i:i + 4000])


def ask_groq(text):
    rows = db.execute(
        "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?", (HISTORY_MESSAGES,)
    ).fetchall()
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += [{"role": role, "content": content} for role, content in reversed(rows)]
    messages.append({"role": "user", "content": text})
    result = post(
        f"{GROQ_URL}/chat/completions",
        {"model": MODEL, "messages": messages, "max_completion_tokens": 2048},
        headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
    )
    reply = (result["choices"][0]["message"].get("content") or "").strip()
    if not reply:
        return "The model returned an empty reply. Please try again."
    with db:  # save both sides only after success
        db.executemany(
            "INSERT INTO messages (role, content) VALUES (?, ?)",
            [("user", text), ("assistant", reply)],
        )
    return reply


def groq_error(error):
    if error.code == 401:
        return "Groq rejected the API key. Check GROQ_API_KEY in .env."
    if error.code == 404:
        return f"Groq can't find the model '{MODEL}'. Set GROQ_MODEL in .env."
    if error.code == 429:
        return "Groq's rate limit was reached. Wait a little and try again."
    return f"Groq returned an error (HTTP {error.code}). Please try again."


def handle(message):
    text = message.get("text")
    chat_id = message["chat"]["id"]
    user_id = str(message.get("from", {}).get("id", ""))
    if message["chat"].get("type") != "private":
        return
    if not MY_TELEGRAM_ID:  # first-time setup
        send(chat_id, f"Your Telegram ID is {user_id}. Put it in .env as MY_TELEGRAM_ID, then restart me.")
        return
    if user_id != MY_TELEGRAM_ID:
        return  # ignore strangers
    if not text:
        send(chat_id, "I can only read text messages for now.")
    elif text == "/start":
        send(chat_id, "Hi! Send me a message. Use /reset to clear my memory.")
    elif text == "/reset":
        with db:
            db.execute("DELETE FROM messages")
        send(chat_id, "Memory cleared.")
    else:
        telegram("sendChatAction", chat_id=chat_id, action="typing")
        try:
            reply = ask_groq(text)
        except urllib.error.HTTPError as error:
            reply = groq_error(error)
        except OSError:
            reply = "I couldn't reach Groq. Please try again."
        send(chat_id, reply)


def main():
    missing = [k for k in ("TELEGRAM_TOKEN", "GROQ_API_KEY") if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"Missing in .env: {', '.join(missing)}")
    try:
        me = telegram("getMe")
    except urllib.error.HTTPError as error:
        raise SystemExit(f"Telegram rejected the token (HTTP {error.code}). Check TELEGRAM_TOKEN.")
    except OSError as error:
        raise SystemExit(f"Couldn't reach Telegram: {error}")
    print(f"Running as @{me['username']} with {MODEL}. Press Ctrl+C to stop.", flush=True)

    offset = 0
    while True:
        try:
            updates = telegram("getUpdates", offset=offset, timeout=30, allowed_updates=["message"])
        except urllib.error.HTTPError as error:
            if error.code == 409:
                print("Another program or a webhook is using this bot token. Stop it first.", flush=True)
            else:
                print(f"Telegram error: HTTP {error.code}", flush=True)
            time.sleep(5)
            continue
        except OSError as error:
            print(f"Network problem, retrying: {error}", flush=True)
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                if "message" in update:
                    handle(update["message"])
            except Exception as error:  # one bad message must not stop the bot
                print(f"Couldn't handle a message: {type(error).__name__}: {error}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
