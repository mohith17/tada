# NIFTY and SENSEX data tracker

We want a repeatable record of what an F&O trader could see at a given time. Our first milestone is a paired capture for NIFTY 50 (NSE) and SENSEX (BSE). Keep the original provider fields. Analysis, signals and trading are outside this phase.

## What we need

|Priority|Data|INDstocks source|Progress|
|---|---|---|---|
|Core|Spot ID, last price, daily OHLC and previous close|[Index master](https://api-docs.indstocks.com/instruments/) and [full quotes](https://api-docs.indstocks.com/MarketQuote/) using NIDX or BIDX|Authenticated sample captured|
|Core|Expiry calendar, current futures IDs, symbols and lot sizes|[Expiries and FUTIDX search](https://api-docs.indstocks.com/contracts/)|Authenticated sample captured|
|Core|Strike, call and put IDs, prices, volume, OI, previous OI, best bid/ask and sizes|[Option chain](https://api-docs.indstocks.com/utility/#option-chain) for one listed expiry per index|Authenticated sample captured|
|Core|Provider IV (%) and delta, gamma, theta, vega per leg|Same chain response, no local calculation|Authenticated sample captured|
|Core|Futures and options quotes, OI where available, five bid/ask levels and quantities|[Full quotes and five-level depth](https://api-docs.indstocks.com/MarketQuote/#get-market-depth) using NFO or BFO|Partial, see below|
|Core|OHLCV for spot and selected active contracts|[Historical candles](https://api-docs.indstocks.com/historicalData/) starting with one-minute bars|Authenticated sample captured|
|Reference|Lot and tick sizes, strike and expiry metadata|F&O master CSV, refresh each trading day|Authenticated sample captured|
|Later|Expired contract history|Expired search and candles by trading symbol. Exchange IDs can be reused.|Planned|
|Later|Intraday OI and depth history|Archive repeated snapshots or [WebSocket updates](https://api-docs.indstocks.com/Websockets/). Candles alone lack OI and depth.|Planned|

## What “levels” means here

- A chain gives one best bid and ask per option. Strike count is a separate setting, up to 50 strikes either side of ATM.
- A contract quote can include a five-level book. A spot index has no order book. Verify actual populated levels during trading hours, especially for thin contracts.
- Deeper books and any account-specific entitlements remain unconfirmed. Price support and resistance levels belong to future analysis.

## Acceptance checklist

- [x] Verify both exact index names and IDs against the live CSV. Exclude BANKNIFTY, SENSEX 50 and other variants.
- [ ] Match the nearest listed expiry and a monthly future on each exchange against the broker screen. Weekly options need not have matching futures.
- [ ] Compare one liquid call, put and future per index during market hours. Verify timestamp freshness, price, depth, OI and units. Treat omitted fields as unknown, never silently zero.
- [ ] Check one completed session of one-minute candles against the trading calendar. Record gaps, null windows, duplicate timestamps and missing codes.
- [ ] Repeat after token rotation and expiry rollover. Confirm data retention and redistribution rights before offering a product to other users.

## Authenticated check · 28 December 2026 IST, outside market hours

- The index CSV returned NSE NIFTY 50 (40000001) and BSE SENSEX (40000006). The nearest expiries were 29 and 31 December respectively. These are observations, never configuration defaults.
- Three strikes per side produced 36 of 36 quotes across the two indices, six futures and 28 option legs. Both chains contained OI, previous OI, IV, volume and Greeks fields. Field presence does not establish freshness or accuracy.
- SENSEX option IDs were blank in the chain. The F&O master matched all 42 legs in the wider capture. Full quotes returned 91 of 92 codes, with the 81200 SENSEX call unavailable. Keep that run partial.
- Five depth levels came back for a NIFTY call, put and future. All three SENSEX books were empty. Retest both exchanges in an open session before drawing conclusions about BFO coverage.
- For 24 December 2026, each spot index and one call, put and future per exchange returned 375 distinct consecutive one-minute timestamps from 09:15 through 15:29 IST. The provider included 15:30 when passed that exact end, so the client requests one millisecond before each exclusive boundary. Calendar reconciliation is still pending.
