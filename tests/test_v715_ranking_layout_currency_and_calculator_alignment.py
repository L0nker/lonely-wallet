import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


class V715VisualRegressionTests(unittest.TestCase):
    def test_top_three_rank_positions_use_gold_silver_and_bronze_classes(self):
        self.assertIn("function assetRankingPositionMeta(item,rowIndex)", HTML)
        self.assertIn(".asset-ranking-position.rank-first{color:var(--gold)", HTML)
        self.assertIn(".asset-ranking-position.rank-second{color:var(--ranking-medal-silver)", HTML)
        self.assertIn(".asset-ranking-position.rank-third{color:var(--ranking-medal-bronze)", HTML)
        self.assertIn("--ranking-medal-silver:#69798e", HTML)
        self.assertIn("--ranking-medal-bronze:#9a5528", HTML)
        self.assertNotIn("rowIndex===0?'top':''", HTML)

    def test_bundled_rank_logos_override_remote_placeholders(self):
        helper = MAIN[MAIN.index("def _attach_bundled_asset_ranking_logos"):MAIN.index("def _investidor10_asset_rankings_snapshot")]
        self.assertIn("item['logo'] = f'/static/asset-ranking-logos/{candidate.name}'", helper)
        self.assertNotIn("if item.get('logo'):", helper)

    def test_ranking_rows_and_logo_cells_have_fixed_geometry(self):
        self.assertIn("grid-template-columns:32px 42px minmax(0,1fr) minmax(82px,max-content) 14px!important", HTML)
        self.assertIn(".asset-ranking-position{", HTML)
        self.assertIn("position:static!important", HTML)

    def test_calculator_columns_and_auto_panels_align(self):
        self.assertIn(".valuation-calculators-grid{align-items:stretch!important;grid-auto-rows:1fr!important}", HTML)
        self.assertIn(".valuation-calculator>.valuation-auto-calculator{box-sizing:border-box!important;min-height:264px!important;margin-top:10px!important;margin-bottom:16px!important", HTML)

    def test_currency_symbols_use_project_blue_and_gold_palette(self):
        self.assertIn("color-mix(in srgb,var(--blue) 20%,var(--panel))", HTML)
        self.assertIn("color-mix(in srgb,var(--gold) 13%,var(--panel))", HTML)

    def test_favorite_metrics_have_balanced_vertical_margins(self):
        self.assertIn("height:56px!important;min-height:56px!important;max-height:56px!important", HTML)
        self.assertIn("padding:4px 6px!important;gap:3px!important", HTML)

    def test_release_metadata_is_715(self):
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), CURRENT_VERSION)
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn(f'version: "{CURRENT_VERSION}"', compose)
        self.assertEqual(json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))["application_version"], CURRENT_VERSION)


if __name__ == "__main__":
    unittest.main()
