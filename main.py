from config.settings import Settings
from infrastructure.bot import DiscordBot


def main() -> None:
    Settings.validate()
    bot = DiscordBot(token=Settings.DISCORD_TOKEN)
    bot.run()


if __name__ == "__main__":
    main()
