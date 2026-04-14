#!/usr/bin/env python3
"""Hourly NYC Jobs watcher.

Monitors https://cityjobs.nyc.gov/jobs and notifies on new matches after baseline run.
"""

from __future__ import annotations

import json
import os
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_URL = "https://cityjobs.nyc.gov/jobs"
STATE_FILE = Path(os.getenv("STATE_FILE", ".job_watcher_state.json"))
USER_AGENT = "Mozilla/5.0 (compatible; NYCJobsWatcher/1.0)"

CATEGORY = "Technology, Data & Innovation"
EXPERIENCE_LEVELS = ("Manager/Executive", "Non-Manager")
MIN_SALARY = 180_000

TO_PHONE = "9176997955"
TO_EMAIL = "weilin888@gmail.com"


@dataclass(frozen=True)
class JobPosting:
    job_id: str
    title: str
    agency: str
    salary: str
    experience: str
    category: str
    url: str


class JobCardParser(HTMLParser):
    """Parses job cards from NYC jobs search HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.cards: list[dict[str, str]] = []
        self._in_card = False
        self._capture_text_for: str | None = None
        self._current_key: str | None = None
        self._current: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        class_name = attrs_dict.get("class", "") or ""

        if tag == "a" and "job-card" in class_name:
            self._in_card = True
            self._current = {
                "url": attrs_dict.get("href", ""),
                "title": "",
                "agency": "",
                "salary": "",
                "experience": "",
                "category": "",
                "job_id": "",
            }

        if not self._in_card:
            return

        if tag in {"h2", "h3"} and "job-title" in class_name:
            self._capture_text_for = "title"
        elif tag == "span" and "agency" in class_name:
            self._capture_text_for = "agency"
        elif tag == "span" and "salary" in class_name:
            self._capture_text_for = "salary"
        elif tag == "span" and "experience" in class_name:
            self._capture_text_for = "experience"
        elif tag == "span" and "category" in class_name:
            self._capture_text_for = "category"
        elif tag == "span" and "job-id" in class_name:
            self._capture_text_for = "job_id"

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_card:
            self.cards.append(self._current)
            self._in_card = False
            self._current = {}
        self._capture_text_for = None

    def handle_data(self, data: str) -> None:
        if self._in_card and self._capture_text_for and data.strip():
            key = self._capture_text_for
            existing = self._current.get(key, "")
            joined = f"{existing} {data.strip()}".strip()
            self._current[key] = joined


def fetch_jobs_page() -> str:
    params = {
        "category": CATEGORY,
        "experience": list(EXPERIENCE_LEVELS),
        "minSalary": str(MIN_SALARY),
    }
    url = f"{BASE_URL}?{urlencode(params, doseq=True)}"
    req = Request(url, headers={"User-Agent": USER_AGENT})

    with urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8", errors="ignore")


def fallback_parse_with_regex(html: str) -> list[JobPosting]:
    """Fallback parser if the page structure differs from expected."""
    pattern = re.compile(r'<a[^>]+href="(?P<url>/jobs/[^\"]+)"[^>]*>(?P<body>.*?)</a>', re.S)
    jobs: list[JobPosting] = []
    for match in pattern.finditer(html):
        body = re.sub(r"<[^>]+>", " ", match.group("body"))
        text = re.sub(r"\s+", " ", body).strip()
        if not text:
            continue
        title = text[:120]
        jobs.append(
            JobPosting(
                job_id="",
                title=title,
                agency="",
                salary="",
                experience="",
                category="",
                url=f"https://cityjobs.nyc.gov{match.group('url')}",
            )
        )
    return jobs


def parse_jobs(html: str) -> list[JobPosting]:
    parser = JobCardParser()
    parser.feed(html)

    parsed = []
    for card in parser.cards:
        url = card.get("url", "")
        if url and url.startswith("/"):
            url = f"https://cityjobs.nyc.gov{url}"
        parsed.append(
            JobPosting(
                job_id=card.get("job_id", ""),
                title=card.get("title", "").strip(),
                agency=card.get("agency", "").strip(),
                salary=card.get("salary", "").strip(),
                experience=card.get("experience", "").strip(),
                category=card.get("category", "").strip(),
                url=url,
            )
        )

    if parsed:
        return [j for j in parsed if matches_filters(j)]

    return [j for j in fallback_parse_with_regex(html) if matches_filters(j)]


def parse_salary_min(salary_text: str) -> int:
    amounts = [int(x.replace(",", "")) for x in re.findall(r"\$?([0-9][0-9,]{2,})", salary_text)]
    return min(amounts) if amounts else 0


def matches_filters(job: JobPosting) -> bool:
    meets_salary = parse_salary_min(job.salary) >= MIN_SALARY if job.salary else True
    category_ok = CATEGORY.lower() in job.category.lower() if job.category else True
    exp_ok = (
        any(level.lower() in job.experience.lower() for level in EXPERIENCE_LEVELS)
        if job.experience
        else True
    )
    return meets_salary and category_ok and exp_ok


def job_key(job: JobPosting) -> str:
    return job.job_id or job.url or job.title


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"initialized": False, "seen": [], "last_run_utc": None}
    return json.loads(STATE_FILE.read_text())


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2))


def build_notification(jobs: Iterable[JobPosting]) -> str:
    lines = [
        "New NYC job matches found:",
        "",
    ]
    for job in jobs:
        lines.extend(
            [
                f"- {job.title or '(no title)'}",
                f"  Agency: {job.agency or 'N/A'}",
                f"  Salary: {job.salary or 'N/A'}",
                f"  Experience: {job.experience or 'N/A'}",
                f"  Category: {job.category or 'N/A'}",
                f"  URL: {job.url or BASE_URL}",
                "",
            ]
        )
    return "\n".join(lines).strip()


def send_text_via_twilio(body: str) -> None:
    """Send SMS via Twilio REST API using stdlib only."""
    sid = os.getenv("TWILIO_ACCOUNT_SID")
    token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_FROM_NUMBER")
    if not sid or not token or not from_number:
        raise RuntimeError("Twilio env vars missing: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER")

    import base64

    payload = urlencode({"To": f"+1{TO_PHONE}", "From": from_number, "Body": body}).encode()
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    req = Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data=payload,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    with urlopen(req, timeout=30):
        pass


def send_email(body: str) -> None:
    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    from_email = os.getenv("SMTP_FROM", user or "")
    if not host or not user or not password or not from_email:
        raise RuntimeError("SMTP env vars missing: SMTP_HOST, SMTP_USER, SMTP_PASSWORD, SMTP_FROM")

    msg = EmailMessage()
    msg["Subject"] = "NYC Jobs Alert: New Technology/Data/Innovation openings (Manager + Non-Manager)"
    msg["From"] = from_email
    msg["To"] = TO_EMAIL
    msg.set_content(body)

    context = ssl.create_default_context()
    with smtplib.SMTP(host, port) as server:
        server.starttls(context=context)
        server.login(user, password)
        server.send_message(msg)


def main() -> int:
    try:
        html = fetch_jobs_page()
        jobs = parse_jobs(html)

        state = load_state()
        seen = set(state.get("seen", []))
        current_keys = [job_key(j) for j in jobs]
        new_jobs = [job for job in jobs if job_key(job) not in seen]

        state["seen"] = sorted(set(seen).union(current_keys))
        state["last_run_utc"] = datetime.now(timezone.utc).isoformat()

        if not state.get("initialized", False):
            state["initialized"] = True
            save_state(state)
            print(f"Baseline saved. Found {len(jobs)} jobs. No notification sent on first run.")
            return 0

        save_state(state)

        if not new_jobs:
            print("No new jobs found.")
            return 0

        notification = build_notification(new_jobs)
        send_text_via_twilio(notification)
        send_email(notification)
        print(f"Sent notifications for {len(new_jobs)} new job(s).")
        return 0

    except (HTTPError, URLError) as exc:
        print(f"Network error: {exc}")
        return 1
    except Exception as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
