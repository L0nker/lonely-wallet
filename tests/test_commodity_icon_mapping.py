import json
from pathlib import Path
from urllib.parse import urlparse

from app.market_overview import DEFAULT_COMMODITY_ICON, commodity_icon_path


ROOT = Path(__file__).resolve().parents[1]


def test_commodity_icon_map_matches_all_bundled_seed_items():
    seed_path = ROOT / "app" / "data" / "commodities_seed.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8"))

    assert len(seed["items"]) == 15
    for item in seed["items"]:
        slug = Path(urlparse(item["href"]).path).name
        expected = item["icone"]
        assert expected.startswith("/static/market/commodities/")
        assert commodity_icon_path(slug) == expected
        assert (ROOT / "app" / expected.lstrip("/")).is_file()


def test_unknown_commodity_uses_existing_default_icon():
    assert commodity_icon_path("commodity-not-in-seed") == (
        "/static/market/commodities/" + DEFAULT_COMMODITY_ICON
    )
