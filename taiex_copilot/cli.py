import argparse
import logging
from pathlib import Path

from dotenv import load_dotenv

from .providers import CsvReplayProvider, ShioajiProvider
from .settings import DEFAULT_DB_PATH
from .storage import Database
from .worker import MarketWorker


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="台指期監控常駐 Worker")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    subparsers.add_parser("live", help="使用 Shioaji 正式行情")
    simulation = subparsers.add_parser("simulate", help="播放歷史 CSV")
    simulation.add_argument("csv", type=Path)
    simulation.add_argument("--speed", type=int, choices=(1, 5, 20), default=20)
    return parser


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    load_dotenv()
    args = build_parser().parse_args()
    database = Database(args.db)
    settings = database.get_settings()
    if args.mode == "live":
        provider = ShioajiProvider(
            settings["timezone"],
            stale_reconnect_seconds=max(30, int(settings["red_stale_seconds"]) * 2),
        )
    else:
        provider = CsvReplayProvider(args.csv, args.speed, settings["timezone"])
    MarketWorker(database, provider, args.mode).run()


if __name__ == "__main__":
    main()
