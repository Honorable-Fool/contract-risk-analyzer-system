"""
mailer.py — Sends the verification and password-reset emails
Contract Risk Analyzer System
backend/mailer.py

send_email() never raises: if the mail server is down or the settings are wrong,
the request that triggered it still finishes (and the problem is logged).
If SMTP is not configured, the email is NOT sent and its text (including the link)
is printed to the backend log instead, so you can test without a mail account.
"""

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage

import config

logger = logging.getLogger(__name__)

APP_NAME = "Contract Risk Analyzer"


def smtp_configured() -> bool:
    return bool(config.SMTP_HOST and config.SMTP_USER and config.SMTP_PASSWORD)


def send_email(to: str, subject: str, text_body: str, html_body: str | None = None) -> bool:
    """Returns True if the mail server accepted the message, else False."""
    if not smtp_configured():
        logger.warning(
            "SMTP is not configured — email NOT sent.\nTo: %s\nSubject: %s\n%s",
            to, subject, text_body,
        )
        return False

    msg = EmailMessage()
    msg["From"] = config.MAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    try:
        if config.SMTP_PORT == 465:
            with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15,
                                  context=ssl.create_default_context()) as s:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
                s.send_message(msg)
        else:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
                s.send_message(msg)
        logger.info("Email sent to %s (%s)", to, subject)
        return True
    except Exception:
        logger.exception("Could not send email to %s", to)
        return False


def _wrap_html(name: str, intro: str, button_text: str, link: str, outro: str) -> str:
    n, l = html.escape(name), html.escape(link, quote=True)
    return f"""\
<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;color:#111827">
  <h2 style="color:#1E3A8A">{APP_NAME}</h2>
  <p>Hi {n},</p>
  <p>{html.escape(intro)}</p>
  <p><a href="{l}" style="display:inline-block;background:#1E3A8A;color:#fff;padding:10px 18px;
     border-radius:6px;text-decoration:none">{html.escape(button_text)}</a></p>
  <p style="font-size:12px;color:#6B7280">If the button does not work, copy this link into your browser:<br>{l}</p>
  <p style="font-size:12px;color:#6B7280">{html.escape(outro)}</p>
</div>"""


def send_verification_email(to: str, name: str, link: str) -> bool:
    try:
        hours = config.VERIFY_TOKEN_TTL_HOURS
        text = (
            f"Hi {name},\n\n"
            f"Please confirm your email address for {APP_NAME} by opening this link:\n{link}\n\n"
            f"The link works for {hours} hours. If you did not create an account, ignore this email.\n"
        )
        page = _wrap_html(
            name, "Please confirm your email address to finish setting up your account.",
            "Verify my email", link,
            f"This link works for {hours} hours. If you did not create an account, ignore this email.",
        )
        return send_email(to, f"Verify your email — {APP_NAME}", text, page)
    except Exception:
        logger.exception("Verification email failed for %s", to)
        return False


def send_reset_email(to: str, name: str, link: str) -> bool:
    try:
        mins = config.RESET_TOKEN_TTL_MINUTES
        text = (
            f"Hi {name},\n\n"
            f"We received a request to reset your {APP_NAME} password. Open this link to choose a new one:\n{link}\n\n"
            f"The link works for {mins} minutes and can be used once. "
            f"If you did not ask for this, ignore this email; your password stays the same.\n"
        )
        page = _wrap_html(
            name, "We received a request to reset your password.",
            "Choose a new password", link,
            f"This link works for {mins} minutes and can be used once. "
            "If you did not ask for this, ignore this email; your password stays the same.",
        )
        return send_email(to, f"Reset your password — {APP_NAME}", text, page)
    except Exception:
        logger.exception("Reset email failed for %s", to)
        return False