import discord

from application.statistics_service import StatisticsService

# Command prefix
PREFIX = "!"


class CommandHandler:
    """Routes incoming messages to the appropriate statistics handler."""

    def __init__(self, stats_service: StatisticsService) -> None:
        self._stats_service = stats_service

    async def handle(self, message: discord.Message) -> None:
        """Process a single message: track it, then run any command."""
        # Ignore bots and DMs
        if message.author.bot or message.guild is None:
            return

        # Always track the message for last-message stats
        self._stats_service.track_message(message)

        # Only react to commands
        if not message.content.startswith(PREFIX):
            return

        command = message.content[len(PREFIX) :].strip().lower()

        if command == "export":
            # Command to export everything explicitly
            await message.channel.send("⏳ Exporting statistics files...")
            try:
                self._stats_service.export_all(message.guild)
                await message.channel.send("✅ Export complete! Check the `statistics/` folder.")
            except Exception as e:
                await message.channel.send(f"❌ Error exporting files: {e}")

        elif command == "members":
            # Just export members
            self._stats_service.export_members(message.guild)
            await message.channel.send("✅ Exported members sheet to `statistics/members.csv`.")

        elif command in ("serverinfo", "structure"):
            # Just export structure
            self._stats_service.export_server_structure(message.guild)
            await message.channel.send("✅ Exported server structure to `statistics/server_structure.md`.")
