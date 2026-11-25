"""Documents and the shares that open them to other users."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Share:
    """Read access for one user or one group. ``expires_at`` None means no expiry."""

    user: str | None = None
    group: str | None = None
    expires_at: datetime | None = None
    revoked: bool = False

    def __post_init__(self):
        if (self.user is None) == (self.group is None):
            raise ValueError("a share names exactly one of user or group")


@dataclass
class Document:
    owner: str
    shares: list[Share] = field(default_factory=list)
