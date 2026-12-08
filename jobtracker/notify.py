from __future__ import annotations

import html
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

log = logging.getLogger("jobtracker")


def _env(cfg: dict, key: str) -> str:
    """Read a secret named in config as `<key>_env: VAR_NAME`, or the plain value."""
    if cfg.get(f"{key}_env"):
        return os.environ.get(cfg[f"{key}_env"], "")
    return str(cfg.get(key) or "")


def _tags(j: dict) -> str:
    t = []
    if j.get("dfw"):
        t.append("DFW")
    if j.get("remote"):
        t.append("remote")
    if j.get("level") == "unclear":
        t.append("level unclear")
    elif j.get("req_years") is not None:
        t.append(f"{j['req_years']}+ yrs")
    if j.get("clearance"):
        t.append("clearance")
    return ", ".join(t)


def _plain_lines(jobs: list[dict]) -> list[str]:
    return [f"• {j['company']} | {j['title']} | {j['location'][:60]} [{_tags(j)}]\n  {j['url']}" for j in jobs]


def _chunks(lines: list[str], limit: int) -> list[str]:
    out, cur = [], ""
    for ln in lines:
        if len(cur) + len(ln) + 1 > limit:
            out.append(cur)
            cur = ""
        cur += ln + "\n"
    if cur:
        out.append(cur)
    return out


def send_email(cfg: dict, jobs: list[dict], subject: str) -> None:
    user, pwd = _env(cfg, "username"), _env(cfg, "password")
    to = cfg.get("to") or [user]
    rows = "".join(
        f"<tr><td>{html.escape(j['company'])}</td><td><a href='{html.escape(j['url'])}'>"
        f"{html.escape(j['title'])}</a></td><td>{html.escape(j['location'][:80])}</td>"
        f"<td>{html.escape(_tags(j))}</td></tr>"
        for j in jobs
    )
    body = (
        "<table cellpadding='6' style='border-collapse:collapse;font-family:sans-serif;font-size:14px'>"
        "<tr style='text-align:left'><th>Company</th><th>Role</th><th>Location</th><th>Notes</th></tr>"
        f"{rows}</table>"
    )
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, ", ".join(to)
    msg.attach(MIMEText("\n".join(_plain_lines(jobs)), "plain"))
    msg.attach(MIMEText(body, "html"))
    host, port = cfg.get("smtp_host", "smtp.gmail.com"), int(cfg.get("smtp_port", 465))
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as s:
            s.login(user, pwd)
            s.sendmail(user, to, msg.as_string())
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            s.login(user, pwd)
            s.sendmail(user, to, msg.as_string())


def send_discord(cfg: dict, jobs: list[dict], subject: str) -> None:
    url = _env(cfg, "webhook")
    for i, chunk in enumerate(_chunks(_plain_lines(jobs), 1900)):
        content = (f"**{subject}**\n" if i == 0 else "") + chunk
        r = requests.post(url, json={"content": content, "flags": 4}, timeout=20)  # 4 = no link embeds
        r.raise_for_status()


def send_telegram(cfg: dict, jobs: list[dict], subject: str) -> None:
    token, chat = _env(cfg, "bot_token"), _env(cfg, "chat_id")
    lines = [
        f"• <b>{html.escape(j['company'])}</b>: <a href=\"{html.escape(j['url'])}\">{html.escape(j['title'])}</a>"
        f" | {html.escape(j['location'][:50])} [{html.escape(_tags(j))}]"
        for j in jobs
    ]
    for i, chunk in enumerate(_chunks(lines, 3800)):
        text = (f"<b>{html.escape(subject)}</b>\n" if i == 0 else "") + chunk
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=20,
        )
        r.raise_for_status()


def notify(settings: dict, jobs: list[dict], errors: dict[str, str] | None = None) -> None:
    ncfg = settings.get("notify") or {}
    if ncfg.get("only_dfw"):
        jobs = [j for j in jobs if j.get("dfw") or j.get("remote")]
    if not ncfg.get("include_unclear", True):
        jobs = [j for j in jobs if j.get("level") == "entry"]
    if not jobs:
        return
    jobs = sorted(jobs, key=lambda j: (not j.get("dfw"), j.get("level") != "entry", j["company"]))
    subject = f"{len(jobs)} new entry-level network roles"
    for name, fn in (("email", send_email), ("discord", send_discord), ("telegram", send_telegram)):
        c = ncfg.get(name) or {}
        if c.get("enabled"):
            try:
                fn(c, jobs, subject)
                log.info("sent %s alert (%d jobs)", name, len(jobs))
            except Exception as e:
                log.error("%s alert failed: %s", name, e)
