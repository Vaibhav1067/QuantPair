# BUILD_STATUS

## Done (2026-10-13)
- Engine: data validation, Engle–Granger discovery with Benjamini–Hochberg FDR, static/rolling/Kalman hedges, signals, two-leg event-driven backtester, risk (VaR/ES, regimes, stress), walk-forward (parallel + cached), robustness grid, ML reversion filter, trend-cointegration option.
- Data providers: Yahoo (no key), Alpaca (history + live quotes), Finnhub (live quotes). Keys stay server-side, masked in responses, optionally saved to a gitignored `.env`.
- API: FastAPI layer over the engine (`api/server.py`), including `/api/live` for the live spread monitor.
- Web: Next.js landing page (globe, real walk-forward figure, findings) and a 9-page terminal (Overview, Discovery, Strategy, Backtest, Live, Risk, Walk-forward, Reports, Data) with custom SVG charts, headline numbers, mobile menu and loading skeletons.

## Verification (2026-12-04)
- pytest 67 passed + 2 live-key tests skipped (no keys); Playwright browser tests 2/2, ruff clean, ESLint clean, `next build` OK, npm audit 0.
- `docker compose up --build` serves API + web; data load and discovery verified in containers.
- CI (GitHub Actions) runs ruff, pytest, eslint, next build, npm audit and the Playwright browser tests; green on main.
- Live provider calls are tested against mocked HTTP; real-key tests exist but need keys to run.

## Added 2026-12-04
- Johansen trace test and a long-run-variance CUSUM break test per pair (optional eligibility gates).
- Survivorship: warning on every backtest + "Delisting" stress scenario.
- Costs: volatility-scaled slippage per leg, per-ticker hard-to-borrow fees.
- API: per-browser session state (LRU-capped), walk-forward as a background job with progress.
- Streamlit UI removed; MIT license; Docker; README screenshots + tour GIF.

## Added 2026-12-05
- Johansen critical values calibrated by simulation (statsmodels' tabulated ones over-reject ~13-23%).
- Offline synthetic demo dataset with known answers (Data -> Load demo data).
- Playwright browser tests (landing; demo -> discovery -> walk-forward), run in CI.
- api/server.py split into api/state.py + api/routes/{data,research,validation,reports}.py.
- Pre-registered sector pairs study (studies/sector_pairs): not supported, net Sharpe -0.23.
- Fonts bundled in web/app/fonts; Dependabot grouped monthly.
- Forward paper trading (studies/paper_trading): built, then stopped on 2026-12-29 before any forward session (user decision).
- Live demo on Vercel since 2026-12-31: https://quantpair-six.vercel.app (projects `quantpair` and `quantpair-api`, free plan, auto-deploy from main; see deploy/README.md).

## Notes
- The local git login cannot push .github/workflows changes (no `workflow` scope); merge those PRs on GitHub.
- Windows npm drops Linux-only lockfile entries (@emnapi/*). After changing web deps on Windows,
  regenerate the lock in Linux (Docker node:22-alpine `npm install --package-lock-only`) or CI's npm ci fails.

## Decisions
- Price field: adjusted close only. Execution at close t+lag (lag ≥ 1).
- Fixed Engle–Granger orientation; BH over all tested pairs.
- Kalman spread uses the prior (one-step-ahead) state; live z uses only loaded daily closes.
- ML hyper-parameters are fixed (no tuning on validation).

## Outstanding / ideas
- Verify Alpaca/Finnhub with real keys.
- AWS setup in deploy/ is an unused alternative; its Docker files have never been run.

## Resume
```
.\.venv\Scripts\Activate.ps1
python -m pytest -q
python -m uvicorn api.server:app --port 8000
npm --prefix web run dev
```
