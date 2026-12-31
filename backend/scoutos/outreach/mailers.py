"""Send and read email through SMTP/IMAP, Gmail or Microsoft Graph, behind one pair of functions."""

from __future__ import annotations

import base64
import email
import email.policy
import imaplib
import re
import smtplib
import ssl
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr, parsedate_to_datetime
from html import unescape
from typing import Any

import httpx

from ..context import AppContext
from ..core.clock import parse_rfc3339, utcnow

TIMEOUT = 20
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GRAPH = "https://graph.microsoft.com/v1.0/me"


class MailError(RuntimeError):
    """Safe to show. `permanent` means that sending again cannot help."""

    def __init__(self, message: str, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


@dataclass
class Outgoing:
    to: str
    subject: str
    body: str
    from_email: str
    from_name: str = ""
    thread_ref: str = ""
    references: list[str] = field(default_factory=list)


@dataclass
class Sent:
    message_id: str
    thread_ref: str


@dataclass
class Incoming:
    message_id: str
    from_email: str
    subject: str
    body: str
    received_at: datetime
    thread_ref: str = ""
    references: list[str] = field(default_factory=list)
    automatic: bool = False


Relevant = Callable[[Incoming], bool]


def sender_address(provider: str, credentials: dict[str, Any]) -> str:
    return credentials.get("from_email" if provider == "smtp" else "account_email", "") or ""


# Building and parsing ------------------------------------------------------------


def build(out: Outgoing) -> EmailMessage:
    message = EmailMessage()  # rejects line breaks in headers, so a subject cannot inject one
    message["From"] = formataddr((out.from_name, out.from_email))
    message["To"] = out.to
    message["Subject"] = " ".join(out.subject.split())
    message["Date"] = email.utils.format_datetime(utcnow())
    message["Message-ID"] = make_msgid(domain=out.from_email.rsplit("@", 1)[-1] or "localhost")
    if out.references:
        message["In-Reply-To"] = out.references[-1]
        message["References"] = " ".join(out.references)
    message.set_content(out.body)
    return message


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", html)
    html = re.sub(r"(?i)<(br|/p|/div|/li|/tr)\b[^>]*>", "\n", html)
    text = unescape(re.sub(r"<[^>]+>", "", html))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def strip_quoted(body: str) -> str:
    """Keep what the person wrote; drop the quoted history below it."""
    lines = []
    for line in body.replace("\r\n", "\n").split("\n"):
        if re.match(r"\s*(>|-{2,} ?(original|forwarded) message|_{10,})", line, re.I):
            break
        if re.match(r"\s*(on|am|le|el|em)\b.{5,200}(wrote|schrieb|écrit|escribió|escreveu)\s*:\s*$", line, re.I):
            break
        lines.append(line)
    return "\n".join(lines).strip() or body.strip()


def parse(raw: bytes) -> Incoming:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    part = message.get_body(preferencelist=("plain", "html"))  # type: ignore[attr-defined]
    text = ""
    if part is not None:
        try:
            text = part.get_content()
        except (LookupError, UnicodeError):
            text = part.get_payload(decode=True).decode("utf-8", "replace")
        if part.get_content_type() == "text/html":
            text = html_to_text(text)
    try:
        received = parsedate_to_datetime(str(message.get("Date", "")))
        received = received if received.tzinfo else received.replace(tzinfo=utcnow().tzinfo)
    except (ValueError, TypeError):
        received = utcnow()
    headers = f"{message.get('References', '')} {message.get('In-Reply-To', '')}"
    auto = str(message.get("Auto-Submitted", "no")).lower() not in ("no", "") or "X-Autoreply" in message
    return Incoming(
        message_id=str(message.get("Message-ID", "")).strip(),
        from_email=parseaddr(str(message.get("From", "")))[1].lower(),
        subject=str(message.get("Subject", ""))[:300],
        body=strip_quoted(text)[:20_000],
        received_at=received,
        references=re.findall(r"<[^<>\s]+>", headers),
        automatic=auto,
    )


# SMTP and IMAP -------------------------------------------------------------------


def _tls(host: str) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if host in ("localhost", "127.0.0.1", "host.docker.internal"):
        # Local bridges such as Proton Bridge present their own self-signed certificate.
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    return context


def connect_smtp(c: dict[str, Any]) -> smtplib.SMTP:
    host, port, security = c["smtp_host"], int(c.get("smtp_port") or 587), c.get("security") or "starttls"
    if security == "ssl":
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=_tls(host))
    else:
        smtp = smtplib.SMTP(host, port, timeout=TIMEOUT)
        if security == "starttls":
            smtp.starttls(context=_tls(host))
    if c.get("username"):
        smtp.login(c["username"], c["password"])
    return smtp


def connect_imap(c: dict[str, Any]) -> imaplib.IMAP4:
    host, port = c["imap_host"], int(c.get("imap_port") or 993)
    if port == 993:
        imap: imaplib.IMAP4 = imaplib.IMAP4_SSL(host, port, ssl_context=_tls(host), timeout=TIMEOUT)
    else:
        imap = imaplib.IMAP4(host, port, timeout=TIMEOUT)
        if "STARTTLS" in imap.capabilities:
            imap.starttls(_tls(host))
    imap.login(c["username"], c["password"])
    return imap


def _smtp_send(c: dict[str, Any], message: EmailMessage) -> Sent:
    try:
        with connect_smtp(c) as smtp:
            smtp.send_message(message)
    except smtplib.SMTPRecipientsRefused as exc:
        raise MailError("The mail server refused this address", permanent=True) from exc
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("The mail server refused the username or password", permanent=True) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"The mail server could not send this ({type(exc).__name__})") from exc
    return Sent(message["Message-ID"], message["Message-ID"])


