import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


class RankingMedalPositionTests(unittest.TestCase):
    def test_position_classes_cover_first_second_and_third(self):
        self.assertIn("rankPos===1?'rank-first':rankPos===2?'rank-second':rankPos===3?'rank-third':''", HTML)

    def test_source_position_is_used_with_order_fallback(self):
        self.assertIn("Number.parseInt(String(item.posicao||'').replace(/\\D/g,''),10)||rowIndex+1", HTML)

    def test_medal_colors_are_defined_for_dark_and_light_themes(self):
        self.assertIn(".asset-ranking-position.rank-first{color:var(--gold)", HTML)
        self.assertIn(".asset-ranking-position.rank-second{color:#c3ccd7", HTML)
        self.assertIn(".asset-ranking-position.rank-third{color:#c58a5a", HTML)
        self.assertIn("body.light-theme .asset-ranking-position.rank-second", HTML)
        self.assertIn("body.light-theme .asset-ranking-position.rank-third", HTML)

    def test_ranking_renderer_is_shared_for_every_asset_category(self):
        self.assertIn("function renderAssetRankingsPage()", HTML)
        self.assertIn("assetRankingsState.selected", HTML)
        self.assertIn("payload.rankings.map", HTML)


if __name__ == "__main__":
    unittest.main()
