"""Application service — gathers server data and exports human-readable files."""

import csv
from datetime import datetime, timezone
from pathlib import Path

import discord

from domain.models import ChannelInfo, MemberInfo, MessageRecord, RoleInfo

STATISTICS_DIR = Path(__file__).resolve().parent.parent / "statistics"


class StatisticsService:
    """Gathers guild statistics and writes CSV / Markdown reports."""

    def __init__(self) -> None:
        # In-memory store: {guild_id: {member_id: MessageRecord}}
        self._last_messages: dict[int, dict[int, MessageRecord]] = {}
        STATISTICS_DIR.mkdir(exist_ok=True)

    # ── Data gathering (Discord → Domain models) ─────────────────────

    @staticmethod
    def _gather_members(guild: discord.Guild) -> list[MemberInfo]:
        return [
            MemberInfo(
                id=m.id,
                username=str(m),
                display_name=m.display_name,
                is_bot=m.bot,
                roles=[r.name for r in m.roles if r.name != "@everyone"],
                joined_at=m.joined_at,
            )
            for m in sorted(guild.members, key=lambda m: m.display_name.lower())
        ]

    @staticmethod
    def _gather_channels(guild: discord.Guild) -> list[ChannelInfo]:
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
                )
            )
        return sorted(channels, key=lambda c: (c.category, c.position))

    @staticmethod
    def _gather_roles(guild: discord.Guild) -> list[RoleInfo]:
        return [
            RoleInfo(name=r.name, member_count=len(r.members), position=r.position)
            for r in sorted(guild.roles, key=lambda r: r.position, reverse=True)
            if r.name != "@everyone"
        ]

    # ── Message tracking ─────────────────────────────────────────────

    def track_message(self, message: discord.Message) -> None:
        """Record a message as the author's latest and update the CSV."""
        if message.author.bot or message.guild is None:
            return

        guild_id = message.guild.id
        self._last_messages.setdefault(guild_id, {})[message.author.id] = (
            MessageRecord(
                member_id=message.author.id,
                member_name=message.author.display_name,
                content=(
                    message.content[:100]
                    if message.content
                    else "(attachment / embed)"
                ),
                channel_name=message.channel.name,
                timestamp=message.created_at,
            )
        )

        # Auto-save so the CSV always reflects the latest state
        self._write_last_messages_csv(guild_id)

    # ── File export ──────────────────────────────────────────────────

    def export_members(self, guild: discord.Guild) -> Path:
        """Write ``statistics/members.csv`` and return its path."""
        members = self._gather_members(guild)
        filepath = STATISTICS_DIR / "members.csv"

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["#", "Username", "Display Name", "Bot", "Roles", "Joined At"]
            )
            for idx, m in enumerate(members, start=1):
                writer.writerow(
                    [
                        idx,
                        m.username,
                        m.display_name,
                        "Yes" if m.is_bot else "No",
                        " | ".join(m.roles) if m.roles else "None",
                        (
                            m.joined_at.strftime("%Y-%m-%d %H:%M UTC")
                            if m.joined_at
                            else "Unknown"
                        ),
                    ]
                )

        print(f"📄 Exported members list → {filepath}")
        return filepath

    def export_server_structure(self, guild: discord.Guild) -> Path:
        """Write ``statistics/server_structure.md`` and return its path."""
        channels = self._gather_channels(guild)
        roles = self._gather_roles(guild)
        filepath = STATISTICS_DIR / "server_structure.md"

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
            lines.append(f"- {icon} **{ch.name}** ({ch.channel_type})")

        lines += [
            "",
            "---",
            "",
            "## 🎭 Roles",
            "",
            "| Role | Members |",
            "|------|---------|",
        ]
        for r in roles:
            lines.append(f"| {r.name} | {r.member_count} |")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        print(f"📄 Exported server structure → {filepath}")
        return filepath

    def export_all(self, guild: discord.Guild) -> None:
        """Export every statistics file for *guild*."""
        self.export_members(guild)
        self._write_last_messages_csv(guild.id)
        self.export_server_structure(guild)

    # ── Internal helpers ─────────────────────────────────────────────

    def _write_last_messages_csv(self, guild_id: int) -> Path:
        """Write ``statistics/last_messages.csv`` from in-memory data."""
        records = self._last_messages.get(guild_id, {})
        filepath = STATISTICS_DIR / "last_messages.csv"

        sorted_records = sorted(
            records.values(), key=lambda r: r.timestamp, reverse=True
        )

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["Member", "Last Message", "Channel", "Time (UTC)", "Relative"]
            )
            for rec in sorted_records:
                writer.writerow(
                    [
                        rec.member_name,
                        rec.content,
                        f"#{rec.channel_name}",
                        rec.timestamp.strftime("%Y-%m-%d %H:%M UTC"),
                        self._relative_time(rec.timestamp),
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

        days = hours // 24
        return f"{days} day{'s' if days != 1 else ''} ago"
