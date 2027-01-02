"""Text messages with a code (Strategy: the rest of the site knows only `Sender`, so a real provider is one more class here).

So far there is only the stand-in. It sends nothing and costs nothing: the portal's 「用户」 tab shows what it was given.
"""
from abc import ABC, abstractmethod
from collections import deque
import logging

from .access import now

log = logging.getLogger("paiddrive.sms")


class NotSent(Exception):
    """The provider did not take the message."""


def masked(phone) -> str:
    return f"{phone[:3]}****{phone[-4:]}"


class Sender(ABC):
    @abstractmethod
    def send(self, phone, code, purpose):
        """``phone``: 11 digits. NotSent when it failed. Neither the number nor the code may reach a log."""


class StandIn(Sender):
    def __init__(self):
        self.sent = deque(maxlen=20)   # in memory only: a restart forgets them

    def send(self, phone, code, purpose):
        self.sent.append({"phone": phone, "code": code, "purpose": purpose, "at": now()})
        log.info("stand-in, nothing was sent: %s for %s", masked(phone), purpose)
