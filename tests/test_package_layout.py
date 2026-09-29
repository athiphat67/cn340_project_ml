from importlib import import_module
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PackageLayoutTests(unittest.TestCase):
    def test_live_implementations_live_in_responsibility_packages(self) -> None:
        self.assertTrue((ROOT / "src/live_fetcher/market_data/fetch_once.py").is_file())
        self.assertTrue((ROOT / "src/live_fetcher/prediction/prediction_runner.py").is_file())
        self.assertTrue((ROOT / "src/live_fetcher/operations/server.py").is_file())
        self.assertTrue((ROOT / "src/live_fetcher/manual/mt5_import.py").is_file())
        root_modules = {
            path.stem for path in (ROOT / "src/live_fetcher").glob("*.py")
            if not path.name.startswith("test_")
        }
        self.assertEqual(root_modules, {"__init__", "server", "predict_once"})

    def test_data_ingestion_implementations_are_grouped_without_root_aliases(self) -> None:
        for module in (
            "common.artifact_io", "daily.fetch_yahoo_daily", "master.build_master_dataset",
            "intraday_30m.verify_30m_calendar_and_grid",
        ):
            self.assertTrue((ROOT / "src/data_ingestion" / f"{module.replace('.', '/')}.py").is_file())
        root_modules = {
            path.stem for path in (ROOT / "src/data_ingestion").glob("*.py")
            if path.name != "__init__.py"
        }
        self.assertEqual(root_modules, set())

    def test_retained_live_module_imports_resolve_to_implementation_modules(self) -> None:
        for name, path in (
            ("server", "operations.server"),
            ("predict_once", "operations.predict_once"),
        ):
            self.assertIs(
                import_module(f"src.live_fetcher.{name}"),
                import_module(f"src.live_fetcher.{path}"),
            )

    def test_runtime_paths_still_point_to_repository_assets(self) -> None:
        from src.live_fetcher.operations.server import DASHBOARD_PATH
        from src.live_fetcher.prediction.trading_calendar import default_calendar_path

        self.assertEqual(DASHBOARD_PATH, ROOT / "public/index.html")
        self.assertEqual(default_calendar_path(), ROOT / "configs/set_trading_calendar.json")


if __name__ == "__main__":
    unittest.main()
