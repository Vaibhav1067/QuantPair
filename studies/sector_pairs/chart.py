"""Draw equity.svg from daily_returns.csv (no plotting library needed)."""
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
W, H, L, R, T, B = 860, 360, 56, 150, 46, 34
ARMS = {"fdr": ("FDR-selected", "#111111"), "raw": ("Raw p < 0.05", "#B8862B")}


def main() -> None:
    r = pd.read_csv(HERE / "daily_returns.csv", index_col="date", parse_dates=True)
    c = ((1 + r).cumprod() - 1) * 100
    lo, hi = int(c.min().min() // 2 * 2), int(-(-c.max().max() // 2) * 2)
    x = lambda i: L + i / (len(c) - 1) * (W - L - R)  # noqa: E731
    y = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)  # noqa: E731
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Georgia, serif" font-size="13">',
         f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>',
         f'<text x="{L}" y="24" font-size="16" fill="#111111">Cumulative net return, out of sample (%)</text>']
    for v in range(lo, hi + 1, 2):
        grid = "#777777" if v == 0 else "#E4E4E4"
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{grid}"/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" text-anchor="end" fill="#555">{v}</text>')
    for yr in range(c.index[0].year + 1, c.index[-1].year + 1, 2):
        s.append(f'<text x="{x(c.index.searchsorted(pd.Timestamp(yr, 1, 1))):.1f}" y="{H - 10}" '
                 f'text-anchor="middle" fill="#555">{yr}</text>')
    ends = {k: y(c[k].iloc[-1]) for k in ARMS}
    top = min(ends, key=ends.get)
    gap = max(0.0, 18 - abs(ends["fdr"] - ends["raw"])) / 2  # keep the end labels apart
    for k, (name, color) in ARMS.items():
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(c[k]) if i % 3 == 0 or i == len(c) - 1)
        s.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6"/>'
                 f'<text x="{W - R + 8}" y="{ends[k] + 4 + (-gap if k == top else gap):.1f}" fill="{color}">'
                 f'{name} {c[k].iloc[-1]:+.1f}%</text>')
    (HERE / "equity.svg").write_text("\n".join([*s, "</svg>"]) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
