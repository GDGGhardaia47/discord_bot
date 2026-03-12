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
    roles: list[str] = field(default_factory=list)
    joined_at: datetime | None = None


@dataclass
class MessageRecord:
    """Snapshot of a member's most recent message."""

    member_id: int
    member_name: str
    content: str
    channel_name: str
    timestamp: datetime


@dataclass
class ChannelInfo:
    """Snapshot of a guild channel."""

    name: str
    channel_type: str  # Text, Voice, Stage, Forum, Other
    category: str
    position: int


@dataclass
class RoleInfo:
    """Snapshot of a guild role."""

    name: str
    member_count: int
    position: int
