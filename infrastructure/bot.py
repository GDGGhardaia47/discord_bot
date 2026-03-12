import discord

from application.event_handlers import OnReadyHandler


class DiscordBot:
    """Configures and runs the Discord client."""

    def __init__(self, token: str) -> None:
        self._token = token

        # Intents required for basic guild/channel access
        intents = discord.Intents.default()
        intents.guilds = True
        intents.message_content = True

        self._client = discord.Client(intents=intents)
        self._register_events()

    def _register_events(self) -> None:
        """Wire up Discord events to application-layer handlers."""

        @self._client.event
        async def on_ready() -> None:
            await OnReadyHandler.handle(self._client)

    def run(self) -> None:
        """Start the bot (blocking call)."""
        self._client.run(self._token)
