#!/usr/bin/env python3
"""
Yahoo Finance daily scraper for the watchlist.

Pulls:
  - Last price (regularMarketPrice / previousClose fallback)
  - Front-month ATM implied volatility from the options chain
  - Sector (when available)

Strategy:
  1. Try yfinance high-level API first (it wraps Yahoo's public JSON endpoints).
  2. If that fails on a ticker, fall back to direct HTTP against query1.finance.yahoo.com
     with a real User-Agent.

Writes:  ticker_data.json next to this script.
Reads:   tickers.txt from the user's workspace folder.
"""
import json, sys, time, math, datetime, statistics, urllib.request
from pathlib import Path

try:
    import yfinance as yf
    HAS_YF = True
except Exception:
    HAS_YF = False

OUT_DIR    = Path(__file__).resolve().parent
TICKERS_FP = Path("/sessions/beautiful-practical-cray/mnt/My Senior Analyst/tickers.txt")
OUT_FP     = OUT_DIR / "ticker_data.json"

# Tickers Yahoo lists under a different symbol than the user's list
SYMBOL_REMAP = {
    "FISV": "FI",      # Fiserv renamed to Fiserv Inc (ticker FI) in mid-2024
    "TSMC": "TSM",     # User listed TSMC; Yahoo lists Taiwan Semi as TSM (ADR)
}

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

def fetch_raw_quote(symbol):
    """Direct HTTP fallback. Returns dict with 'price' and 'previousClose'."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read())
    res = data.get("chart", {}).get("result")
    if not res: return None
    meta = res[0].get("meta", {})
    return {
        "price": meta.get("regularMarketPrice"),
        "previousClose": meta.get("chartPreviousClose") or meta.get("previousClose"),
        "currency": meta.get("currency"),
    }

def fetch_raw_options_iv(symbol):
    """Pull front-month options expiration, find ATM strike, take avg(call_iv, put_iv).
       Returns annualized IV as float, or None if unavailable."""
    url = f"https://query2.finance.yahoo.com/v7/finance/options/{symbol}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
        opt = data.get("optionChain", {}).get("result", [])
        if not opt: return None
        quote = opt[0].get("quote", {})
        spot  = quote.get("regularMarketPrice") or quote.get("previousClose")
        options = opt[0].get("options", [])
        if not options or not spot: return None
        calls = options[0].get("calls", [])
        puts  = options[0].get("puts",  [])
        # Find call closest to ATM with a non-null IV
        def closest_iv(rows, spot):
            best = None
            for row in rows:
                K = row.get("strike"); iv = row.get("impliedVolatility")
                if K is None or iv is None or iv <= 0: continue
                d = abs(K - spot)
                if best is None or d < best[0]: best = (d, iv)
            return best[1] if best else None
        c_iv = closest_iv(calls, spot)
        p_iv = closest_iv(puts, spot)
        ivs = [x for x in (c_iv, p_iv) if x]
        return statistics.mean(ivs) if ivs else None
    except Exception:
        return None

def load_tickers():
    raw = TICKERS_FP.read_text().strip().splitlines()
    return [t.strip().upper() for t in raw if t.strip()]

def pull_one(user_ticker):
    yahoo_symbol = SYMBOL_REMAP.get(user_ticker, user_ticker)
    price = None
    prev_close = None
    iv = None
    sector = None
    source = "yfinance" if HAS_YF else "raw"

    # ----- Try yfinance first -----
    if HAS_YF:
        try:
            tk = yf.Ticker(yahoo_symbol)
            info = tk.fast_info  # lightweight - no extra calls
            price = info.get("last_price") or info.get("regularMarketPrice")
            prev_close = info.get("previous_close")
            # Best-effort sector
            try:
                long_info = tk.info
                sector = long_info.get("sector") or long_info.get("industry")
            except Exception:
                pass
            # Options IV from front-month
            try:
                exp_list = tk.options
                if exp_list:
                    chain = tk.option_chain(exp_list[0])
                    spot = price or prev_close
                    if spot:
                        def closest(df):
                            df = df.dropna(subset=["impliedVolatility"])
                            if df.empty: return None
                            idx = (df["strike"] - spot).abs().idxmin()
                            return float(df.loc[idx, "impliedVolatility"])
                        c_iv = closest(chain.calls)
                        p_iv = closest(chain.puts)
                        ivs = [x for x in (c_iv, p_iv) if x and x > 0]
                        if ivs: iv = sum(ivs)/len(ivs)
            except Exception:
                pass
        except Exception as e:
            source = "raw"

    # ----- Fallback: raw HTTP -----
    if price is None:
        source = "raw"
        q = fetch_raw_quote(yahoo_symbol)
        if q:
            price = q["price"]; prev_close = q["previousClose"]
    if iv is None:
        iv2 = fetch_raw_options_iv(yahoo_symbol)
        if iv2: iv = iv2

    return {
        "user_ticker": user_ticker,
        "yahoo_symbol": yahoo_symbol,
        "price": price,
        "previous_close": prev_close,
        "iv": iv,
        "sector": sector,
        "source": source,
    }

def main():
    tickers = load_tickers()
    print(f"[fetch_yahoo] {len(tickers)} tickers from {TICKERS_FP}")
    results = []
    for i, tk in enumerate(tickers, 1):
        print(f"  [{i:>2}/{len(tickers)}] {tk:5} ", end="", flush=True)
        try:
            r = pull_one(tk)
        except Exception as e:
            r = {"user_ticker": tk, "error": str(e)}
        if r.get("price") is None:
            print(f"FAIL  ({r.get('error') or 'no price'})")
        else:
            print(f"price=${r['price']:.2f}  iv={r['iv']*100 if r.get('iv') else float('nan'):.1f}%  src={r['source']}")
        results.append(r)
        time.sleep(0.25)  # be polite to Yahoo

    out = {
        "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "tickers": results,
    }
    OUT_FP.write_text(json.dumps(out, indent=2))
    print(f"\nWrote {OUT_FP}")
    # quick stats
    ok = [r for r in results if r.get("price")]
    print(f"  Success: {len(ok)}/{len(results)}")
    iv_ok = [r for r in results if r.get("iv")]
    print(f"  With IV: {len(iv_ok)}/{len(results)}")

if __name__ == "__main__":
    main()
