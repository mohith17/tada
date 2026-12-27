import io
import json
import os
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from tada.__main__ import main
from tada.client import Client, FetchError
from tada.feeds import index_id


MASTER = (b"EXCH,SEGMENT,SECURITY_ID\r\nNSE,NIFTY 50,11\r\nNSE,NIFTY BANK,12\r\n"
          b"BSE,BSE SENSEX,21\r\nBSE,SENSEX 50,22\r\n")


def reply(data, **extra):
    return json.dumps({"status": "success", "data": data, **extra}).encode()


def broker(path, params):
    if path == "instruments":
        if params["source"] == "index":
            return MASTER
        return b"EXCH,SEGMENT,SECURITY_ID,TRADING_SYMBOL\nNSE,FNO,31,NIFTY26AUG25FUT\n"
    if path == "instruments/expiries":
        return reply(["2026-08-18", "2026-08-25"])
    if path == "instruments/search":
        return reply({"count": 1, "page": 1, "instruments": [
            {"security_id": "31", "expiry": "2026-08-25", "lot_size": 75}]})
    if path == "option-chain":
        return reply({"expiry": params["expiry"], "underlying_ltp": 24471,
                      "strikes": {"24450": {"ce": {"security_id": "32", "oi": 100},
                                            "pe": {"security_id": "33", "iv": 10}}}})
    if path == "quotes/full":
        return reply({code: {"live_price": 10, "market_depth": {}}
                      for code in params["scrip-codes"].split(",")})
    if path == "historical/1minute":
        candles = [{"ts": params["start_time"] // 1000, "o": 1, "h": 2, "l": 1, "c": 2, "v": 3}]
        data = {code: {"candles": candles} for code in params["scrip-codes"].split(",")}
        return json.dumps({"success": True, "data": data}).encode()
    raise AssertionError(path)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch.dict(os.environ, INDSTOCKS_ACCESS_TOKEN="test-only"))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(self.output))
        self.get = self.enterContext(patch.object(Client, "get", side_effect=broker))

    def manifest(self):
        folder = next(Path("data/raw").iterdir())
        for file in folder.iterdir():
            self.assertNotIn(b"test-only", file.read_bytes())
        return json.loads((folder / "manifest.json").read_text())

    def test_both_exchanges(self):
        self.assertEqual(main(["snapshot"]), 0)
        manifest = self.manifest()
        self.assertEqual(manifest["status"], "complete")
        files = manifest["files"]
        chains = [f["query"] for f in files if f["endpoint"] == "option-chain"]
        self.assertEqual([(q["exchange"], q["underlying-scrip"]) for q in chains],
                         [("NSE", "11"), ("BSE", "21")])
        self.assertEqual(chains[0]["expiry"], "2026-08-18")
        quotes = [f["query"]["scrip-codes"] for f in files if f["endpoint"] == "quotes/full"]
        self.assertEqual(quotes, ["NIDX_11,NFO_31,NFO_32,NFO_33", "BIDX_21,BFO_31,BFO_32,BFO_33"])
        self.assertEqual(next(Path("data/raw").glob("*/*.csv")).read_bytes(), MASTER)

    def test_blank_chain_ids_use_exact_master_match(self):
        def blank_ids(path, params):
            if path == "option-chain":
                return reply({"expiry": params["expiry"], "strikes": {
                    "82200": {"ce": {"security_id": ""}, "pe": {"security_id": ""}}}})
            if params.get("source") == "fno":
                return (b"EXCH,SEGMENT,SECURITY_ID,INSTRUMENT_NAME,UNDERLYING_SCRIP_NAME,"
                        b"EXPIRY_DATE,STRIKE_PRICE,OPTION_TYPE\n"
                        b"BSE,D,41,OPTIDX,SENSEX,08/18/2026 14:00,82200.00000,CE\n"
                        b"BSE,D,42,OPTIDX,SENSEX,08/25/2026 14:00,82200,PE\n"
                        b"BSE,D,43,OPTIDX,SENSEX,08/18/2026 14:00,82200,PE\n"
                        b"BSE,D,44,OPTIDX,SENSEX,08/18/2026 14:00,82200,PE\n")
            return broker(path, params)

        self.get.side_effect = blank_ids
        self.assertEqual(main(["snapshot", "--index", "SENSEX"]), 1)
        manifest = self.manifest()
        self.assertEqual(manifest["files"][-1]["query"]["scrip-codes"], "BIDX_21,BFO_31,BFO_41")
        self.assertEqual(manifest["issues"], ["Unresolved ID for SENSEX 2026-08-18 82200 pe"])

    def test_masters(self):
        self.assertEqual(main(["masters"]), 0)
        self.assertEqual([f["query"]["source"] for f in self.manifest()["files"]], ["index", "fno"])

    def test_partial_quotes(self):
        self.get.side_effect = lambda p, q: (reply({"NIDX_11": {"live_price": 1}},
            errors={"NFO_31": {"error_code": "QUOTE_NOT_AVAILABLE"}})
            if p == "quotes/full" else broker(p, q))
        self.assertEqual(main(["snapshot", "--index", "NIFTY"]), 1)
        manifest = self.manifest()
        self.assertEqual(manifest["status"], "partial")
        self.assertIn("Missing quote for NFO_31", manifest["issues"])

    def test_unknown_expiry(self):
        self.assertEqual(main(["snapshot", "--index", "SENSEX", "--expiry", "2026-08-19"]), 1)
        self.assertEqual(self.manifest()["status"], "failed")
        self.assertEqual(self.get.call_count, 2)

    def test_ambiguous_index(self):
        with self.assertRaises(FetchError):
            index_id(MASTER.decode() + "NSE,NIFTY 50,999\n", "NSE", {"NIFTY 50"})

    def test_history_windows_and_batches(self):
        args = ["history", "--start", "2026-08-01T09:15", "--end", "2026-08-08T09:15"]
        self.assertEqual(main(args + [f"NFO_{n}" for n in range(6)]), 0)
        queries = [f["query"] for f in self.manifest()["files"]]
        self.assertEqual(len(queries), 4)
        self.assertEqual(queries[0]["start_time"], 1785555900000)
        self.assertEqual(queries[0]["end_time"] + 1, queries[2]["start_time"])
        self.assertEqual(queries[3]["scrip-codes"], "NFO_5")

    def test_null_history(self):
        self.get.side_effect = None
        self.get.return_value = b'{"success":true,"data":{"BFO_1":{"candles":null}}}'
        self.assertEqual(main(["history", "BFO_1", "--start", "2026-08-01", "--end", "2026-08-02"]), 1)
        self.assertEqual(self.manifest()["status"], "partial")

    def test_error_body_never_archived(self):
        self.get.side_effect = None
        self.get.return_value = b'{"success":false,"message":"test-only"}'
        self.assertEqual(main(["masters"]), 1)
        self.assertFalse(self.manifest()["files"])
        self.assertNotIn("test-only", self.output.getvalue())

    def test_contract_books(self):
        codes = ["NFO_32", "BFO_33"]
        book = {"depth": [{"buy": {"price": "2.50"}, "sell": {"price": "2.55"}}] * 5}
        self.get.side_effect = None
        self.get.return_value = reply({c: {"market_depth": {c: book}} for c in codes})
        self.assertEqual(main(["depth", *codes]), 0)
        self.get.assert_called_once_with("quotes/mkt", {"scrip-codes": ",".join(codes)})

    def test_index_book_rejected(self):
        with self.assertRaises(SystemExit):
            main(["depth", "NIDX_11"])
        self.get.assert_not_called()

    def test_empty_book(self):
        self.get.side_effect = None
        self.get.return_value = reply({"BFO_33": {"market_depth": {}}})
        self.assertEqual(main(["depth", "BFO_33"]), 1)
        self.assertEqual(self.manifest()["status"], "partial")

    def test_missing_token(self):
        del os.environ["INDSTOCKS_ACCESS_TOKEN"]
        with self.assertRaises(SystemExit):
            main(["snapshot"])
        self.get.assert_not_called()


class TransportTests(unittest.TestCase):
    @patch("tada.client.time.sleep")
    def test_retry_and_auth(self, sleep):
        client = Client("test-only")
        error = HTTPError("", 429, "", {"Retry-After": "2"}, None)
        with patch.object(client.opener, "open", side_effect=[error, io.BytesIO(MASTER)]) as send:
            self.assertEqual(client.get("instruments", {"source": "index"}), MASTER)
        sleep.assert_any_call(2)
        request = send.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.get_header("Authorization"), "test-only")
        self.assertEqual(request.full_url, "https://api.indstocks.com/market/instruments?source=index")

    def test_denied(self):
        client = Client("test-only")
        with patch.object(client.opener, "open", side_effect=HTTPError("", 401, "", {}, None)) as send:
            with self.assertRaises(FetchError):
                client.get("instruments", {})
        send.assert_called_once()
