import discord
import asyncio
from datetime import datetime, timedelta, timezone

from application.statistics_service import StatisticsService

# Command prefix
PREFIX = "!"


class CommandHandler:
    """Routes incoming messages to the appropriate statistics handler."""

    def __init__(self, stats_service: StatisticsService, client: discord.Client) -> None:
        self._stats_service = stats_service
        self._client = client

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

        parts = message.content[len(PREFIX) :].strip().split()
        command = parts[0].lower() if parts else ""
        args = parts[1:]
        print(f"📥 Command received: !{command} from {message.author} in {message.guild.name} > #{message.channel.name}")

        if command == "export":
            # Command to export everything explicitly
            await message.channel.send("⏳ Fetching history and exporting statistics files locally...")
            try:
                await self._stats_service.fetch_last_messages_history(message.guild)
                self._stats_service.export_all(message.guild)
                await message.channel.send("✅ Export complete! All files generated in the stats folder.")
            except Exception as e:
                await message.channel.send(f"❌ Error exporting files: {e}")

        elif command == "members":
            # Just export members and bots
            self._stats_service.export_members_and_bots(message.guild)
            await message.channel.send("✅ Exported members and bots sheets locally.")

        elif command in ("serverinfo", "structure"):
            # Just export structure
            self._stats_service.export_server_structure(message.guild)
        elif command == "replace":
            await message.channel.send("What text do you want to search for in channel names?")
            
            def check(m):
                return m.author == message.author and m.channel == message.channel

            try:
                search_msg = await self._client.wait_for('message', timeout=60.0, check=check)
                search_text = search_msg.content

                await message.channel.send(f"What do you want to replace `{search_text}` with?")
                replace_msg = await self._client.wait_for('message', timeout=60.0, check=check)
                replace_text = replace_msg.content
                
            except asyncio.TimeoutError:
                await message.channel.send("❌ You took too long to reply! Replacement cancelled.")
                return
            
            # Start replacement process
            await message.channel.send(f"⏳ Replacing `{search_text}` with `{replace_text}` in all channel names...")
            
            changed_count = 0
            for channel in message.guild.channels:
                if search_text in channel.name:
                    new_name = channel.name.replace(search_text, replace_text)
                    try:
                        await channel.edit(name=new_name)
                        changed_count += 1
                        print(f"🔄 Renamed #{channel.name} to #{new_name}")
                    except discord.Forbidden:
                        print(f"⚠️ Missing permissions to rename #{channel.name}")
                    except discord.HTTPException as e:
                        print(f"⚠️ Failed to rename #{channel.name}: {e}")

            await message.channel.send(f"✅ Finished! Renamed {changed_count} channel(s).")

        elif command == "chat":
            # Export all messages from the last 30 days in this channel
            if not isinstance(message.channel, (discord.TextChannel, discord.VoiceChannel)):
                await message.channel.send("❌ This command only works in text or voice channels.")
                return

            category_name = message.channel.category.name if message.channel.category else "No Category"
            await message.channel.send(
                f"⏳ Fetching messages from the last 30 days in **#{message.channel.name}** "
                f"(category: **{category_name}**)…"
            )
            try:
                filepath = await self._stats_service.export_channel_chat(message.channel)
                # Count rows (subtract 1 for header)
                with open(filepath, "r", encoding="utf-8") as f:
                    msg_count = sum(1 for _ in f) - 1
                await message.channel.send(
                    f"✅ Exported **{msg_count}** messages to `{filepath.name}` "
                    f"(in folder `{filepath.parent.name}/`)."
                )
            except discord.Forbidden:
                await message.channel.send("❌ I don't have permission to read message history in this channel.")
            except Exception as e:
                await message.channel.send(f"❌ Error exporting chat: {e}")

        elif command == "clear":
            # Delete messages from the last N minutes
            if not args:
                await message.channel.send("❌ Usage: `!clear <minutes>` — e.g. `!clear 30`")
                return

            try:
                minutes = int(args[0])
                if minutes <= 0:
                    raise ValueError
            except ValueError:
                await message.channel.send("❌ Please provide a positive number of minutes. E.g. `!clear 30`")
                return

            # Check bot permissions
            if not message.channel.permissions_for(message.guild.me).manage_messages:
                await message.channel.send("❌ I need **Manage Messages** permission to clear messages.")
                return

            cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
            await message.channel.send(
                f"🗑️ Clearing messages from the last **{minutes}** minute(s)…"
            )

            try:
                deleted = await message.channel.purge(
                    after=cutoff,
                    reason=f"!clear {minutes} by {message.author}"
                )
                # Send a temporary confirmation (auto-deletes after 5s)
                confirm = await message.channel.send(
                    f"✅ Deleted **{len(deleted)}** message(s) from the last {minutes} minute(s)."
                )
                await confirm.delete(delay=5)
            except discord.Forbidden:
                await message.channel.send("❌ I don't have permission to delete messages here.")
            except discord.HTTPException as e:
                await message.channel.send(f"❌ Error clearing messages: {e}")
