"""Instrument discovery and retrieval. No indicators or order calls."""

import csv
import io
from decimal import Decimal, InvalidOperation
from datetime import date, timedelta

from .client import FetchError

# Exact aliases only. Do not substitute an index with a similar name.
INDICES = {
    "NIFTY": ("NSE", "NIDX", "NFO", {"NIFTY", "NIFTY 50", "NIFTY50"}),
    "SENSEX": ("BSE", "BIDX", "BFO", {"SENSEX", "BSE SENSEX", "S&P BSE SENSEX"}),
}


def index_id(master, exchange, names):
    rows = csv.reader(io.StringIO(master))
    next(rows)
    hits = {row[2].strip() for row in rows if len(row) == 3
            and row[0].strip().upper() == exchange and row[1].strip().upper() in names}
    if len(hits) != 1 or not next(iter(hits)).isdigit():
        raise FetchError(f"Check {exchange} index name and ID in saved master")
    return hits.pop()


def security_id(row):
    value = str(row.get("security_id", "")) if isinstance(row, dict) else ""
    if not value.isdigit():
        raise FetchError("Missing contract ID")
    return value


def futures(archive, symbol):
    ids = set()
    page = 1
    while True:
        result = archive.fetch("instruments/search", underlying=symbol, segment="DERIVATIVE",
                               instrument_type="FUTIDX", page=page, page_size=100)
        if not isinstance(result, dict) or not isinstance(result.get("count"), int):
            raise FetchError("Invalid contract search response")
        rows = result.get("instruments")
        if not isinstance(rows, list) or result.get("page") != page:
            raise FetchError("Invalid contract page")
        before = len(ids)
        ids.update(security_id(row) for row in rows)
        if len(ids) == result["count"]:
            return sorted(ids)
        if len(ids) <= before or len(ids) > result["count"]:
            raise FetchError("Inconsistent futures pagination")
        page += 1


def option_ids(archive, symbol, exchange, expiry):
    # Some chains include market fields but leave all security IDs blank.
    master = archive.fetch("instruments", source="fno")
    matches = {}
    for row in csv.DictReader(io.StringIO(master)):
        if (row.get("EXCH") != exchange or row.get("INSTRUMENT_NAME") != "OPTIDX"
                or row.get("UNDERLYING_SCRIP_NAME") != symbol
                or (row.get("EXPIRY_DATE") or "").split(" ")[0] != expiry.strftime("%m/%d/%Y")):
            continue
        try:
            key = (Decimal(row["STRIKE_PRICE"]), row["OPTION_TYPE"])
        except (KeyError, InvalidOperation, TypeError):
            continue
        value = row.get("SECURITY_ID")
        if value and value.isdigit():
            matches.setdefault(key, set()).add(value)
    return matches


def contracts(archive, symbol, exchange, underlying, strikes, requested):
    dates = archive.fetch("instruments/expiries", underlying=symbol, segment="DERIVATIVE")
    if not isinstance(dates, list) or not dates:
        raise FetchError(f"No listed expiries for {symbol}")
    listed = [date.fromisoformat(item) for item in dates]
    expiry = requested or min(listed)
    if expiry not in listed:
        raise FetchError(f"{expiry} is not listed for {symbol}. See saved expiries.")
    ids = futures(archive, symbol)
    if not ids:
        archive.issues.append(f"No futures returned for {symbol}")
    chain = archive.fetch("option-chain", exchange=exchange, segment="INDEX",
                          expiry=expiry.isoformat(), strike_count=strikes,
                          **{"underlying-scrip": underlying})
    if (not isinstance(chain, dict) or chain.get("expiry") != expiry.isoformat()
            or not isinstance(chain.get("strikes"), dict) or not chain["strikes"]):
        raise FetchError(f"Empty or mismatched {symbol} chain")
    fallback = None
    for strike, pair in chain["strikes"].items():
        for side in ("ce", "pe"):
            if not isinstance(pair, dict) or not pair.get(side):
                archive.issues.append(f"Missing {symbol} {strike} {side}")
                continue
            leg = pair[side]
            if isinstance(leg, dict) and leg.get("security_id"):
                ids.append(security_id(leg))
                continue
            if fallback is None:
                fallback = option_ids(archive, symbol, exchange, expiry)
            try:
                matches = fallback.get((Decimal(strike), side.upper()), set())
            except InvalidOperation:
                matches = set()
            if len(matches) == 1:
                ids.extend(matches)
            else:
                archive.issues.append(f"Unresolved ID for {symbol} {expiry} {strike} {side}")
    return ids


def batches(items, size):
    for offset in range(0, len(items), size):
        yield items[offset:offset + size]


def snapshot(archive, symbols, strikes, expiry):
    master = archive.fetch("instruments", source="index")
    for symbol in symbols:
        exchange, spot, derivative, names = INDICES[symbol]
        underlying = index_id(master, exchange, names)
        ids = contracts(archive, symbol, exchange, underlying, strikes, expiry)
        codes = [f"{spot}_{underlying}"] + [f"{derivative}_{i}" for i in ids]
        quotes(archive, list(dict.fromkeys(codes)))


def quotes(archive, codes, *, depth_only=False):
    path = "quotes/mkt" if depth_only else "quotes/full"
    for group in batches(codes, 1000):
        result = archive.fetch(path, **{"scrip-codes": ",".join(group)})
        if not isinstance(result, dict):
            raise FetchError("Invalid quotes response")
        for code in group:
            quote = result.get(code)
            if not isinstance(quote, dict) or not quote:
                archive.issues.append(f"Missing quote for {code}")
            elif depth_only:
                books = quote.get("market_depth")
                book = books.get(code) if isinstance(books, dict) else None
                levels = book.get("depth") if isinstance(book, dict) else None
                if not isinstance(levels, list) or not levels:
                    archive.issues.append(f"Empty book for {code}")


# Stay strictly below the provider's range cap to avoid silent truncation.
WINDOW_DAYS = {f"{n}minute": 6 for n in (1, 2, 3, 4, 5, 10, 15, 30)}
WINDOW_DAYS.update({f"{n}minute": 14 for n in (60, 120, 180, 240)})
WINDOW_DAYS.update({f"1{unit}": 364 for unit in ("day", "week", "month")})


def history(archive, codes, start, end, interval):
    while start < end:
        stop = min(end, start + timedelta(days=WINDOW_DAYS[interval]))
        for group in batches(codes, 5):
            data = archive.fetch(f"historical/{interval}",
                                 start_time=round(start.timestamp() * 1000),
                                 # INDstocks includes the exact end minute in live responses.
                                 end_time=round(stop.timestamp() * 1000) - 1,
                                 **{"scrip-codes": ",".join(group)})
            if not isinstance(data, dict):
                raise FetchError("Invalid history response")
            for code in group:
                series = data.get(code)
                candles = series.get("candles") if isinstance(series, dict) else None
                if not isinstance(candles, list) or not candles:
                    archive.issues.append(f"No candles for {code} from {start.isoformat()}")
        start = stop
