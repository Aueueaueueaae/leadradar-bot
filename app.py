from __future__ import annotations

from dataclasses import dataclass

from config import Settings
from search import SearchManager
from site_audit import SiteAuditor
from yandex_maps import YandexMapsClient


@dataclass
class AppContext:
    settings: Settings
    yandex: YandexMapsClient
    auditor: SiteAuditor
    manager: SearchManager
