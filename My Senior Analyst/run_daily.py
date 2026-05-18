#!/usr/bin/env python3
"""
SENIOR ANALYST DESK - One-shot daily runner (macOS / Windows / Linux)

What this does, every time you run it:
  1. Reads tickers.txt from the same folder as this script
  2. Uses yfinance to pull current price + front-month ATM implied-vol for each ticker
  3. Computes Black-Scholes for short-call (CC) and short-put (CSP) at conservative delta (0.25)
  4. Writes ticker_data.json + options_data.json (raw outputs)
  5. Splices the new DATA block into senior_analyst_dashboard.html in place
  6. Updates the "Prices fetched" timestamp in the dashboard header

Run it daily with:
  - macOS / Linux:  ./run_daily.sh        (or: python3 run_daily.py)
  - Windows:        run_daily.bat         (or: python run_daily.py)
  - Schedule it:    see README.md         (launchd / cron / Task Scheduler)

First-time setup:
  pip install -r requirements.txt
"""
import math, json, re, sys, time, statistics, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
TICKERS_FP = HERE / "tickers.txt"
TICKER_OUT = HERE / "ticker_data.json"
OPTIONS_OUT = HERE / "options_data.json"
HTML_FP    = HERE / "senior_analyst_dashboard.html"

# Yahoo symbol overrides (user's listing -> Yahoo's listing)
SYMBOL_REMAP = {
    "FISV": "FI",     # Fiserv renamed
    "TSMC": "TSM",    # ADR
    # UA is also UAA on Yahoo, but UA still resolves
}

# ===================== Pricing =====================
def _N(x): return 0.5*(1.0+math.erf(x/math.sqrt(2.0)))
def bs_call(S,K,T,r,s):
    if T<=0 or s<=0: return max(S-K,0.0)
    d1=(math.log(S/K)+(r+0.5*s*s)*T)/(s*math.sqrt(T)); d2=d1-s*math.sqrt(T)
    return S*_N(d1)-K*math.exp(-r*T)*_N(d2)
def bs_put(S,K,T,r,s):
    if T<=0 or s<=0: return max(K-S,0.0)
    d1=(math.log(S/K)+(r+0.5*s*s)*T)/(s*math.sqrt(T)); d2=d1-s*math.sqrt(T)
    return K*math.exp(-r*T)*_N(-d2)-S*_N(-d1)
def delta_call(S,K,T,r,s):
    if T<=0 or s<=0: return 1.0 if S>K else 0.0
    d1=(math.log(S/K)+(r+0.5*s*s)*T)/(s*math.sqrt(T)); return _N(d1)
def delta_put(S,K,T,r,s):
    if T<=0 or s<=0: return -1.0 if S<K else 0.0
    d1=(math.log(S/K)+(r+0.5*s*s)*T)/(s*math.sqrt(T)); return _N(d1)-1.0

def strike_step(p):
    if p < 25:  return 0.5
    if p < 100: return 1.0
    if p < 200: return 2.5
    if p < 500: return 5.0
    return 10.0
def round_to_step(x, step): return round(x/step)*step

def days_to_friday():
    """Return calendar days from now (in ET) to this coming Friday's market close."""
    now = datetime.datetime.now()
    # 4 = Friday (Monday=0)
    days_ahead = (4 - now.weekday()) % 7
    if days_ahead == 0 and now.hour >= 16:  # past Fri close -> next Fri
        days_ahead = 7
    if days_ahead == 0:
        days_ahead = 0.5  # same-day Fri morning ~0.5
    return max(0.5, days_ahead + 0.25)  # +0.25 fudge for end-of-day expiry

# ===================== yfinance fetch =====================
def fetch_prices_and_iv(tickers):
    try:
        import yfinance as yf
    except ImportError:
        print("ERROR: yfinance not installed. Run: pip install yfinance pandas")
        sys.exit(1)

    results = []
    for user_tk in tickers:
        yahoo_tk = SYMBOL_REMAP.get(user_tk, user_tk)
        rec = {"user_ticker": user_tk, "yahoo_symbol": yahoo_tk,
               "price": None, "iv": None, "previous_close": None,
               "sector": "", "note": "", "source": "yfinance"}
        try:
            yt = yf.Ticker(yahoo_tk)
            # Price (fast_info avoids the slow .info call)
            fi = yt.fast_info
            price = getattr(fi, "last_price", None) or fi.get("last_price")
            prev  = getattr(fi, "previous_close", None) or fi.get("previous_close")
            rec["price"] = float(price) if price else None
            rec["previous_close"] = float(prev) if prev else None

            # Compute intraday move
            if rec["price"] and rec["previous_close"]:
                move = (rec["price"] - rec["previous_close"]) / rec["previous_close"] * 100
                rec["note"] = f"{move:+.2f}% day"

            # Option-chain ATM implied vol (front-month expiry)
            try:
                exps = yt.options
                if exps:
                    chain = yt.option_chain(exps[0])
                    spot = rec["price"] or rec["previous_close"]
                    if spot:
                        def closest_atm_iv(df):
                            df2 = df.dropna(subset=["impliedVolatility"])
                            if df2.empty: return None
                            idx = (df2["strike"] - spot).abs().idxmin()
                            return float(df2.loc[idx, "impliedVolatility"])
                        c_iv = closest_atm_iv(chain.calls)
                        p_iv = closest_atm_iv(chain.puts)
                        ivs = [x for x in (c_iv, p_iv) if x and 0 < x < 5]
                        if ivs:
                            rec["iv"] = round(statistics.mean(ivs), 3)
            except Exception as e:
                pass  # IV optional

            # Sector from info (cached - costs an extra call but only once per run)
            try:
                info = yt.info
                rec["sector"] = info.get("sector") or info.get("industry") or ""
            except Exception:
                pass

            print(f"  {user_tk:5} price=${rec['price']:.2f}" +
                  (f"  iv={rec['iv']*100:.1f}%" if rec['iv'] else "  iv=N/A") +
                  f"  ({rec['note']})")
        except Exception as e:
            rec["note"] = f"ERROR: {e}"
            print(f"  {user_tk:5} FAILED: {e}")

        results.append(rec)
        time.sleep(0.20)  # be polite to Yahoo
    return results

