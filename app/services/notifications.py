"""Outbound notification helpers.

This project ships without an SMTP server, so a password-reset link is written
to the application log and — when ``EXPOSE_RESET_LINKS`` is on (development and
testing only) — returned so the request can surface it in the UI.

Swap :func:`send_password_reset` for a real transport (SMTP, SES, ...) in
production; nothing else in the codebase needs to change.
"""

import logging

from flask import current_app, url_for

logger = logging.getLogger("place_smart.notifications")


def password_reset_url(raw_token: str) -> str:
    """Absolute URL for the reset page (works inside and outside a request)."""
    return url_for("auth.reset_password", token=raw_token, _external=True)


def send_password_reset(email: str, raw_token: str) -> str | None:
    """Deliver a reset link. Returns the link when it may be shown on screen."""
    link = password_reset_url(raw_token)
    logger.info("Password reset link for %s: %s", email, link)
    if current_app.config.get("EXPOSE_RESET_LINKS"):
        return link
    return None
