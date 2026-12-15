"""
Telegram Bot API client

API documentation: https://core.telegram.org/bots/api
"""
import re
import requests
from typing import Optional
from io import BytesIO

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from shared.logger import get_logger
from shared.database import get_sync_session
from shared.models import TelegramConfig

logger = get_logger("notifications-telegram.client")

# Telegram API URLs embed the bot token as /bot<token>/. requests puts the
# full URL in HTTPError, which would leak the token into logs and the
# notification_logs table. Mask it before any error string is built.
_TOKEN_IN_URL = re.compile(r"/bot[0-9]+:[A-Za-z0-9_-]+")


def _mask(text: str) -> str:
    return _TOKEN_IN_URL.sub("/bot<redacted>", text)


# One connection to Telegram for every call, kept open between calls. A new
# connection per call was refused about 1 time in 40 ("Connection reset by
# peer", measured on lab on 11 Dec 2026: 9 of 360 new connections, 0 of 360
# on a connection kept open), and the worker polls 360 times an hour. Shared
# by every client object, because the polling loop makes a new one each
# round. A connection that is gone is replaced on the next call.
#
# A call that fails on the connection is tried again twice. That covers the
# polling (a GET, harmless to repeat). A message (a POST) is only tried again
# when no connection could be made, so it is never sent twice.
_session = requests.Session()
_session.mount(
    "https://",
    HTTPAdapter(max_retries=Retry(total=2, connect=2, read=2, status=0, backoff_factor=0.5)),
)


# Telegram refuses a message with a longer text.
CAPTION_LIMIT = 1024  # the text under a photo
MESSAGE_LIMIT = 4096


def _cut(text: str, limit: int) -> str:
    """Cut a text that is too long after its last whole line, and end with "…".

    After a whole line, because half a line can hold half of a *bold* word,
    and Telegram refuses that too. An alert starts with what happened and how
    often, and its button opens the app, where the rest is.
    """
    if len(text) <= limit:
        return text
    return text[:limit - 2].rpartition("\n")[0].rstrip() + "\n…"


class TelegramNotConfiguredError(Exception):
    """Raised when Telegram bot is not configured"""
    pass


class TelegramClient:
    """
    Wrapper for Telegram Bot API

    Handles sending messages and polling for updates (for /start command).
    """

    def __init__(self):
        """Initialize Telegram client"""
        bot_token, bot_username, is_configured = self._get_config()
        if not is_configured:
            raise TelegramNotConfiguredError(
                "Telegram bot not configured. Configure in admin settings."
            )

        self.bot_token = bot_token
        self.bot_username = bot_username
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"

    def _get_config(self) -> tuple[Optional[str], Optional[str], bool]:
        """Get bot configuration from database"""
        with get_sync_session() as session:
            config = session.query(TelegramConfig).first()
            if not config:
                return None, None, False
            # Eagerly access attributes while in session
            return config.bot_token, config.bot_username, config.is_configured

    def send_message(
        self,
        chat_id: str,
        text: str,
        photo_bytes: Optional[bytes] = None,
        reply_markup: Optional[dict] = None
    ) -> None:
        """
        Send message with optional photo attachment and inline keyboard

        Args:
            chat_id: Telegram chat ID (numeric string)
            text: Message text (supports Markdown), cut when it is too long
            photo_bytes: Optional image bytes
            reply_markup: Optional inline keyboard markup

        Raises:
            requests.HTTPError: If API call fails
        """
        if photo_bytes:
            # Send photo with caption
            url = f"{self.base_url}/sendPhoto"
            files = {'photo': BytesIO(photo_bytes)}
            data = {
                'chat_id': chat_id,
                'caption': _cut(text, CAPTION_LIMIT),
                'parse_mode': 'Markdown'
            }
            if reply_markup:
                import json
                data['reply_markup'] = json.dumps(reply_markup)
            response = _session.post(url, data=data, files=files, timeout=30)
        else:
            # Send text only
            url = f"{self.base_url}/sendMessage"
            data = {
                'chat_id': chat_id,
                'text': _cut(text, MESSAGE_LIMIT),
                'parse_mode': 'Markdown'
            }
            if reply_markup:
                data['reply_markup'] = reply_markup
            response = _session.post(url, json=data, timeout=30)

        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            # Re-raise without the token in the URL so callers (worker.py,
            # notification_logs) never persist the secret
            raise requests.HTTPError(_mask(str(exc)), response=exc.response) from None

        logger.info(
            "Telegram message sent",
            chat_id=chat_id[:5] + "***" if len(chat_id) > 5 else chat_id,
            has_photo=photo_bytes is not None
        )

    def check_health(self) -> bool:
        """
        Check if bot token is valid

        Returns:
            True if bot is accessible, False otherwise
        """
        try:
            url = f"{self.base_url}/getMe"
            response = _session.get(url, timeout=5)
            response.raise_for_status()
            return True
        except Exception as e:
            logger.error("Telegram health check failed", error=_mask(str(e)))
            return False

    def get_updates(self, offset: Optional[int] = None, timeout: int = 30) -> list:
        """
        Get updates from Telegram (long polling)

        Args:
            offset: Offset for getting new updates
            timeout: Long polling timeout in seconds

        Returns:
            List of update objects
        """
        url = f"{self.base_url}/getUpdates"
        params = {
            'timeout': timeout,
            'allowed_updates': ['message']
        }

        if offset is not None:
            params['offset'] = offset

        try:
            response = _session.get(url, params=params, timeout=timeout + 5)
            response.raise_for_status()
            data = response.json()

            if data.get('ok'):
                return data.get('result', [])
            else:
                logger.error("getUpdates failed", error=data.get('description'))
                return []

        except Exception as e:
            logger.error("Failed to get updates", error=_mask(str(e)))
            return []

    def send_reply(self, chat_id: str, text: str) -> None:
        """
        Send a simple text reply (used for bot commands)

        Args:
            chat_id: Chat ID to reply to
            text: Reply text
        """
        url = f"{self.base_url}/sendMessage"
        data = {
            'chat_id': chat_id,
            'text': text
        }

        try:
            response = _session.post(url, json=data, timeout=10)
            response.raise_for_status()
            logger.info("Bot reply sent", chat_id=chat_id[:5] + "***")
        except Exception as e:
            logger.error("Failed to send reply", error=_mask(str(e)))