# ===================== Strike search =====================
R   = 0.040
TGT_D = 0.25
TGT_ROC = 0.010
TOL = 0.002

def find_strike(S, sigma, T, want_d, side):
    step = strike_step(S)
    best_K, best_diff = None, 1e9
    if side == "call":
        K = round_to_step(S, step)
        for _ in range(200):
            d = delta_call(S, K, T, R, sigma)
            if abs(d - want_d) < best_diff:
                best_diff = abs(d - want_d); best_K = K
            K += step
            if d < 0.02: break
    else:
        K = round_to_step(S, step)
        for _ in range(200):
            d = abs(delta_put(S, K, T, R, sigma))
            if abs(d - want_d) < best_diff:
                best_diff = abs(d - want_d); best_K = K
            K -= step
            if K <= step or d < 0.02: break
    return best_K

# ===================== Build options table =====================
def build_options_table(tickers_data, dte_days):
    T = dte_days / 365.0
    rows = []
    for t in tickers_data:
        S = t.get("price"); sigma = t.get("iv")
        if not S or not sigma:
            print(f"  SKIP {t['user_ticker']} - missing price or iv")
            continue
        K_cc = find_strike(S, sigma, T, TGT_D, "call")
        K_csp= find_strike(S, sigma, T, TGT_D, "put")
        prem_cc = bs_call(S, K_cc, T, R, sigma); d_cc = delta_call(S, K_cc, T, R, sigma)
        prem_csp= bs_put(S, K_csp, T, R, sigma); d_csp= delta_put(S, K_csp, T, R, sigma)
        cap_cc = S*100; cap_csp = K_csp*100
        roc_cc = (prem_cc*100)/cap_cc; roc_csp = (prem_csp*100)/cap_csp
        rows.append({
            "ticker": t['user_ticker'], "spot": S, "iv": sigma,
            "sector": t.get("sector","") or "", "notes": t.get("note","") or "",
            "cc":  {"strike":K_cc,  "premium":prem_cc, "delta":d_cc,
                    "capital":cap_cc, "roc":roc_cc, "breakeven":S - prem_cc,
                    "fit": 5000 <= cap_cc <= 10000,
                    "in_band": abs(roc_cc-TGT_ROC) <= TOL},
            "csp": {"strike":K_csp, "premium":prem_csp,"delta":d_csp,
                    "capital":cap_csp,"roc":roc_csp,"breakeven":K_csp - prem_csp,
                    "fit": 5000 <= cap_csp <= 10000,
                    "in_band": abs(roc_csp-TGT_ROC) <= TOL},
        })
    return rows

# ===================== JS data block =====================
def emit_js(rows, fetched_at, source, dte_days):
    def n(x,d=2): return f"{x:.{d}f}"
    lines = []
    for r in rows:
        notes = (r['notes'] or '').replace('"', '\\"')
        sector = (r['sector'] or '').replace('"', '\\"')
        lines.append(
            "    {ticker:\""+r['ticker']+"\",spot:"+n(r['spot'])+",iv:"+n(r['iv'],3)+
            ",sector:\""+sector+"\",notes:\""+notes+"\","+
            "\n      cc:{K:"+n(r['cc']['strike'])+",prem:"+n(r['cc']['premium'],3)+
                ",d:"+n(r['cc']['delta'],3)+",cap:"+n(r['cc']['capital'],0)+
                ",roc:"+n(r['cc']['roc'],4)+",be:"+n(r['cc']['breakeven'])+"},"+
            "\n      csp:{K:"+n(r['csp']['strike'])+",prem:"+n(r['csp']['premium'],3)+
                ",d:"+n(r['csp']['delta'],3)+",cap:"+n(r['csp']['capital'],0)+
                ",roc:"+n(r['csp']['roc'],4)+",be:"+n(r['csp']['breakeven'])+"}},"
        )
    today = datetime.date.today().isoformat()
    fri = (datetime.date.today() + datetime.timedelta(days=int(dte_days))).isoformat()
    return ("const DATA = {\n"
            f"  as_of: \"{today}\", expiry: \"{fri}\", dte_days: {dte_days},\n"
            f"  fetched_at: \"{fetched_at}\",\n"
            f"  source: \"{source}\",\n"
            "  rows: [\n" + "\n".join(lines) + "\n  ],\n};\n")

