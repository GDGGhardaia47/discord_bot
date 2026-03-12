import os
from dotenv import load_dotenv


load_dotenv()


class Settings:
    """Centralized application settings loaded from environment variables."""

    DISCORD_TOKEN: str = os.getenv("DISCORD_TOKEN", "")

    @classmethod
    def validate(cls) -> None:
        """Raise an error if required settings are missing."""
        if not cls.DISCORD_TOKEN or cls.DISCORD_TOKEN == "your_discord_token_here":
            raise ValueError(
                "DISCORD_TOKEN is not set. "
                "Please add your bot token to the .env file."
            )
