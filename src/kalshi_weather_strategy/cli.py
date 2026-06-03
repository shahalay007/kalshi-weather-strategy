from __future__ import annotations

import argparse
import time
from pathlib import Path

from .bot import run_strategy_once
from .config import Config, load_config



def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kalshi weather strategy runner")
    sub = parser.add_subparsers(dest="command", required=True)

    run_once = sub.add_parser("run-once", help="Run one scan/execution cycle")
    run_once.add_argument("--mode", choices=["paper", "live"], help="Override STRATEGY_MODE")
    run_once.add_argument("--state-file", help="Override state file path")

    run = sub.add_parser("run", help="Run continuously")
    run.add_argument("--mode", choices=["paper", "live"], help="Override STRATEGY_MODE")
    run.add_argument("--interval", type=int, help="Override scan interval in seconds")
    run.add_argument("--state-file", help="Override state file path")

    return parser



def _apply_overrides(config: Config, args: argparse.Namespace) -> Config:
    if getattr(args, "mode", None):
        config.mode = args.mode
    if getattr(args, "interval", None):
        config.scan_interval_seconds = args.interval
    if getattr(args, "state_file", None):
        config.state_file = Path(args.state_file)
    return config



def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    config = _apply_overrides(load_config(), args)

    if args.command == "run-once":
        run_strategy_once(config)
        return

    while True:
        run_strategy_once(config)
        time.sleep(config.scan_interval_seconds)


if __name__ == "__main__":
    main()
