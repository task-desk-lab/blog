#!/usr/bin/env python3
"""T6 (plan company/affiliate_growth_plan_20261203.md): find articles whose exact model is
offered as a Rakuten Furusato Nozei (hometown tax) return gift.

For each indexable 家電・PC article (live min price >= 5,000 yen, not stationery):
  1. take the model token (letters+digits, e.g. WSR-5400AX6P) from product_name /
     the rakuten_live keyword; articles without one are skipped (cannot prove "same model")
  2. Rakuten Ichiba Item Search API, keyword "ふるさと納税 <model>"
  3. keep items sold by a municipality shop (shopCode f<6 digits>-...) whose name contains
     the model token (hyphen/case-insensitive) and no accessory word
Writes data/furusato.json = {slug: {url (affiliate), name, price, shop, fetched}} and
prints the count. Excluded slugs (judged groups) are passed with --exclude-file (json list).

NOTE (2026-12-03 run): token matching alone gives false positives (generic tokens such as
100W / C1000, and variants such as ZE3000 SV or EOS R5 Mark II). The published data/furusato.json
was vetted by hand against each article's own model; re-vet before adding entries.

API access reuses short-video-factory/src/rakuten_live.py (GET only, 1 req / 1.5 s).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVF = Path.home() / "workspace" / "short-video-factory"
sys.path.insert(0, str(SVF / "src"))
import rakuten_live as rl  # noqa: E402  (module has a __main__ guard; api() is a GET)

STATIONERY = re.compile(r"ペン|ノート|手帳|ルーズリーフ|万年筆|消しゴム|修正テープ|マーカー|蛍光|"
                        r"ステープラー|ハサミ|バインダー|クリップボード|テープカッター|穴あけ|ペンケース|"
                        r"筆記|方眼|ファイル|付箋|のり")
MUNI_SHOP = re.compile(r"^f\d{6}-")
ACCESSORY = [w for w in rl.ACCESSORY_WORDS if w != "用"] + ["セット品", "中古", "アウトレット", "整備済"]


def norm(s: str) -> str:
    return re.sub(r"[\s\-_/・]", "", unicodedata.normalize("NFKC", s or "").lower())


def model_token(*texts: str) -> str | None:
    best = None
    for t in texts:
        for m in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{2,}[A-Za-z0-9]", unicodedata.normalize("NFKC", t or "")):
            if re.search(r"[A-Za-z]", m) and re.search(r"\d", m) and len(norm(m)) >= 4:
                if not best or len(m) > len(best):
                    best = m
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude-file", default="")
    ap.add_argument("--out", required=True, help="candidate file; never data/furusato.json directly")
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    rl.load_env_shared()
    exclude = set(json.loads(Path(a.exclude_file).read_text())) if a.exclude_file else set()
    live = json.loads((ROOT / "data" / "rakuten_live.json").read_text())
    arts = rl.collect_articles(None)
    out, report = {}, []
    scanned = 0
    for path, fm in arts:
        slug = fm["slug"]
        cat = fm.get("categories", "")
        lv = live.get(slug) or {}
        price = lv.get("min_price") or 0
        if slug in exclude or STATIONERY.search(cat) or price < 5000:
            continue
        tok = model_token(fm.get("product_name", ""), lv.get("keyword", ""))
        if not tok:
            report.append({"slug": slug, "status": "no_model"})
            continue
        scanned += 1
        r = rl.api({"keyword": f"ふるさと納税 {tok}", "hits": 30, "sort": "standard"})
        if r.get("error"):
            report.append({"slug": slug, "status": f"api_error {r.get('error')}"})
            continue
        hits = []
        for it in (x["Item"] for x in r.get("Items", [])):
            name = it.get("itemName", "")
            if not MUNI_SHOP.match(it.get("shopCode", "")):
                continue
            if norm(tok) not in norm(name):
                continue
            pn = norm(fm.get("product_name", ""))
            if any(w in name and norm(w) not in pn for w in ACCESSORY):
                continue
            hits.append(it)
        report.append({"slug": slug, "model": tok, "status": "hit" if hits else "none",
                       "n": len(hits), "names": [h["itemName"][:70] for h in hits[:3]]})
        if hits:
            best = sorted(hits, key=lambda i: (-int(i.get("reviewCount") or 0), i["itemPrice"]))[0]
            out[slug] = {"model": tok, "name": best["itemName"][:90], "price": best["itemPrice"],
                         "shop": best.get("shopName", ""), "shop_code": best.get("shopCode", ""),
                         "url": best.get("affiliateUrl") or best.get("itemUrl"),
                         "fetched": date.today().isoformat()}
        print(f"{slug}: {tok} -> {len(hits)}", flush=True)
    print(f"scanned {scanned} articles with a model token, matched {len(out)}")
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    if a.report:
        Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