def _imap_fetch(c: dict[str, Any], since: datetime, relevant: Relevant) -> list[Incoming]:
    if not c.get("imap_host"):
        return []
    found = []
    try:
        imap = connect_imap(c)
        try:
            imap.select("INBOX", readonly=True)
            _, data = imap.uid("search", "SINCE", (since - timedelta(days=1)).strftime("%d-%b-%Y"))
            for uid in (data[0] or b"").split()[-300:]:
                _, head = imap.uid(
                    "fetch", uid.decode(), "(BODY.PEEK[HEADER.FIELDS (FROM MESSAGE-ID IN-REPLY-TO REFERENCES DATE)])"
                )
                if not head or not isinstance(head[0], tuple) or not relevant(parse(head[0][1])):
                    continue  # other people's mail is never downloaded
                _, full = imap.uid("fetch", uid.decode(), "(BODY.PEEK[])")
                if full and isinstance(full[0], tuple):
                    found.append(parse(full[0][1]))
        finally:
            imap.logout()
    except (imaplib.IMAP4.error, OSError) as exc:
        raise MailError(f"The inbox could not be read ({type(exc).__name__})") from exc
    return found


# Hosted APIs ---------------------------------------------------------------------


def _api(ctx: AppContext, workspace_id: int, provider: str, method: str, url: str, **kw: Any) -> httpx.Response:
    from ..integrations.oauth import OAuthError, access_token

    try:
        headers = {"Authorization": f"Bearer {access_token(ctx, workspace_id, provider)}", **kw.pop("headers", {})}
        response = ctx.http.request(method, url, headers=headers, **kw)
    except OAuthError as exc:
        raise MailError(str(exc), permanent=True) from exc
    except httpx.HTTPError as exc:
        raise MailError(f"The mail service is unreachable ({type(exc).__name__})") from exc
    if response.status_code >= 300:
        permanent = response.status_code in (400, 401, 403)
        raise MailError(f"The mail service returned {response.status_code}", permanent=permanent)
    return response


def _gmail_send(ctx: AppContext, workspace_id: int, message: EmailMessage, thread_ref: str) -> Sent:
    body: dict[str, Any] = {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}
    if thread_ref:
        body["threadId"] = thread_ref
    data = _api(ctx, workspace_id, "gmail", "POST", f"{GMAIL}/messages/send", json=body).json()
    return Sent(message["Message-ID"], data["threadId"])


def _gmail_fetch(ctx: AppContext, workspace_id: int, threads: Iterable[str], relevant: Relevant) -> list[Incoming]:
    """Reads only the threads ScoutOS started."""
    found = []
    for thread in dict.fromkeys(t for t in threads if t):
        try:
            url = f"{GMAIL}/threads/{thread}"
            data = _api(ctx, workspace_id, "gmail", "GET", url, params={"format": "minimal"}).json()
        except MailError as exc:
            if "404" in str(exc):
                continue  # the thread was deleted
            raise
        for item in data.get("messages", [])[1:]:
            if "SENT" in item.get("labelIds", []):
                continue
            url = f"{GMAIL}/messages/{item['id']}"
            raw = _api(ctx, workspace_id, "gmail", "GET", url, params={"format": "raw"}).json()["raw"]
            message = parse(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
            message.thread_ref = thread
            if relevant(message):
                found.append(message)
    return found


def _graph_send(ctx: AppContext, workspace_id: int, message: EmailMessage) -> Sent:
    raw = base64.b64encode(message.as_bytes())
    _api(
        ctx, workspace_id, "microsoft", "POST", f"{GRAPH}/sendMail", content=raw, headers={"Content-Type": "text/plain"}
    )
    return Sent(message["Message-ID"], message["Message-ID"])


def _graph_fetch(ctx: AppContext, workspace_id: int, since: datetime, relevant: Relevant) -> list[Incoming]:
    params = {
        "$filter": f"receivedDateTime ge {since:%Y-%m-%dT%H:%M:%SZ}",
        "$orderby": "receivedDateTime desc",
        "$select": "id,from,subject,internetMessageId,receivedDateTime",
        "$top": "100",
    }
    rows = _api(ctx, workspace_id, "microsoft", "GET", f"{GRAPH}/mailFolders/inbox/messages", params=params).json()
    found = []
    for row in rows.get("value", []):
        head = Incoming(
            message_id=row.get("internetMessageId", ""),
            from_email=row.get("from", {}).get("emailAddress", {}).get("address", "").lower(),
            subject=row.get("subject") or "",
            body="",
            received_at=parse_rfc3339(row.get("receivedDateTime")) or utcnow(),
        )
        if relevant(head):
            raw = _api(ctx, workspace_id, "microsoft", "GET", f"{GRAPH}/messages/{row['id']}/$value").content
            found.append(parse(raw))
    return found


# Entry points --------------------------------------------------------------------


def send(ctx: AppContext, workspace_id: int, provider: str, credentials: dict[str, Any], out: Outgoing) -> Sent:
    try:
        message = build(out)
    except ValueError as exc:
        raise MailError("The address or subject contains characters email does not allow", permanent=True) from exc
    if provider == "smtp":
        return _smtp_send(credentials, message)
    if provider == "gmail":
        return _gmail_send(ctx, workspace_id, message, out.thread_ref)
    return _graph_send(ctx, workspace_id, message)


def fetch(
    ctx: AppContext,
    workspace_id: int,
    provider: str,
    credentials: dict[str, Any],
    since: datetime,
    threads: Iterable[str],
    relevant: Relevant,
) -> list[Incoming]:
    if provider == "smtp":
        return _imap_fetch(credentials, since, relevant)
    if provider == "gmail":
        return _gmail_fetch(ctx, workspace_id, threads, relevant)
    return _graph_fetch(ctx, workspace_id, since, relevant)
