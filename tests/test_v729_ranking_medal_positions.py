import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


class RankingMedalPositionTests(unittest.TestCase):
    def test_production_helper_builds_markup_for_first_second_and_third(self):
        self.assertIn("function assetRankingPositionMeta(item,rowIndex)", HTML)
        self.assertIn("const medalVariable=rankPos===1?'--gold':rankPos===2?'--ranking-medal-silver':rankPos===3?'--ranking-medal-bronze':''", HTML)
        self.assertIn("-webkit-text-fill-color:var(${medalVariable}) !important", HTML)

    def test_renderer_uses_the_production_helper_for_every_ranking_row(self):
        self.assertIn("const rankMeta=assetRankingPositionMeta(item,rowIndex);", HTML)
        self.assertIn("${rankMeta.markup}", HTML)
        self.assertIn("function renderAssetRankingsPage()", HTML)
        self.assertIn("payload.rankings.map", HTML)

    def test_source_position_is_used_with_order_fallback(self):
        self.assertIn("const parsedPosition=Number.parseInt(publishedPosition.replace(/\\D/g,''),10)", HTML)
        self.assertIn("Number.isFinite(parsedPosition)&&parsedPosition>0?parsedPosition:rowIndex+1", HTML)

    def test_medal_colors_are_defined_for_dark_and_light_themes(self):
        self.assertIn("--ranking-medal-silver:#e1e7ef", HTML)
        self.assertIn("--ranking-medal-bronze:#d98b48", HTML)
        self.assertIn("--ranking-medal-silver:#69798e", HTML)
        self.assertIn("--ranking-medal-bronze:#9a5528", HTML)

    def test_medal_styles_have_explicit_webkit_text_fill(self):
        self.assertIn(".asset-ranking-position.rank-first{color:var(--gold)!important;-webkit-text-fill-color:var(--gold)!important", HTML)
        self.assertIn(".asset-ranking-position.rank-second{color:var(--ranking-medal-silver)!important;-webkit-text-fill-color:var(--ranking-medal-silver)!important", HTML)
        self.assertIn(".asset-ranking-position.rank-third{color:var(--ranking-medal-bronze)!important;-webkit-text-fill-color:var(--ranking-medal-bronze)!important", HTML)


if __name__ == "__main__":
    unittest.main()
