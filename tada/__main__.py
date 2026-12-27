import argparse
import os
import re
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .client import Archive, Client, FetchError
from .feeds import INDICES, WINDOW_DAYS, history, quotes, snapshot


def ist(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is not None or dt.microsecond % 1000:
        raise argparse.ArgumentTypeError("Use IST without an offset, to millisecond precision")
    return dt.replace(tzinfo=ZoneInfo("Asia/Kolkata"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Archive INDstocks market data")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("masters", help="Download index and F&O reference CSVs")
    snap = commands.add_parser("snapshot", help="Capture quotes, futures and option chains")
    snap.add_argument("--index", choices=INDICES)
    snap.add_argument("--expiry", type=date.fromisoformat, help="YYYY-MM-DD for a single index")
    snap.add_argument("--strikes", type=int, default=10, help="1 to 50 on each side of ATM")
    depth = commands.add_parser("depth", help="Capture five-level books for active F&O codes")
    depth.add_argument("codes", nargs="+")
    hist = commands.add_parser("history", help="Fetch active instruments' OHLCV in IST")
    hist.add_argument("codes", nargs="+")
    hist.add_argument("--start", type=ist, required=True)
    hist.add_argument("--end", type=ist, required=True, help="exclusive")
    hist.add_argument("--interval", choices=WINDOW_DAYS, default="1minute")
    args = parser.parse_args(argv)
    if args.command == "snapshot":
        if args.expiry and not args.index:
            parser.error("Choose one --index with --expiry")
        if not 1 <= args.strikes <= 50:
            parser.error("--strikes must be 1 to 50")
    if args.command == "depth":
        if any(not re.fullmatch(r"[NB]FO_[0-9]+", c) for c in args.codes):
            parser.error("Depth requires NFO_ or BFO_ followed by a numeric ID")
    if args.command == "history":
        if args.start >= args.end:
            parser.error("--start must precede --end")
        if any(not re.fullmatch(r"(?:[NB]IDX|[NB]FO)_[0-9]+", c) for c in args.codes):
            parser.error("Expected NIDX_, BIDX_, NFO_ or BFO_ followed by a numeric ID")

    token = os.getenv("INDSTOCKS_ACCESS_TOKEN", "").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        parser.error("Set INDSTOCKS_ACCESS_TOKEN to the raw dashboard token")
    archive = Archive(Client(token))
    print(archive.folder, flush=True)
    try:
        if args.command == "masters":
            for source in ("index", "fno"):
                archive.fetch("instruments", source=source)
        elif args.command == "snapshot":
            symbols = [args.index] if args.index else list(INDICES)
            snapshot(archive, symbols, args.strikes, args.expiry)
        elif args.command == "depth":
            quotes(archive, list(dict.fromkeys(args.codes)), depth_only=True)
        else:
            history(archive, list(dict.fromkeys(args.codes)), args.start, args.end, args.interval)
    except (FetchError, ValueError, TypeError, OSError) as exc:
        message = str(exc) if isinstance(exc, FetchError) else "Check response schema and local storage"
        archive.issues.append(message)
        archive.update("failed")
        print(message, file=sys.stderr)
        return 1
    archive.update("partial" if archive.issues else "complete")
    print(f"{len(archive.files)} files, {len(archive.issues)} issues. See manifest.json")
    return 1 if archive.issues else 0


if __name__ == "__main__":
    sys.exit(main())
