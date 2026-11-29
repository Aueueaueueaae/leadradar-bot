from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import aiohttp
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

MAPS_BASE = "https://yandex.ru"
SEARCH_BASE = "https://yandex.ru/maps/"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

SOCIAL_HOSTS = {
    "vk.com",
    "vk.ru",
    "ok.ru",
    "instagram.com",
    "facebook.com",
    "t.me",
    "telegram.me",
    "wa.me",
    "whatsapp.com",
    "youtube.com",
    "youtu.be",
    "dzen.ru",
    "zen.yandex.ru",
}

BOOKING_HOSTS = {
    "2gis.ru",
    "avito.ru",
    "dikidi.ru",
    "yclients.com",
    "booking.medflex.ru",
    "medflex.ru",
    "eda.yandex",
    "market.yandex.ru",
    "linktr.ee",
    "taplink.cc",
}


class YandexError(Exception):
    pass


class YandexBlocked(YandexError):
    pass


@dataclass
class SearchCard:
    id: str
    name: str
    categories: list[str]
    address: str
    org_url: str
    seoname: str
    rating: str
    reviews: int | None
    coordinates: str


@dataclass
class OrgInfo:
    id: str
    name: str
    categories: list[str]
    address: str
    phones: list[str]
    rating: str
    reviews: int | None
    working_time: str
    urls: list[str]
    yandex_url: str
    seoname: str

    @property
    def own_site(self) -> str | None:
        for url in self.urls:
            host = (urlsplit(url).hostname or "").lower()
            if host and not _is_aggregator_host(host):
                return clean_url(url)
        return None

    @property
    def social_site(self) -> str | None:
        for url in self.urls:
            if _is_social_or_booking(url):
                return clean_url(url)
        return None


def _is_aggregator_host(host: str) -> bool:
    host = host.lower()
    return any(host == item or host.endswith("." + item) for item in SOCIAL_HOSTS | BOOKING_HOSTS)


