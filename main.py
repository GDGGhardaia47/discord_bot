from config.settings import Settings
import argparse
import traceback
from datetime import datetime, timezone


def _save_error(kind: str, tb: str) -> None:
    with open("errors.log", "a", encoding="utf-8") as f:
        ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        f.write(f"{ts} - {kind}\n")
        f.write(tb)
        f.write("\n\n")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Run GDG Discord bot")
    parser.add_argument(
        "--no-bot",
        action="store_true",
        help="Do not start the Discord bot; useful for local checks and development.",
    )
    args = parser.parse_args(argv) if argv is not None else parser.parse_args()

    if args.no_bot:
        print("Running in --no-bot mode. Skipping Settings validation and bot startup.")
        return

    startup_allowed = True
    try:
        Settings.validate()
    except Exception:
        tb = traceback.format_exc()
        _save_error("Settings validation failed", tb)
        print("Settings validation failed. See errors.log for details.")
        print("Falling back to --no-bot mode; the bot will not start.")
        startup_allowed = False

    if args.no_bot or not startup_allowed:
        print("Running in --no-bot mode. Skipping Settings validation and bot startup.")
        return

    try:
        try:
            from infrastructure.bot import DiscordBot
        except Exception:
            tb = traceback.format_exc()
            _save_error("Import error: infrastructure.bot", tb)
            print("Missing dependency or import error. See errors.log for details.")
            return

        bot = DiscordBot(token=Settings.DISCORD_TOKEN)
        bot.run()
    except Exception:
        tb = traceback.format_exc()
        _save_error("Bot runtime error", tb)
        print("Error starting bot. See errors.log for details.")


if __name__ == "__main__":
    main()
