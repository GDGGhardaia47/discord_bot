import discord
import asyncio
from datetime import datetime, timedelta, timezone

import json
from pathlib import Path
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
        elif command == "map":
            # Generate and save an Obsidian markdown map of channels and role links
            await message.channel.send("⏳ Building Obsidian map files from scratch...")
            try:
                filepath = self._stats_service.save_server_map(message.guild)
                await message.channel.send(
                    f"✅ Obsidian map for **{message.guild.name}** is ready in `/obsidian/{filepath.name}/`."
                )
                print(f"📁 Obsidian map saved to {filepath}")
            except Exception as e:
                await message.channel.send(f"❌ Error generating server map: {e}")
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

        elif command == "chatall":
            # Export all text & voice channels (last 30 days)
            await message.channel.send(
                f"⏳ Exporting **all channels** in **{message.guild.name}** (last 30 days)… This may take a while."
            )
            status_msg = await message.channel.send("Starting…")

            async def _progress(text: str) -> None:
                try:
                    await status_msg.edit(content=text)
                except discord.HTTPException:
                    pass

            try:
                results = await self._stats_service.export_all_channels_chat(
                    message.guild, progress_callback=_progress
                )

                # Build summary
                total_msgs = 0
                total_channels = 0
                lines = []
                for cat, channels_list in results.items():
                    ch_parts = []
                    for ch_name, count in channels_list:
                        if count < 0:
                            ch_parts.append(f"#{ch_name} ⚠️")
                        else:
                            ch_parts.append(f"#{ch_name} ({count})")
                            total_msgs += count
                        total_channels += 1
                    lines.append(f"**{cat}**: {', '.join(ch_parts)}")

                summary = "\n".join(lines)
                await status_msg.edit(
                    content=(
                        f"✅ Exported **{total_channels}** channel(s) — "
                        f"**{total_msgs}** total messages.\n\n{summary}"
                    )
                )
            except Exception as e:
                await message.channel.send(f"❌ Error exporting all channels: {e}")

        elif command == "growth":
            # Show member join trend
            days = 30
            if args:
                try:
                    days = int(args[0])
                    days = max(1, min(days, 365))
                except ValueError:
                    pass

            growth = self._stats_service.get_growth_data(message.guild, days=days)
            total_joins = sum(count for _, count in growth)
            max_count = max((count for _, count in growth), default=1) or 1

            # Build a text-based bar chart
            bar_full = "█"
            bar_empty = "░"
            bar_len = 12

            chart_lines = []
            for date_str, count in growth:
                short_date = date_str[5:]  # "MM-DD"
                filled = round((count / max_count) * bar_len) if max_count else 0
                bar = bar_full * filled + bar_empty * (bar_len - filled)
                chart_lines.append(f"`{short_date}` {bar} **{count}**")

            # Split into chunks if too long (Discord 4096 char embed limit)
            # Show last 15 days in the embed, full data in follow-up if needed
            display_lines = chart_lines[-15:] if len(chart_lines) > 15 else chart_lines

            embed = discord.Embed(
                title=f"📈 Member Growth — Last {days} Day(s)",
                description="\n".join(display_lines),
                color=0x57F287,
            )
            embed.set_footer(text=f"Total new joins: {total_joins} | Total members: {message.guild.member_count}")
            await message.channel.send(embed=embed)

            # If we truncated, send the rest as a follow-up
            if len(chart_lines) > 15:
                remaining = chart_lines[:-15]
                embed2 = discord.Embed(
                    title=f"📈 Earlier Days ({days - 15} → 16 days ago)",
                    description="\n".join(remaining),
                    color=0x57F287,
                )
                await message.channel.send(embed=embed2)

        elif command == "poll":
            # Create a reaction poll
            question = " ".join(args) if args else ""
            if not question:
                await message.channel.send("❌ Usage: `!poll What should we do for the next event?`")
                return

            embed = discord.Embed(
                title="📊 Poll",
                description=question,
                color=0x5865F2,
                timestamp=datetime.now(timezone.utc),
            )
            embed.set_footer(text=f"Asked by {message.author.display_name}", icon_url=message.author.display_avatar.url)

            poll_msg = await message.channel.send(embed=embed)
            await poll_msg.add_reaction("✅")
            await poll_msg.add_reaction("❌")

            # Delete the original command message to keep chat clean
            try:
                await message.delete()
            except discord.HTTPException:
                pass

        elif command == "userinfo":
            # Show detailed info about a user
            # Resolve the target member
            target = None
            if message.mentions:
                target = message.mentions[0]
            elif args:
                # Try to find by name
                search = " ".join(args).lower()
                target = discord.utils.find(
                    lambda m: search in m.display_name.lower() or search in str(m).lower(),
                    message.guild.members,
                )
            else:
                target = message.author

            if target is None:
                await message.channel.send("❌ Could not find that user. Try mentioning them: `!userinfo @user`")
                return

            # Build the embed
            roles = [r.mention for r in target.roles if r.name != "@everyone"]
            roles_str = ", ".join(roles) if roles else "None"

            embed = discord.Embed(
                title=f"👤 {target.display_name}",
                color=target.color if target.color != discord.Color.default() else 0x5865F2,
            )
            embed.set_thumbnail(url=target.display_avatar.url)
            embed.add_field(name="Username", value=str(target), inline=True)
            embed.add_field(name="ID", value=str(target.id), inline=True)
            embed.add_field(name="Bot", value="Yes 🤖" if target.bot else "No", inline=True)

            if target.joined_at:
                member_for = self._stats_service._format_duration(target.joined_at)
                embed.add_field(
                    name="Joined Server",
                    value=f"{target.joined_at.strftime('%Y-%m-%d %H:%M UTC')}\n({member_for})",
                    inline=True,
                )

            account_age = self._stats_service._format_duration(target.created_at)
            embed.add_field(
                name="Account Created",
                value=f"{target.created_at.strftime('%Y-%m-%d %H:%M UTC')}\n({account_age})",
                inline=True,
            )

            embed.add_field(name="Top Role", value=target.top_role.mention if target.top_role and target.top_role.name != "@everyone" else "None", inline=True)
            embed.add_field(name=f"Roles ({len(roles)})", value=roles_str[:1024], inline=False)

            if target.premium_since:
                embed.add_field(name="Boosting Since", value=target.premium_since.strftime("%Y-%m-%d %H:%M UTC"), inline=True)

            embed.set_footer(text=f"Requested by {message.author.display_name}")
            await message.channel.send(embed=embed)

        elif command == "help":
            embed = discord.Embed(
                title="📖 GDG Bot — Command List",
                description="Here are all available commands:",
                color=0x5865F2,
            )

            commands_list = {
                "📊 Statistics": {
                    "!export": "Export all statistics (members, bots, structure, messages)",
                    "!members": "Export members & bots lists to CSV",
                    "!chat": "Export current channel's last 30 days to CSV",
                    "!chatall": "Export **all** channels' last 30 days to CSV",
                    "!growth [days]": "Show member join trend (default: 30 days)",
                },
                "🏗️ Server": {
                    "!serverinfo": "Export server structure (channels & roles)",
                    "!map": "Generate Obsidian markdown trees for channels and role links",
                    "!replace": "Find & replace text in channel names",
                    "!userinfo [@user]": "Show detailed info about a member",
                },
                "🛠️ Moderation": {
                    "!clear <minutes>": "Delete messages from the last N minutes",
                },
                "🎉 Engagement": {
                    "!poll <question>": "Create a quick ✅/❌ reaction poll",
                },
            }

            for category, cmds in commands_list.items():
                value = "\n".join(f"`{cmd}` — {desc}" for cmd, desc in cmds.items())
                embed.add_field(name=category, value=value, inline=False)

            embed.set_footer(text=f"Prefix: {PREFIX} | {message.guild.name}")
            await message.channel.send(embed=embed)