def _is_social_or_booking(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return bool(host) and _is_aggregator_host(host)


def clean_url(url: str) -> str:
    if not url:
        return url
    if not url.startswith(("http://", "https://")):
        url = "https://" + url.lstrip("/")
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith(("utm_", "yclid", "gclid", "from", "source"))
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _parse_int(value: str) -> int | None:
    digits = re.sub(r"[^\d]", "", value or "")
    return int(digits) if digits else None


class YandexMapsClient:
    def __init__(self, request_timeout: int = 35) -> None:
        self._timeout = aiohttp.ClientTimeout(total=request_timeout)
        self._session: aiohttp.ClientSession | None = None
        self._lock = asyncio.Lock()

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

    async def _get(self, url: str, params: dict | None = None) -> tuple[str, str, int]:
        session = await self._get_session()
        try:
            async with session.get(url, params=params) as response:
                body = await response.text(errors="replace")
                status = response.status
                final_url = str(response.url)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise YandexError(f"Не удалось открыть Яндекс.Карты: {exc}") from exc

        if status in {403, 429}:
            raise YandexBlocked("Яндекс.Карты ограничили доступ (403/429)")
        if status >= 400:
            raise YandexError(f"Яндекс.Карты вернули HTTP {status}")

        low = body.lower()
        if (
            "showcaptcha" in final_url.lower()
            or "/captcha" in final_url
            or "подтвердите, что вы не робот" in low
        ):
            raise YandexBlocked("Яндекс.Карты требуют капчу")
        return body, final_url, status

    async def search_page(self, query: str, city: str, page: int = 0) -> list[SearchCard]:
        search_text = f"{query} {city}".strip()
        body, _, _ = await self._get(
            SEARCH_BASE,
            params={"text": search_text, "page": page},
        )
        return self._parse_search_cards(body)

    def _parse_search_cards(self, body: str) -> list[SearchCard]:
        soup = BeautifulSoup(body, "lxml")
        cards: list[SearchCard] = []
        seen: set[str] = set()

        for node in soup.select('[data-object="search-list-item"]'):
            org_id = str(node.get("data-id") or "").strip()
            overlay = node.select_one("a.link-overlay[href]")
            href = overlay.get("href") if overlay else None
            if not href:
                continue
            if not org_id:
                match = re.search(r"/org/[^/]+/(\d+)/", href)
                org_id = match.group(1) if match else ""
            if not org_id or org_id in seen:
                continue
            seen.add(org_id)

            title_node = node.select_one(".search-business-snippet-view__title")
            name = title_node.get_text(" ", strip=True) if title_node else (overlay.get_text(" ", strip=True) if overlay else "")
            if not name:
                continue

            categories = [
                item.get_text(" ", strip=True)
                for item in node.select(".search-business-snippet-view__category")
                if item.get_text(" ", strip=True)
            ]
            address_node = node.select_one(".search-business-snippet-view__address")
            address = address_node.get_text(" ", strip=True) if address_node else ""

            rating_node = node.select_one(".business-rating-badge-view__rating-text")
            rating = rating_node.get_text(" ", strip=True) if rating_node else ""
            count_node = node.select_one(".business-rating-with-text-view__count")
            reviews = _parse_int(count_node.get_text(" ", strip=True) if count_node else "")

            seoname_match = re.search(r"/org/([^/]+)/\d+/", href)
            seoname = seoname_match.group(1) if seoname_match else ""
            org_url = href if href.startswith("http") else MAPS_BASE + href

            cards.append(
                SearchCard(
                    id=org_id,
                    name=name,
                    categories=categories,
                    address=address,
                    org_url=org_url,
                    seoname=seoname,
                    rating=rating,
                    reviews=reviews,
                    coordinates=str(node.get("data-coordinates") or ""),
                )
            )
        return cards

    async def fetch_org(self, card: SearchCard) -> OrgInfo | None:
        body, final_url, _ = await self._get(card.org_url)
        soup = BeautifulSoup(body, "lxml")
        state = None
        for script in soup.find_all("script", attrs={"type": "application/json"}):
            classes = " ".join(script.get("class") or [])
            if "state-view" not in classes:
                continue
            try:
                state = json.loads(script.string or script.get_text() or "")
            except (json.JSONDecodeError, TypeError):
                continue
            break

        if not state:
            log.warning("Не найден state-view на странице организации %s", card.org_url)
            return None

        item = _find_org_item(state, card.id)
        if not item:
            log.warning("Не найдена организация %s в state-view", card.id)
            return None

        categories = [
            str(c.get("name"))
            for c in item.get("categories") or []
            if isinstance(c, dict) and c.get("name")
        ]
        phones = [
            str(p.get("number"))
            for p in item.get("phones") or []
            if isinstance(p, dict) and p.get("number")
        ]
        rating_data = item.get("ratingData") or {}
        try:
            rating_value = rating_data.get("ratingValue")
            rating = f"{float(rating_value):.1f}".replace(".", ",") if rating_value is not None else ""
        except (TypeError, ValueError):
            rating = ""
        reviews = rating_data.get("ratingCount") or rating_data.get("reviewCount")

        urls = [str(u) for u in item.get("urls") or [] if isinstance(u, str) and u.strip()]
        seoname = str(item.get("seoname") or card.seoname or "")
        org_id = str(item.get("id") or card.id)
        yandex_url = (
            f"https://yandex.ru/maps/org/{seoname}/{org_id}/"
            if seoname
            else card.org_url
        )

        return OrgInfo(
            id=org_id,
            name=str(item.get("title") or card.name),
            categories=categories or card.categories,
            address=str(item.get("fullAddress") or item.get("address") or card.address),
            phones=phones,
            rating=rating,
            reviews=int(reviews) if isinstance(reviews, (int, float)) else card.reviews,
            working_time=str(item.get("workingTimeText") or ""),
            urls=urls,
            yandex_url=yandex_url,
            seoname=seoname,
        )


def _find_org_item(obj, org_id: str, depth: int = 0):
    if depth > 8 or obj is None:
        return None
    if isinstance(obj, dict):
        if (
            "title" in obj
            and str(obj.get("id")) == str(org_id)
            and ("urls" in obj or "categories" in obj or "address" in obj)
        ):
            return obj
        for value in obj.values():
            found = _find_org_item(value, org_id, depth + 1)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_org_item(value, org_id, depth + 1)
            if found:
                return found
    return None
