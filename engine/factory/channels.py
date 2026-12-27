"""What a notification channel receives, and how it reports an attempt."""

from dataclasses import dataclass
from typing import Protocol

from factory.store import Store


@dataclass(frozen=True)
class Notification:
    kind: str
    title: str
    body: str
    link: str


@dataclass(frozen=True)
class Outcome:
    sent: int = 0
    failed: int = 0
    expired: int = 0  # destinations that the channel has forgotten


class Channel(Protocol):
    async def send(self, store: Store, item: Notification) -> Outcome:
        """Try each of this channel's destinations. A channel with none returns an empty outcome."""
