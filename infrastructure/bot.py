import discord

from application.command_handler import CommandHandler
from application.event_handlers import OnGuildJoinHandler, OnReadyHandler
from application.statistics_service import StatisticsService


class DiscordBot:
    """Configures and runs the Discord client."""

    def __init__(self, token: str) -> None:
        self._token = token

        # Intents required for guild, member, and message access
        intents = discord.Intents.default()
        intents.guilds = True
        intents.members = True          # Privileged: enable in Developer Portal
        intents.message_content = True  # Privileged: enable in Developer Portal

        self._client = discord.Client(intents=intents)

        # Statistics service (keeps state across messages, exports files)
        self._stats_service = StatisticsService()
        self._command_handler = CommandHandler(self._stats_service, self._client)

        self._register_events()

    def _register_events(self) -> None:
        """Wire up Discord events to application-layer handlers."""

        @self._client.event
        async def on_ready() -> None:
            await OnReadyHandler.handle(self._client)

        @self._client.event
        async def on_guild_join(guild: discord.Guild) -> None:
            await OnGuildJoinHandler.handle(guild)

        @self._client.event
        async def on_message(message: discord.Message) -> None:
            await self._command_handler.handle(message)

    def run(self) -> None:
        """Start the bot (blocking call)."""
        self._client.run(self._token)
