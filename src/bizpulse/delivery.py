"""Sends the report by email (SMTP) and WhatsApp (Cloud API).

Without credentials, or with dry_run=True, everything is written to the outbox
folder instead (.eml, .html, WhatsApp payload .json) so the output can be
inspected and the demo never sends real messages.
"""

from __future__ import annotations

import json
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

import requests

from bizpulse.config import EmailConfig, Settings, WhatsAppConfig
from bizpulse.http import request_json
from bizpulse.report import RenderedReport

log = logging.getLogger(__name__)


@dataclass
class DeliveryResult:
    channel: str
    status: str  # sent | written | skipped | failed
    detail: str


def build_email(r: RenderedReport, cfg: EmailConfig, sender_fallback: str = "reports@example.com") -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = r.subject
    msg["From"] = cfg.sender or sender_fallback
    msg["To"] = ", ".join(cfg.recipients) or "owner@example.com"
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="bizpulse.local")
    msg.set_content(r.text)
    msg.add_alternative(r.html, subtype="html")
    html_part = msg.get_payload()[1]
    html_part.add_related(r.chart_png, maintype="image", subtype="png", cid="<trend_chart>", filename="trend.png")
    return msg


def whatsapp_payloads(r: RenderedReport, cfg: WhatsAppConfig) -> list[dict]:
    payloads = []
    for to in cfg.recipients or ["910000000000"]:
        if cfg.template_name:
            payloads.append(
                {
                    "messaging_product": "whatsapp",
                    "to": to,
                    "type": "template",
                    "template": {
                        "name": cfg.template_name,
                        "language": {"code": cfg.template_language},
                        "components": [
                            {"type": "body", "parameters": [{"type": "text", "text": p} for p in r.whatsapp_params]}
                        ],
                    },
                }
            )
        else:
            payloads.append({"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"preview_url": False, "body": r.whatsapp}})
    return payloads


def deliver(r: RenderedReport, settings: Settings, *, dry_run: bool = False, stamp: str = "report") -> list[DeliveryResult]:
    out: list[DeliveryResult] = []
    outbox: Path = settings.outbox_dir
    outbox.mkdir(parents=True, exist_ok=True)

    msg = build_email(r, settings.email)
    if settings.email.enabled and not dry_run:
        try:
            with smtplib.SMTP(settings.email.host, settings.email.port, timeout=30) as smtp:
                smtp.starttls()
                if settings.email.username:
                    smtp.login(settings.email.username, settings.email.password)
                smtp.send_message(msg)
            out.append(DeliveryResult("email", "sent", f"to {len(settings.email.recipients)} recipient(s)"))
        except (OSError, smtplib.SMTPException) as exc:
            log.error("email failed: %s", exc)
            out.append(DeliveryResult("email", "failed", str(exc)))
    (outbox / f"{stamp}.eml").write_bytes(bytes(msg))
    (outbox / f"{stamp}.html").write_text(r.html.replace("cid:trend_chart", f"{stamp}_chart.png"), encoding="utf-8")
    (outbox / f"{stamp}_chart.png").write_bytes(r.chart_png)
    if not (settings.email.enabled and not dry_run):
        out.append(DeliveryResult("email", "written", str(outbox / f"{stamp}.eml")))

    payloads = whatsapp_payloads(r, settings.whatsapp)
    (outbox / f"{stamp}_whatsapp.json").write_text(json.dumps(payloads, indent=2, ensure_ascii=False), encoding="utf-8")
    (outbox / f"{stamp}_whatsapp.txt").write_text(r.whatsapp, encoding="utf-8")
    if settings.whatsapp.enabled and not dry_run:
        cfg = settings.whatsapp
        url = f"https://graph.facebook.com/{cfg.api_version}/{cfg.phone_number_id}/messages"
        sent = 0
        for p in payloads:
            try:
                request_json("POST", url, session=requests.Session(), headers={"Authorization": f"Bearer {cfg.token}"}, json=p)
                sent += 1
            except Exception as exc:  # one bad number must not stop the others
                log.error("WhatsApp to %s failed: %s", p["to"], exc)
        out.append(DeliveryResult("whatsapp", "sent" if sent == len(payloads) else "failed", f"{sent}/{len(payloads)} delivered"))
    else:
        out.append(DeliveryResult("whatsapp", "written", str(outbox / f"{stamp}_whatsapp.json")))
    return out
