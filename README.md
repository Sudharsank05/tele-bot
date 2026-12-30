# tele-bot

A personal Telegram chatbot powered by Groq. Needs Python 3.9+ and no packages.

1. Copy `env.example` to `.env` and fill in `TELEGRAM_TOKEN` and `GROQ_API_KEY`.
2. Run `python bot.py` (`python3` on Mac or Linux).
3. Message the bot. It replies with your Telegram ID.
4. Put that ID in `.env` as `MY_TELEGRAM_ID` and restart, so only you can use it.

Send `/reset` to clear its memory. Never commit `.env` or `chat.db`.