# ===================== HTML splice =====================
def splice_into_html(html_path, new_js, fetched_at_human):
    if not html_path.exists():
        print(f"  WARN: {html_path} does not exist, skipping HTML update")
        return
    html = html_path.read_text(encoding='utf-8')
    # Replace DATA block
    new_html, n_data = re.subn(r'const DATA = \{.*?\n\};', new_js.rstrip(), html, count=1, flags=re.DOTALL)
    if n_data == 0:
        print("  WARN: DATA block not found in HTML, skipping")
        return
    # Update "Prices fetched:" timestamp
    new_html, n_ts = re.subn(
        r'(<b>Prices fetched:</b>)[^<]*',
        rf'\g<1> {fetched_at_human}',
        new_html, count=1)
    html_path.write_text(new_html, encoding='utf-8')
    print(f"  Updated HTML: DATA block replaced ({n_data}), timestamp updated ({n_ts})")

# ===================== Main =====================
def main():
    if not TICKERS_FP.exists():
        print(f"ERROR: {TICKERS_FP} not found"); sys.exit(1)
    raw = TICKERS_FP.read_text(encoding="utf-8")
    tickers = [t.strip().upper() for t in raw.splitlines() if t.strip() and not t.strip().startswith("#")]
    print(f"[run_daily] {len(tickers)} tickers from {TICKERS_FP.name}")

    dte_days = days_to_friday()
    print(f"[run_daily] DTE to this Friday: {dte_days:.1f} days\n")

    print("=== Fetching prices + IVs from Yahoo via yfinance ===")
    fetched_at = datetime.datetime.now().isoformat(timespec='seconds')
    fetched_human = datetime.datetime.now().strftime("%a %b %d, %Y %I:%M %p")
    rows_raw = fetch_prices_and_iv(tickers)

    # Write raw ticker_data.json
    TICKER_OUT.write_text(json.dumps({
        "fetched_at": fetched_at,
        "source": "yfinance (Yahoo Finance API)",
        "tickers": rows_raw,
    }, indent=2), encoding="utf-8")
    ok = sum(1 for r in rows_raw if r.get("price"))
    iv_ok = sum(1 for r in rows_raw if r.get("iv"))
    print(f"\n  Wrote {TICKER_OUT.name} - {ok}/{len(rows_raw)} prices, {iv_ok}/{len(rows_raw)} IVs")

    print("\n=== Computing Black-Scholes ladders ===")
    options = build_options_table(rows_raw, dte_days)
    OPTIONS_OUT.write_text(json.dumps({
        "as_of": datetime.date.today().isoformat(),
        "fetched_at": fetched_at,
        "source": "yfinance",
        "dte_days": dte_days, "risk_free": R,
        "target_delta": TGT_D, "target_roc": TGT_ROC,
        "universe": options,
    }, indent=2), encoding="utf-8")
    print(f"  Wrote {OPTIONS_OUT.name} - {len(options)} options rows")

    # Show primary candidates
    primary_cc = sorted([o for o in options if o['cc']['fit']],
                       key=lambda o: abs(o['cc']['roc']-TGT_ROC))[:5]
    primary_csp= sorted([o for o in options if o['csp']['fit']],
                       key=lambda o: abs(o['csp']['roc']-TGT_ROC))[:5]
    print("\n=== Primary CSP candidates ($5K-$10K, sorted by 1% proximity) ===")
    for o in primary_csp:
        mark = "*" if o['csp']['in_band'] else " "
        print(f"  {mark} {o['ticker']:5} K=${o['csp']['strike']:>7.2f}  ROC={o['csp']['roc']*100:.2f}%  Cap=${o['csp']['capital']:,.0f}")
    print("=== Primary CC candidates ($5K-$10K) ===")
    for o in primary_cc:
        mark = "*" if o['cc']['in_band'] else " "
        print(f"  {mark} {o['ticker']:5} K=${o['cc']['strike']:>7.2f}  ROC={o['cc']['roc']*100:.2f}%  Cap=${o['cc']['capital']:,.0f}")

    print("\n=== Updating dashboard HTML ===")
    js_block = emit_js(options, fetched_at, "yfinance (Yahoo Finance API)", dte_days)
    splice_into_html(HTML_FP, js_block, fetched_human)

    print(f"\n[run_daily] Done. Open {HTML_FP.name} in a browser to view.")

if __name__ == "__main__":
    main()
