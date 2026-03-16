"""Pure domain models — no dependency on Discord or I/O."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class MemberInfo:
    """Snapshot of a guild member."""

    id: int
    username: str
    display_name: str
    is_bot: bool
    created_at: datetime
    roles: list[str] = field(default_factory=list)
    joined_at: datetime | None = None
    premium_since: datetime | None = None
    top_role: str | None = None


@dataclass
class MessageRecord:
    """Snapshot of a member's most recent message."""

    member_id: int
    username: str
    display_name: str
    is_bot: bool
    channel_name: str
    timestamp: datetime
    member_for: str


@dataclass
class ChannelInfo:
    """Snapshot of a guild channel."""

    name: str
    channel_type: str  # Text, Voice, Stage, Forum, Other
    category: str
    position: int
    topic: str | None = None
    nsfw: bool = False
    slowmode_delay: int = 0
    user_limit: int = 0


@dataclass
class RoleInfo:
    """Snapshot of a guild role."""

    name: str
    member_count: int
    position: int
    hex_color: str = "#000000"
    hoist: bool = False
    mentionable: bool = False
    permissions: list[str] = field(default_factory=list)


@dataclass
class ChatMessageRecord:
    """Snapshot of a single chat message for channel export."""

    message_id: int
    author_username: str
    author_display_name: str
    is_bot: bool
    content: str
    timestamp: datetime
    attachments: int = 0
    reactions: str = ""
    reply_to: str | None = None
    message_type: str = "default"
