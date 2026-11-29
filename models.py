from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Niche:
    key: str
    title: str
    query: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Niche":
        return cls(
            key=str(data.get("key") or ""),
            title=str(data.get("title") or ""),
            query=str(data.get("query") or ""),
        )


@dataclass
class SearchFilters:
    city: str
    niches: list[Niche]
    mode: str = "no_site"  # no_site | mixed | bad_site
    season: str | None = None

    def to_dict(self) -> dict:
        return {
            "city": self.city,
            "niches": [n.to_dict() for n in self.niches],
            "mode": self.mode,
            "season": self.season,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SearchFilters":
        return cls(
            city=str(data.get("city") or ""),
            niches=[Niche.from_dict(x) for x in data.get("niches") or []],
            mode=str(data.get("mode") or "no_site"),
            season=data.get("season"),
        )


@dataclass
class Lead:
    id: str
    name: str
    categories: list[str]
    niche: str
    address: str
    phones: list[str]
    rating: str
    reviews: int | None
    site_url: str | None
    site_status: str  # none | social | bad | ok | error | unknown
    site_issues: list[str]
    yandex_url: str
    city: str
