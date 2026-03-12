# Discord Bot 🤖

A Discord bot built with Python and **clean architecture**.

## Project Structure

```
discord_bot/
├── main.py                  # Entry point
├── .env                     # Discord token (not committed)
├── .gitignore
├── requirements.txt
├── config/
│   ├── __init__.py
│   └── settings.py          # Environment variable loading & validation
├── domain/
│   └── __init__.py          # Core business logic (future)
├── application/
│   ├── __init__.py
│   └── event_handlers.py    # Use cases / event handlers
└── infrastructure/
    ├── __init__.py
    └── bot.py               # Discord client setup & wiring
```

## Setup

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Add your Discord bot token** to the `.env` file:
   ```env
   DISCORD_TOKEN=your_actual_token_here
   ```

3. **Run the bot:**
   ```bash
   python main.py
   ```

The bot will log in and send **"👋 Hi everyone! I'm online and ready to go!"** in the first available text channel of every server it's in.

## Architecture Layers

| Layer              | Responsibility                                  |
|--------------------|--------------------------------------------------|
| **config**         | Load & validate environment variables            |
| **domain**         | Core business logic (entities, value objects)     |
| **application**    | Use cases and event handlers                     |
| **infrastructure** | External services (Discord client, databases…)   |
