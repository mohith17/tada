# NIFTY and SENSEX data tracker

We want a repeatable record of what an F&O trader could see at a given time. Our first milestone is a paired capture for NIFTY 50 (NSE) and SENSEX (BSE). Keep the original provider fields. Analysis, signals and trading are outside this phase.

## What we need

|Priority|Data|INDstocks source|Progress|
|---|---|---|---|
|Core|Spot ID, last price, daily OHLC and previous close|[Index master](https://api-docs.indstocks.com/instruments/) and [full quotes](https://api-docs.indstocks.com/MarketQuote/) using NIDX or BIDX|Implemented, offline tested|
|Core|Expiry calendar, current futures IDs, symbols and lot sizes|[Expiries and FUTIDX search](https://api-docs.indstocks.com/contracts/)|Implemented, offline tested|
|Core|Strike, call and put IDs, prices, volume, OI, previous OI, best bid/ask and sizes|[Option chain](https://api-docs.indstocks.com/utility/#option-chain) for one listed expiry per index|Implemented, offline tested|
|Core|Provider IV (%) and delta, gamma, theta, vega per leg|Same chain response, no local calculation|Implemented, offline tested|
|Core|Futures and options quotes, OI where available, five bid/ask levels and quantities|[Full quotes and five-level depth](https://api-docs.indstocks.com/MarketQuote/#get-market-depth) using NFO or BFO|Implemented, offline tested|
|Core|OHLCV for spot and selected active contracts|[Historical candles](https://api-docs.indstocks.com/historicalData/) starting with one-minute bars|Implemented, offline tested|
|Reference|Lot and tick sizes, strike and expiry metadata|F&O master CSV, refresh each trading day|Implemented, offline tested|
|Later|Expired contract history|Expired search and candles by trading symbol. Exchange IDs can be reused.|Planned|
|Later|Intraday OI and depth history|Archive repeated snapshots or [WebSocket updates](https://api-docs.indstocks.com/Websockets/). Candles alone lack OI and depth.|Planned|

## What “levels” means here

- A chain gives one best bid and ask per option. Strike count is a separate setting, up to 50 strikes either side of ATM.
- A contract quote can include a five-level book. A spot index has no order book. Verify actual populated levels during trading hours, especially for thin contracts.
- Deeper books and any account-specific entitlements remain unconfirmed. Price support and resistance levels belong to future analysis.

## Acceptance checklist

- [ ] Verify both exact index names and IDs against the live CSV. Exclude BANKNIFTY, SENSEX 50 and other variants.
- [ ] Match the nearest listed expiry and a monthly future on each exchange against the broker screen. Weekly options need not have matching futures.
- [ ] Compare one liquid call, put and future per index during market hours. Verify timestamp freshness, price, depth, OI and units. Treat omitted fields as unknown, never silently zero.
- [ ] Check one completed session of one-minute candles against the trading calendar. Record gaps, null windows, duplicate timestamps and missing codes.
- [ ] Repeat after token rotation and expiry rollover. Confirm data retention and redistribution rights before offering a product to other users.

Current work is authenticated verification. The API host responded to a request without credentials and required authorization. Offline tests use synthetic data. No live samples have been verified yet. Update this file when a source, test result or requirement changes.
