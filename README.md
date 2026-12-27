# tada

We're building an analysis agent for NIFTY 50 and SENSEX futures and options. The first step is collecting reliable market data from [INDstocks Flash API](https://api-docs.indstocks.com/getting-started/). See [DATA.md](DATA.md) for required fields, market depth, coverage and open checks.

This branch only makes GET requests to market data endpoints. It performs no analysis, sends no orders and needs no running service. Each command captures a single run. The requests within a snapshot happen sequentially.

## Run from the repository root

Use Python 3.11+ with the system time zone database (tested on Linux with Python 3.12). No pip installs are needed.

```sh
python -m unittest -v
python -m tada --help
```

### Connect your account

1. On the [Access Tokens page](https://www.indmoney.com/app/api-trading/access-tokens), use **New Token**. The TradingView webhook is for orders. [INDstocks documents](https://api-docs.indstocks.com/Users/) that read-only requests need no whitelisted static IP.
2. Store the raw token as the cloud secret **INDSTOCKS_ACCESS_TOKEN** for **api.indstocks.com**. Keep it private as it may also authorize trades. Never paste it into chat, code, Git or CLI arguments. No Bearer prefix, PIN or TOTP seed is needed.
3. Refresh the dashboard token at expiry (07:00 IST per the [FAQ](https://api-docs.indstocks.com/faq/)). Locally, use a hidden Bash prompt in a trusted terminal instead of a file.

```bash
read -rsp "INDstocks access token: " INDSTOCKS_ACCESS_TOKEN
echo
export INDSTOCKS_ACCESS_TOKEN
```

### Capture market data

```sh
# Reference files for both exchanges
python -m tada masters

# Both indices, nearest listed expiry per index, 10 strikes each side of ATM
python -m tada snapshot

# Single index, smaller chain, all current monthly futures
python -m tada snapshot --index SENSEX --strikes 3
```

The snapshot reads the index master itself. It saves the expiry list, futures search, chain and full quotes for spot and the returned contracts. If a chain omits contract IDs, the snapshot downloads the F&O master and requires a unique match on exchange, index, expiry, strike and side. Unresolved legs are flagged. To select a different listed expiry add `--expiry YYYY-MM-DD` with `--index NIFTY` or `--index SENSEX`. The chain supports 1–50 strikes per side. Run separate commands to capture multiple expiries.

### Capture five-level market depth

Use `python -m tada depth NFO_51011 BFO_1100001` with **current contract codes** from your snapshot in place of the examples. This requests just the books. A thin market may have fewer than five populated levels. An empty book is flagged. Spot indices have no depth.

### Fetch candles

Copy current codes from a snapshot's quotes query in its manifest. Use NIDX and BIDX for indices, NFO and BFO for active contracts. Example using the documented NIFTY 50 ID and an illustrative session in Indian Standard Time (end exclusive):

```sh
python -m tada history NIDX_40000001 --start 2026-08-18T09:15 --end 2026-08-18T15:30 --interval 1minute
python -m tada history --help
```

Pass multiple codes separated by spaces. The fetcher splits requests by five codes and by date, staying below the provider's per-interval range limits. Query times are milliseconds, returned candle times are seconds. Never reuse today's numeric contract IDs to look up expired instruments.

### Inspect a run

Each command prints its own Git-ignored directory under `data/raw/`. Original successful CSV or JSON bodies are stored with a manifest of endpoints, parameters, UTC receipt times, status and issues. A receipt time is not an exchange timestamp. Keep raw files private.

- **complete** means the requested responses arrived without detected gaps. Check field completeness and freshness separately using [DATA.md](DATA.md).
- **partial** means missing codes, legs, empty windows or provider errors. Inspect the saved files before retrying. Holidays can yield empty windows.
- **failed** means the request or validation stopped. Earlier saved responses remain available. An interrupted capture can stay **running**.

Partial and failed runs exit nonzero. Run one collector at a time. Each process spaces requests at least 250 ms apart and retries transient errors up to twice. [Provider limits](https://api-docs.indstocks.com/conventions/#rate-limiting) apply across clients (5/s and 100,000/day per data or quote category). There is no shared quota counter or automatic scheduler. After local use, run `unset INDSTOCKS_ACCESS_TOKEN`.
