#!/usr/bin/env python3
"""T2 (company/affiliate_growth_plan_20261203.md): draft compare_box front matter for the 10
treated articles in tools/t2_groups_20261203.json. Writes a draft JSON only; applying it to the
articles is the 12/14-week deploy (after T0).

Candidates per article: same-category indexable reviews outside the judged groups (prune
treat/control, 11/9 fixes, T2 control; other T2 treated articles are allowed), Rakuten new-item price >= 5,000 yen shown only when
near the candidate's own price (hub_rebuild_t3.price_ok). At least one candidate must be within
+-50% of the article's price (same price band); 2-3 rows. Complaint counts reuse the T3 rules
(complete, title-verified snapshots; ★3-or-lower reviews). reason = one line saying how rows
were ordered.
Usage: ~/workspace/short-video-factory/.venv/bin/python tools/t2_compare_box.py [--out PATH]
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import hub_rebuild_t3 as h  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "tools" / f"t2_compare_draft_{date.today():%Y%m%d}.json"))
    a = ap.parse_args()
    h.rl.load_env_shared()
    groups0 = json.loads((ROOT / "tools" / "t2_groups_20261203.json").read_text())
    # other treated articles may appear in a box (they are all treated); controls never do
    ex = h.excluded() - {x["slug"] for x in groups0["treat"]}
    live = json.loads((ROOT / "data" / "rakuten_live.json").read_text())
    checks = json.loads(h.CHECK_FILE.read_text()) if h.CHECK_FILE.exists() else {}
    groups = json.loads((ROOT / "tools" / "t2_groups_20261203.json").read_text())
    pages = {}
    for p in (ROOT / "content" / "reviews").glob("*.md"):
        f, _ = h.front(p)
        pages[f.get("slug") or p.stem] = f
    out = {}
    for t in groups["treat"]:
        me = pages[t["slug"]]
        cat = (me.get("categories") or [""])[0]
        my_price = h.new_price(live.get(t["slug"]))
        my_price = my_price if h.price_ok(my_price, me) else (float(me.get("price_jpy") or 0) or None)
        names = [f["product_name"] for f in pages.values() if cat in (f.get("categories") or []) and f.get("product_name")]
        rows = []
        for s, f in pages.items():
            if s == t["slug"] or s in ex or f.get("hub") or f.get("noindex") or not f.get("rakuten_url"):
                continue
            if cat not in (f.get("categories") or []):
                continue
            price = h.new_price(live.get(s))
            if not h.price_ok(price, f) or price < 5000:
                continue
            row = {"slug": s, "price": price, "band": bool(my_price and 0.5 * my_price <= price <= 1.5 * my_price),
                   "complaints": [], "low": None, "n": None}
            ref, key, snap = h.snapshot_for(f)
            if snap and len(snap.get("reviews") or []) >= h.MIN_REVIEWS \
                    and len(snap["reviews"]) >= int(snap.get("total_count") or 0) \
                    and h.verify_item(ref, key, f["product_name"], [n for n in names if n != f["product_name"]], checks):
                row["complaints"] = [list(x) for x in h.classify(snap["reviews"])[:2]]
                row["n"] = len(snap["reviews"])
                row["low"] = sum(1 for r in snap["reviews"] if int(r.get("rating") or 5) <= 3)
            rows.append(row)
        band = sorted([r for r in rows if r["band"]], key=lambda r: (r["n"] is None, r["price"]))
        other = sorted([r for r in rows if not r["band"]], key=lambda r: (r["n"] is None, -r["price"]))
        pick = band[:2] + other[: max(0, 3 - len(band[:2]))]
        out[t["slug"]] = {
            "status": "ok" if band and len(pick) >= 2 else "no same-band candidate (box not shown)",
            "my_price": my_price,
            "compare_box": {"reason": "同じカテゴリの候補を、同価格帯を先に、楽天の新品最安値の安い順で並べた",
                            "date": date.today().isoformat(), "items": pick[:3]},
        }
        print(t["slug"], out[t["slug"]]["status"], [(r["slug"], r["price"], r["band"]) for r in pick[:3]])
    h.CHECK_FILE.write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n")
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
