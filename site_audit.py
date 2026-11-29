from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

import aiohttp
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}

CRITICAL_ISSUES = {
    "сайт не открывается",
    "нет HTTPS",
    "не адаптирован под мобильные",
    "устаревшая вёрстка",
    "заглушка или пустая страница",
}


@dataclass
class SiteAudit:
    url: str
    final_url: str
    status: int | None
    issues: list[str]
    score: int
    is_bad: bool
    unknown: bool = False
    elapsed: float = 0.0


class SiteAuditor:
    def __init__(self, timeout: int = 15, max_bytes: int = 2_500_000) -> None:
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._max_bytes = max_bytes
        self._session: aiohttp.ClientSession | None = None
        self._lock = asyncio.Lock()
        self._cache: dict[str, SiteAudit] = {}

    async def _get_session(self) -> aiohttp.ClientSession:
        async with self._lock:
            if self._session is None or self._session.closed:
                self._session = aiohttp.ClientSession(
                    timeout=self._timeout,
                    headers=BROWSER_HEADERS,
                    cookie_jar=aiohttp.CookieJar(unsafe=True),
                )
            return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    def clear_cache(self) -> None:
        self._cache.clear()

    async def audit(self, url: str) -> SiteAudit:
        if not url:
            return SiteAudit(url, url, None, ["сайт не указан"], 0, False)
        if url in self._cache:
            return self._cache[url]

        if not url.startswith(("http://", "https://")):
            url = "https://" + url.lstrip("/")

        audit = await self._audit(url)
        self._cache[url] = audit
        return audit

    async def _audit(self, url: str) -> SiteAudit:
        session = await self._get_session()
        started = time.monotonic()
        status: int | None = None
        final_url = url
        body = b""
        charset = "utf-8"

        try:
            async with session.get(url, allow_redirects=True) as response:
                status = response.status
                final_url = str(response.url)
                charset = response.charset or "utf-8"
                body = await response.content.read(self._max_bytes + 1)
        except aiohttp.ClientSSLError as exc:
            log.info("SSL error %s: %s", url, exc)
            return SiteAudit(url, final_url, status, ["ошибка SSL-сертификата"], 10, True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.info("Site fetch failed %s: %s", url, exc)
            return SiteAudit(url, final_url, status, ["сайт не открывается"], 10, True)

        elapsed = time.monotonic() - started

        if status in {401, 403, 429, 503}:
            return SiteAudit(
                url,
                final_url,
                status,
                ["сайт закрыт от автоматической проверки"],
                0,
                False,
                unknown=True,
                elapsed=elapsed,
            )
        if status >= 400:
            return SiteAudit(
                url,
                final_url,
                status,
                [f"сайт не открывается (HTTP {status})"],
                10,
                True,
                elapsed=elapsed,
            )

        if len(body) > self._max_bytes:
            body = body[: self._max_bytes]

        text = ""
        for encoding in (charset, "utf-8", "cp1251", "windows-1251"):
            try:
                text = body.decode(encoding, errors="strict")
                break
            except (UnicodeDecodeError, LookupError):
                continue
        if not text:
            text = body.decode("utf-8", errors="replace")

        if "just a moment" in text[:3000].lower() or "cloudflare" in text[:3000].lower():
            return SiteAudit(
                url,
                final_url,
                status,
                ["сайт закрыт от автоматической проверки"],
                0,
                False,
                unknown=True,
                elapsed=elapsed,
            )

        soup = BeautifulSoup(text, "lxml")
        issues: list[str] = []

        script_count = len(soup.find_all("script"))
        old_tag_found = any(
            soup.find(tag) for tag in ("font", "center", "marquee", "frameset", "blink")
        )
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()

        if urlsplit(final_url).scheme == "http":
            issues.append("нет HTTPS")

        if not soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)}):
            issues.append("не адаптирован под мобильные")

        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        if len(title) < 5:
            issues.append("нет заголовка страницы")

        if not soup.find("h1"):
            issues.append("нет главного заголовка")

        visible = soup.get_text(" ", strip=True)
        words = re.findall(r"[А-Яа-яЁёA-Za-z0-9]{2,}", visible)
        if len(words) < 150:
            issues.append("мало текста на странице")

        if not soup.find("meta", attrs={"name": re.compile("^description$", re.I)}):
            issues.append("нет мета-описания")

        has_form = bool(soup.find("form"))
        has_phone = bool(soup.select_one('a[href^="tel:"]'))
        if not has_form and not has_phone:
            issues.append("нет формы заявки или кликабельного телефона")

        years = []
        for match in re.finditer(r"(?:©|copyright|копирайт|все права)[^\d]{0,40}(20\d{2})", visible, re.I):
            years.append(int(match.group(1)))
        if years and max(years) < datetime.now().year - 2:
            issues.append(f"устаревший копирайт ({max(years)})")

        if old_tag_found:
            issues.append("устаревшая вёрстка")

        if ".swf" in text.lower():
            issues.append("используется Flash")

        if elapsed > 3.5:
            issues.append(f"медленно загружается ({elapsed:.1f} с)")
        if len(body) > 2_000_000:
            issues.append(f"тяжёлая страница ({len(body) / 1_000_000:.1f} МБ)")

        if script_count > 30:
            issues.append(f"много скриптов ({script_count})")
        if urlsplit(final_url).scheme == "https":
            mixed = re.findall(r'(?:src|href)=["\']http://(?!schema\.org|www\.w3\.org)', text, re.I)
            if mixed:
                issues.append("смешанный контент (http на https)")

        if len(words) > 80:
            links = soup.find_all("a", href=True)
            internal = 0
            host = urlsplit(final_url).hostname or ""
            for link in links:
                href = link.get("href") or ""
                if href.startswith("/") or host in href:
                    internal += 1
            if internal < 5:
                issues.append("слабая навигация")

        if len(words) < 50 and not soup.find("h1"):
            is_spa = bool(
                soup.find(id=re.compile(r"^(root|app|__next|__nuxt)$", re.I))
            )
            if not is_spa:
                issues.append("заглушка или пустая страница")

        # Убираем возможные дубли и ограничиваем список.
        unique_issues = list(dict.fromkeys(issues))[:8]
        critical = any(issue in CRITICAL_ISSUES for issue in unique_issues)
        is_bad = critical or len(unique_issues) >= 3

        return SiteAudit(
            url=url,
            final_url=final_url,
            status=status,
            issues=unique_issues,
            score=len(unique_issues),
            is_bad=is_bad,
            elapsed=elapsed,
        )
