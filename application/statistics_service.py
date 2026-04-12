"""Application service — gathers server data and exports human-readable files."""

import csv
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import discord

from domain.models import ChannelInfo, ChatMessageRecord, MemberInfo, MessageRecord, RoleInfo

STATISTICS_DIR = Path(__file__).resolve().parent.parent / "statistics"

def _get_guild_dir(guild: discord.Guild) -> Path:
    safe_name = "".join(c for c in guild.name if c.isalnum() or c in (" ", "_", "-")).strip()
    if not safe_name:
        safe_name = str(guild.id)
    guild_dir = STATISTICS_DIR / safe_name
    guild_dir.mkdir(parents=True, exist_ok=True)
    return guild_dir
class StatisticsService:
    """Gathers guild statistics and writes CSV / Markdown reports."""

    def __init__(self) -> None:
        # In-memory store: {guild_id: {member_id: MessageRecord}}
        self._last_messages: dict[int, dict[int, MessageRecord]] = {}
        self._history_fetched: set[int] = set()
        STATISTICS_DIR.mkdir(exist_ok=True)

    # ── Data gathering (Discord → Domain models) ─────────────────────

    @staticmethod
    def _gather_members(guild: discord.Guild) -> list[MemberInfo]:
        print(f"👥 Gathering members data for {guild.name}...")
        return [
            MemberInfo(
                id=m.id,
                username=str(m),
                display_name=m.display_name,
                is_bot=m.bot,
                created_at=m.created_at,
                roles=[r.name for r in m.roles if r.name != "@everyone"],
                joined_at=m.joined_at,
                premium_since=m.premium_since,
                top_role=m.top_role.name if m.top_role else None,
            )
            for m in sorted(guild.members, key=lambda m: m.display_name.lower())
        ]

    @staticmethod
    def _gather_channels(guild: discord.Guild) -> list[ChannelInfo]:
        print(f"📋 Gathering channels data for {guild.name}...")
        channels: list[ChannelInfo] = []
        for ch in guild.channels:
            if isinstance(ch, discord.CategoryChannel):
                continue

            if isinstance(ch, discord.TextChannel):
                ch_type = "Text"
            elif isinstance(ch, discord.VoiceChannel):
                ch_type = "Voice"
            elif isinstance(ch, discord.StageChannel):
                ch_type = "Stage"
            elif isinstance(ch, discord.ForumChannel):
                ch_type = "Forum"
            else:
                ch_type = "Other"

            channels.append(
                ChannelInfo(
                    name=ch.name,
                    channel_type=ch_type,
                    category=ch.category.name if ch.category else "No Category",
                    position=ch.position,
                    topic=getattr(ch, "topic", None),
                    nsfw=getattr(ch, "nsfw", False),
                    slowmode_delay=getattr(ch, "slowmode_delay", 0),
                    user_limit=getattr(ch, "user_limit", 0),
                )
            )
        return sorted(channels, key=lambda c: (c.category, c.position))

    @staticmethod
    def _gather_roles(guild: discord.Guild) -> list[RoleInfo]:
        print(f"🎭 Gathering roles data for {guild.name}...")
        return [
            RoleInfo(
                name=r.name, 
                member_count=len(r.members), 
                position=r.position,
                hex_color=str(r.color),
                hoist=r.hoist,
                mentionable=r.mentionable,
                permissions=[name for name, value in r.permissions if value]
            )
            for r in sorted(guild.roles, key=lambda r: r.position, reverse=True)
            if r.name != "@everyone"
        ]

    # ── Message tracking ─────────────────────────────────────────────

    def track_message(self, message: discord.Message) -> None:
        """Record a message as the author's latest and update the CSV."""
        if message.guild is None:
            return

        print(f"✉️ Tracking message from {message.author} in #{message.channel.name}")

        guild_id = message.guild.id
        joined_at = getattr(message.author, "joined_at", None)
        self._last_messages.setdefault(guild_id, {})[message.author.id] = (
            MessageRecord(
                member_id=message.author.id,
                username=str(message.author),
                display_name=message.author.display_name,
                is_bot=message.author.bot,
                channel_name=message.channel.name,
                timestamp=message.created_at,
                member_for=StatisticsService._format_duration(joined_at)
            )
        )

    async def fetch_last_messages_history(self, guild: discord.Guild) -> None:
        """Scan channel history to find the most recent message for each member."""
        if guild.id in self._history_fetched:
            print(f"⏭️ Skipping history fetch for {guild.name} (already scanned).")
            return
            
        print(f"⏳ Fetching message history for {guild.name} (this might take a moment)...")
        guild_records = self._last_messages.setdefault(guild.id, {})
        
        for ch in guild.text_channels:
            if not ch.permissions_for(guild.me).read_message_history:
                continue
                
            print(f"   🔍 Scanning #{ch.name}...")
            try:
                # Scan up to 1000 messages per channel to populate history realistically
                async for msg in ch.history(limit=1000):
                    existing = guild_records.get(msg.author.id)
                    if not existing or msg.created_at > existing.timestamp:
                        joined_at = getattr(msg.author, "joined_at", None)
                        guild_records[msg.author.id] = MessageRecord(
                            member_id=msg.author.id,
                            username=str(msg.author),
                            display_name=msg.author.display_name,
                            is_bot=msg.author.bot,
                            channel_name=ch.name,
                            timestamp=msg.created_at,
                            member_for=StatisticsService._format_duration(joined_at)
                        )
            except discord.HTTPException:
                pass
                
        self._history_fetched.add(guild.id)
        print(f"✅ Finished scanning history for {guild.name}.")
        # Update the CSV with the populated data
        self._write_last_messages_csv(guild)

    # ── File export ──────────────────────────────────────────────────

    def export_members_and_bots(self, guild: discord.Guild) -> tuple[Path, Path]:
        """Write ``statistics/members.csv`` and ``statistics/bots.csv``."""
        all_members = self._gather_members(guild)
        humans = [m for m in all_members if not m.is_bot]
        bots = [m for m in all_members if m.is_bot]
        
        members_filepath = _get_guild_dir(guild) / "members.csv"
        bots_filepath = _get_guild_dir(guild) / "bots.csv"

        headers = [
            "#",
            "Username",
            "Display Name",
            "Roles",
            "Top Role",
            "Joined At",
            "Member For",
            "Account Created",
            "Account Age",
            "Booster Since",
        ]

        def _write_csv(path: Path, dataset: list[MemberInfo]) -> None:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                for idx, m in enumerate(dataset, start=1):
                    writer.writerow(
                        [
                            idx,
                            m.username,
                            m.display_name,
                            " | ".join(m.roles) if m.roles else "None",
                            m.top_role or "None",
                            m.joined_at.strftime("%Y-%m-%d %H:%M UTC") if m.joined_at else "Unknown",
                            StatisticsService._format_duration(m.joined_at),
                            m.created_at.strftime("%Y-%m-%d %H:%M UTC") if m.created_at else "Unknown",
                            StatisticsService._format_duration(m.created_at),
                            m.premium_since.strftime("%Y-%m-%d %H:%M UTC") if m.premium_since else "Not Boosting",
                        ]
                    )
        
        _write_csv(members_filepath, humans)
        _write_csv(bots_filepath, bots)

        print(f"📄 Exported members list → {members_filepath}")
        print(f"📄 Exported bots list → {bots_filepath}")
        return members_filepath, bots_filepath

    def export_server_structure(self, guild: discord.Guild) -> Path:
        """Write ``statistics/server_structure.md`` and return its path."""
        channels = self._gather_channels(guild)
        roles = self._gather_roles(guild)
        filepath = _get_guild_dir(guild) / "server_structure.md"

        lines: list[str] = [
            f"# 🏗️ Server Structure: {guild.name}",
            "",
            f"> Generated at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            "---",
            "",
            "## 📋 Channels",
            "",
        ]

        icon_map = {
            "Text": "💬",
            "Voice": "🔊",
            "Stage": "🎙️",
            "Forum": "📰",
        }

        current_category: str | None = None
        for ch in channels:
            if ch.category != current_category:
                current_category = ch.category
                lines.append(f"### 📁 {current_category}")
                lines.append("")

            icon = icon_map.get(ch.channel_type, "📢")
            extras = []
            if getattr(ch, "nsfw", False):
                extras.append("🔞 NSFW")
            if getattr(ch, "slowmode_delay", 0) > 0:
                extras.append(f"⏱️ Slowmode: {ch.slowmode_delay}s")
            if getattr(ch, "user_limit", 0) > 0:
                extras.append(f"👥 Limit: {ch.user_limit}")
            
            extras_str = f" [{', '.join(extras)}]" if extras else ""
            lines.append(f"- {icon} **{ch.name}** ({ch.channel_type}){extras_str}")
            if getattr(ch, "topic", None):
                lines.append(f"  > {ch.topic}")

        lines += [
            "",
            "---",
            "",
            "## 🎭 Roles",
            "",
            "| Role | Members | Color | Separated | Mentionable | Key Permissions |",
            "|------|---------|-------|-----------|-------------|-----------------|",
        ]
        for r in roles:
            key_perms = []
            for p in ["administrator", "manage_guild", "manage_roles", "manage_channels", "moderate_members"]:
                if p in getattr(r, "permissions", []):
                    key_perms.append(p.replace("_", " ").title())
            perms_str = ", ".join(key_perms) if key_perms else "Standard"
            hoist_str = "✅" if getattr(r, "hoist", False) else "❌"
            ment_str = "✅" if getattr(r, "mentionable", False) else "❌"
            color_str = f"`{r.hex_color}`" if getattr(r, "hex_color", "#000000") != "#000000" else "Default"
            lines.append(f"| {r.name} | {r.member_count} | {color_str} | {hoist_str} | {ment_str} | {perms_str} |")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        print(f"📄 Exported server structure → {filepath}")
        return filepath

    def get_server_map(self, guild: discord.Guild) -> dict:
        """Generate a structured JSON map of the server hierarchy and permissions."""
        roles = sorted(guild.roles, key=lambda r: r.position, reverse=True)
        everyone_role = guild.default_role
        
        # Group channels by category
        categories_data = []
        uncategorized_data = []
        
        # 1. Process Categories
        category_list = sorted(guild.categories, key=lambda c: c.position)
        for cat in category_list:
            cat_channels = []
            # Get channels in this category, sorted by position
            for ch in sorted(cat.channels, key=lambda c: c.position):
                cat_channels.append({
                    "name": ch.name,
                    "roles_with_access": self._get_roles_with_access(ch, roles, everyone_role)
                })
                
            categories_data.append({
                "name": cat.name,
                "roles_with_access": self._get_roles_with_access(cat, roles, everyone_role),
                "channels": cat_channels
            })
            
        # 2. Process Uncategorized Channels
        for ch in sorted(guild.channels, key=lambda c: c.position):
            if isinstance(ch, discord.CategoryChannel) or ch.category is not None:
                continue
                
            uncategorized_data.append({
                "name": ch.name,
                "roles_with_access": self._get_roles_with_access(ch, roles, everyone_role)
            })
            
        return {
            "server_name": guild.name,
            "last_sync": datetime.now(timezone.utc).isoformat(timespec='seconds').replace("+00:00", "Z"),
            "categories": categories_data,
            "uncategorized": uncategorized_data
        }

    def save_server_map(self, guild: discord.Guild) -> Path:
        """Build an Obsidian markdown tree for the guild and return the server folder path."""
        project_root = Path(__file__).resolve().parent.parent
        obsidian_dir = project_root / "obsidian"
        obsidian_dir.mkdir(exist_ok=True)

        server_folder_name = self._safe_fs_name(guild.name, str(guild.id))
        server_dir = obsidian_dir / server_folder_name

        # Start from a clean folder on every map generation.
        if server_dir.exists():
            shutil.rmtree(server_dir)

        channels_dir = server_dir / "community-channels"
        roles_dir = server_dir / "community-roles"
        channels_dir.mkdir(parents=True, exist_ok=True)
        roles_dir.mkdir(parents=True, exist_ok=True)

        channel_entries = self._write_obsidian_channel_tree(guild, channels_dir)
        self._write_obsidian_role_maps(guild, roles_dir, channel_entries)
        return server_dir

    @staticmethod
    def _safe_fs_name(name: str, fallback: str) -> str:
        """Return a filesystem-safe name while preserving readable Unicode text."""
        cleaned = name.replace("/", "-").replace("\\", "-").replace("\0", "").strip()
        return cleaned or fallback

    @staticmethod
    def _channel_sort_key(channel: discord.abc.GuildChannel) -> tuple[int, int]:
        return (channel.position, channel.id)

    @staticmethod
    def _is_bot_role(role: discord.Role) -> bool:
        """Detect bot-managed or bot-only roles so they can be skipped in role maps."""
        if role.is_default():
            return False

        if role.managed:
            return True

        normalized_name = role.name.casefold().replace("_", " ").replace("-", " ")
        if "bot" in normalized_name:
            return True

        members = getattr(role, "members", [])
        return bool(members) and all(getattr(member, "bot", False) for member in members)

    @staticmethod
    def _is_admin_role(role: discord.Role) -> bool:
        """Treat explicit Admin role and administrator roles as global-access roles."""
        return role.permissions.administrator or role.name.casefold() == "admin"

    def _write_obsidian_channel_tree(
        self, guild: discord.Guild, channels_dir: Path
    ) -> list[dict[str, object]]:
        """Create channel markdown files and return metadata used by role pages."""
        entries: list[dict[str, object]] = []

        categories = sorted(guild.categories, key=lambda c: (c.position, c.id))
        for category in categories:
            safe_category = self._safe_fs_name(category.name, str(category.id))
            category_folder = f"< {safe_category} >"
            category_dir = channels_dir / category_folder
            category_dir.mkdir(parents=True, exist_ok=True)

            for channel in sorted(category.channels, key=self._channel_sort_key):
                if isinstance(channel, discord.CategoryChannel):
                    continue

                channel_stem = self._safe_fs_name(channel.name, str(channel.id))
                (category_dir / f"{channel_stem}.md").write_text("", encoding="utf-8")

                entries.append(
                    {
                        "channel": channel,
                        "category_id": category.id,
                        "category_name": category.name,
                        "link": f"community-channels/{category_folder}/{channel_stem}",
                    }
                )

        uncategorized_channels = [
            channel
            for channel in guild.channels
            if not isinstance(channel, discord.CategoryChannel) and channel.category is None
        ]
        for channel in sorted(uncategorized_channels, key=self._channel_sort_key):
            channel_stem = self._safe_fs_name(channel.name, str(channel.id))
            (channels_dir / f"{channel_stem}.md").write_text("", encoding="utf-8")

            entries.append(
                {
                    "channel": channel,
                    "category_id": None,
                    "category_name": None,
                    "link": f"community-channels/{channel_stem}",
                }
            )

        return entries

    def _write_obsidian_role_maps(
        self,
        guild: discord.Guild,
        roles_dir: Path,
        channel_entries: list[dict[str, object]],
    ) -> None:
        """Create one role markdown file listing linked channels it can access."""
        everyone_role = guild.default_role
        ordered_categories = sorted(guild.categories, key=lambda c: (c.position, c.id))

        roles = sorted(guild.roles, key=lambda r: r.position, reverse=True)
        # Exclude bot-managed roles and the explicit "Admin" / "Administrator" role
        export_roles = [
            role
            for role in roles
            if role.is_default()
            or (not self._is_bot_role(role) and role.name.casefold() not in ("admin", "administrator"))
        ]

        for role in export_roles:
            is_everyone = role.is_default()
            role_title = "everyone" if is_everyone else role.name
            role_filename = "everyone.md" if is_everyone else f"{self._safe_fs_name(role.name, str(role.id))}.md"
            role_path = roles_dir / role_filename

            if self._is_admin_role(role):
                visible_channels = list(channel_entries)
            else:
                visible_channels = [
                    entry
                    for entry in channel_entries
                    if self._has_view_access(entry["channel"], role, everyone_role)
                ]

            lines: list[str] = [f"# {role_title}", ""]

            uncategorized = [
                entry for entry in visible_channels if entry["category_id"] is None
            ]
            for entry in uncategorized:
                lines.append(f"[[{entry['link']}]]")

            if uncategorized:
                lines.append("")

            for category in ordered_categories:
                category_entries = [
                    entry
                    for entry in visible_channels
                    if entry["category_id"] == category.id
                ]
                if not category_entries:
                    continue

                lines.append(f"##### < {category.name} >")
                lines.append("")
                for entry in category_entries:
                    lines.append(f"[[{entry['link']}]]")
                lines.append("")

            if not visible_channels:
                lines.append("_No accessible channels._")

            role_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    def _get_roles_with_access(self, channel: discord.abc.GuildChannel, roles: list[discord.Role], everyone_role: discord.Role) -> list[str]:
        """Calculate which roles have VIEW_CHANNEL permission for a specific channel/category."""
        allowed_role_names = []
        
        for role in roles:
            # Omit explicit Admin/Administrator role from the exported lists
            if role.name and role.name.casefold() in ("admin", "administrator"):
                continue

            if self._has_view_access(channel, role, everyone_role):
                role_name = "@everyone" if role.is_default() else f"@{role.name}"
                allowed_role_names.append(role_name)
                
        return allowed_role_names

    def _has_view_access(self, channel: discord.abc.GuildChannel, role: discord.Role, everyone_role: discord.Role) -> bool:
        """Permission calculation logic for a role in a channel."""
        # Administrator always has access
        if role.permissions.administrator:
            return True
            
        # If checking @everyone, just use base + category + channel overwrites
        if role.is_default():
            can_view = role.permissions.view_channel
            
            # Category overwrites for @everyone
            if hasattr(channel, 'category') and channel.category:
                cat_everyone_ow = channel.category.overwrites_for(everyone_role)
                if cat_everyone_ow.view_channel is True:
                    can_view = True
                elif cat_everyone_ow.view_channel is False:
                    can_view = False
            
            # Channel overwrites for @everyone
            chan_everyone_ow = channel.overwrites_for(everyone_role)
            if chan_everyone_ow.view_channel is True:
                can_view = True
            elif chan_everyone_ow.view_channel is False:
                can_view = False
                
            return can_view

        # For regular roles, check combined context with @everyone
        # Start with base permissions
        can_view = everyone_role.permissions.view_channel or role.permissions.view_channel

        # Category overwrites (only if channel is not a category itself)
        if hasattr(channel, 'category') and channel.category:
            cat_everyone_ow = channel.category.overwrites_for(everyone_role)
            cat_role_ow = channel.category.overwrites_for(role)
            
            if cat_everyone_ow.view_channel is True:
                can_view = True
            elif cat_everyone_ow.view_channel is False:
                can_view = False
                
            if cat_role_ow.view_channel is True:
                can_view = True
            elif cat_role_ow.view_channel is False:
                can_view = False

        # Channel overwrites
        chan_everyone_ow = channel.overwrites_for(everyone_role)
        chan_role_ow = channel.overwrites_for(role)
        
        if chan_everyone_ow.view_channel is True:
            can_view = True
        elif chan_everyone_ow.view_channel is False:
            can_view = False
            
        if chan_role_ow.view_channel is True:
            can_view = True
        elif chan_role_ow.view_channel is False:
            can_view = False
            
        return can_view

    def export_all(self, guild: discord.Guild) -> list[Path]:
        """Export every statistics file for *guild*."""
        p_members, p_bots = self.export_members_and_bots(guild)
        p_messages = self._write_last_messages_csv(guild)
        p_structure = self.export_server_structure(guild)
        return [p_members, p_bots, p_messages, p_structure]

    # ── Channel chat export ───────────────────────────────────────────

    async def export_channel_chat(self, channel: discord.TextChannel | discord.VoiceChannel) -> Path:
        """Fetch all messages from the last 30 days in *channel* and write a CSV.

        The file is stored at:
            statistics/<guild>/<category_name>/<channel_name>.csv
        """
        guild = channel.guild
        category_name = channel.category.name if channel.category else "No Category"

        # Sanitise folder / file names
        safe_category = "".join(
            c for c in category_name if c.isalnum() or c in (" ", "_", "-")
        ).strip() or "No Category"
        safe_channel = "".join(
            c for c in channel.name if c.isalnum() or c in (" ", "_", "-")
        ).strip() or str(channel.id)

        category_dir = _get_guild_dir(guild) / safe_category
        category_dir.mkdir(parents=True, exist_ok=True)
        filepath = category_dir / f"{safe_channel}.csv"

        # Time boundary: 30 days ago
        after_date = datetime.now(timezone.utc) - timedelta(days=30)

        # Collect messages
        records: list[ChatMessageRecord] = []
        async for msg in channel.history(limit=None, after=after_date, oldest_first=True):
            # Build a human-readable reactions string, e.g. "👍 3, ❤️ 1"
            reactions_str = ""
            if msg.reactions:
                parts = [f"{r.emoji} {r.count}" for r in msg.reactions]
                reactions_str = ", ".join(parts)

            # Detect replies
            reply_to = None
            if msg.reference and msg.reference.message_id:
                reply_to = str(msg.reference.message_id)

            records.append(
                ChatMessageRecord(
                    message_id=msg.id,
                    author_username=str(msg.author),
                    author_display_name=msg.author.display_name,
                    is_bot=msg.author.bot,
                    content=msg.content or "",
                    timestamp=msg.created_at,
                    attachments=len(msg.attachments),
                    reactions=reactions_str,
                    reply_to=reply_to,
                    message_type=str(msg.type).replace("MessageType.", ""),
                )
            )

        # Write CSV
        headers = [
            "#",
            "Username",
            "Display Name",
            "Bot",
            "Message",
            "Time (UTC)",
            "Relative",
            "Attachments",
            "Reactions",
            "Reply To (ID)",
            "Type",
            "Message ID",
        ]

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for idx, rec in enumerate(records, start=1):
                writer.writerow(
                    [
                        idx,
                        rec.author_username,
                        rec.author_display_name,
                        "Yes" if rec.is_bot else "No",
                        rec.content,
                        rec.timestamp.strftime("%Y-%m-%d %H:%M:%S UTC"),
                        self._relative_time(rec.timestamp),
                        rec.attachments,
                        rec.reactions,
                        rec.reply_to or "",
                        rec.message_type,
                        rec.message_id,
                    ]
                )

        print(f"📄 Exported {len(records)} messages → {filepath}")
        return filepath

    # ── Export all channels ───────────────────────────────────────────

    async def export_all_channels_chat(
        self, guild: discord.Guild, progress_callback=None
    ) -> dict[str, list[tuple[str, int]]]:
        """Export last 30 days of chat for every text & voice channel.

        Returns a dict mapping category names to lists of (channel_name, message_count).
        *progress_callback* is an optional ``async def(text)`` called with status updates.
        """
        results: dict[str, list[tuple[str, int]]] = {}

        # Gather exportable channels
        channels = []
        for ch in guild.channels:
            if isinstance(ch, (discord.TextChannel, discord.VoiceChannel)):
                if ch.permissions_for(guild.me).read_message_history:
                    channels.append(ch)

        total = len(channels)
        for i, ch in enumerate(channels, start=1):
            cat_name = ch.category.name if ch.category else "No Category"
            if progress_callback:
                await progress_callback(
                    f"📥 [{i}/{total}] Exporting **#{ch.name}** ({cat_name})…"
                )
            try:
                filepath = await self.export_channel_chat(ch)
                # Count rows (minus header)
                with open(filepath, "r", encoding="utf-8") as f:
                    msg_count = sum(1 for _ in f) - 1
                results.setdefault(cat_name, []).append((ch.name, msg_count))
            except Exception as exc:
                print(f"⚠️ Failed to export #{ch.name}: {exc}")
                results.setdefault(cat_name, []).append((ch.name, -1))

        return results

    # ── Growth data ──────────────────────────────────────────────────

    @staticmethod
    def get_growth_data(guild: discord.Guild, days: int = 30) -> list[tuple[str, int]]:
        """Return a list of (date_string, joins_that_day) for the last *days* days."""
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=days)

        # Count joins per day
        join_counts: dict[str, int] = {}
        for member in guild.members:
            if member.joined_at and member.joined_at >= cutoff:
                day_str = member.joined_at.strftime("%Y-%m-%d")
                join_counts[day_str] = join_counts.get(day_str, 0) + 1

        # Build a full list of days (even those with 0 joins)
        result: list[tuple[str, int]] = []
        for offset in range(days, -1, -1):
            day = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
            result.append((day, join_counts.get(day, 0)))

        return result

    # ── Internal helpers ─────────────────────────────────────────────

    def _write_last_messages_csv(self, guild: discord.Guild) -> Path:
        """Write ``statistics/last_messages.csv`` from in-memory data."""
        records = self._last_messages.get(guild.id, {})
        filepath = _get_guild_dir(guild) / "last_messages.csv"

        sorted_records = sorted(
            records.values(), key=lambda r: r.timestamp, reverse=True
        )

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["Username", "Display Name", "Bot", "Channel", "Time (UTC)", "Relative", "Member For"]
            )
            for rec in sorted_records:
                writer.writerow(
                    [
                        rec.username,
                        rec.display_name,
                        "Yes" if getattr(rec, "is_bot", False) else "No",
                        f"#{rec.channel_name}",
                        rec.timestamp.strftime("%Y-%m-%d %H:%M UTC"),
                        self._relative_time(rec.timestamp),
                        rec.member_for
                    ]
                )

        return filepath

    @staticmethod
    def _relative_time(dt: datetime) -> str:
        """Return a human-readable ``X minutes/days ago`` string."""
        total_seconds = int(
            (datetime.now(timezone.utc) - dt).total_seconds()
        )

        if total_seconds < 60:
            return f"{total_seconds} second{'s' if total_seconds != 1 else ''} ago"

        minutes = total_seconds // 60
        if minutes < 60:
            return f"{minutes} minute{'s' if minutes != 1 else ''} ago"

        hours = minutes // 60
        if hours < 24:
            return f"{hours} hour{'s' if hours != 1 else ''} ago"

        return StatisticsService._format_duration(dt)

    @staticmethod
    def _format_duration(dt: datetime | None) -> str:
        """Return a human-readable duration in exactly days, then years/days in parentheses."""
        if not dt:
            return "Unknown"
            
        now = datetime.now(timezone.utc)
        diff = now - dt
        if diff.total_seconds() < 0:
            return "Unknown"
            
        days = diff.days
        years = days // 365
        rem_days = days % 365
        
        paren_parts = []
        if years > 0:
            paren_parts.append(f"{years} year{'s' if years != 1 else ''}")
        if rem_days > 0:
            paren_parts.append(f"{rem_days} day{'s' if rem_days != 1 else ''}")
            
        paren_text = f" ({' and '.join(paren_parts)})" if paren_parts else ""
        
        # Omit parenthesis entirely if it would just repeat the exact same day count
        if years == 0:
            paren_text = ""
            
        return f"{days} day{'s' if days != 1 else ''}{paren_text}"
