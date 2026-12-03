#!/usr/bin/env python3
"""T3 (company/affiliate_growth_plan_20261203.md): rebuild the 15 "{category}-おすすめ" hubs
created 2026-09-06/07 as "選び方＋集計" hubs.

Per hub (URL kept):
  - title "{cat}おすすめ・選び方｜…" without 口コミ, no unsourced totals, no slogans, no first person
  - items = same-category indexable reviews that are NOT in a judged group
    (prune treat/control, the 4 articles fixed on 11/9, T2 treat/control)
  - each item: Rakuten new-item lowest price (data/rakuten_live.json, used/outlet rows and
    +-50% median outliers excluded) and the top-2 complaint categories with counts, computed
    here from the stored Rakuten review snapshot (short-video-factory
    data/generated/products/reviews/<shop>__<item>.json). No snapshot, fewer than 10 stored
    reviews, an unverifiable snapshot (item name does not match the product) or a snapshot older
    than 180 days -> no counts are printed.
  - use-case conclusions derived only from those numbers (cheapest new price, which items do not
    have a given complaint in their top 2)
  - contextual links to each spoke; a method box

Usage: python3 tools/hub_rebuild_t3.py [--dry-run] [--report out.json]
Needs the short-video-factory venv for the Rakuten API item check
(~/workspace/short-video-factory/.venv/bin/python).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
import sys
import unicodedata
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SVF = Path.home() / "workspace" / "short-video-factory"
sys.path.insert(0, str(SVF / "src"))
import product_reviews as pr  # noqa: E402
import rakuten_live as rl  # noqa: E402

TODAY = date.today()
HUBS = ["bluetoothスピーカー", "usbメモリ", "アクションカメラ", "コードレス掃除機", "コーヒーミル",
        "スキャナ", "ストレッチグッズ", "スピーカーフォン", "スマートウォッチ", "タブレット", "チェア",
        "ノートpc", "空気清浄機", "充電器", "電動昇降デスク"]
MAX_ITEMS = 7
MIN_REVIEWS = 10
MAX_AGE_DAYS = 180
CHECK_FILE = ROOT / "tools" / "t3_snapshot_check.json"

# Complaint categories: keyword match inside complaint sentences (see method box).
CATS = [
    ("初期不良・故障", ["壊れ", "故障", "初期不良", "不良品", "動かなくな", "電源が入らな", "反応しな", "動作しな", "使えなくな", "不具合"]),
    ("接続・認識", ["接続", "途切れ", "切断", "認識しな", "認識され", "ペアリング", "つながら", "繋がら", "Bluetooth", "Wi-Fi", "WiFi", "wifi"]),
    ("音質・聞こえ方", ["音質", "音割れ", "こもる", "こもっ", "ノイズ", "雑音", "音量", "聞こえ", "低音", "高音"]),
    ("動作音・うるささ", ["うるさ", "動作音", "騒音", "音が大き", "モーター音", "ファンの音", "振動"]),
    ("重さ・大きさ", ["重い", "重た", "重量", "大きい", "大き過ぎ", "大きすぎ", "かさば", "サイズ"]),
    ("装着感・座り心地", ["痛", "耳が", "フィット", "装着", "座面", "硬い", "固い", "蒸れ", "ムレ", "座り心地"]),
    ("設定・操作", ["設定", "操作", "使いにく", "使いづら", "分かりにく", "わかりにく", "説明書", "アプリ", "ボタン"]),
    ("バッテリー・充電", ["バッテリー", "充電", "電池"]),
    ("作り・質感", ["安っぽ", "チープ", "作りが", "質感", "傷", "ガタ", "ぐらつ", "グラつ", "歪", "汚れ"]),
    ("価格", ["値段", "価格", "高価", "高すぎ", "割高", "コスパ"]),
    ("におい", ["臭", "におい", "匂い", "ニオイ"]),
    ("性能・効果", ["吸わな", "吸引", "効果", "性能", "遅い", "速度", "弱い"]),
]
HINT = {
    "初期不良・故障": "保証期間と初期不良の交換条件を、買う店で先に確かめる",
    "接続・認識": "つなぐ機器やOSとの相性を、メーカーの対応表で先に確かめる",
    "音質・聞こえ方": "使う場面（通話・音楽・会議）を決めてから比べる",
    "動作音・うるささ": "使う時間帯と置き場所を決めてから比べる",
    "重さ・大きさ": "置き場所や持ち運び方を先に決め、寸法と重さを比べる",
    "装着感・座り心地": "体格や使う時間を先に決め、調整できる範囲を比べる",
    "設定・操作": "最初の設定に必要なもの（アプリ・アカウント）を先に確かめる",
    "バッテリー・充電": "1回の充電で使いたい時間と充電方法を先に決める",
    "作り・質感": "長く使うなら保証と交換部品の有無も見る",
    "価格": "同じ価格帯の候補と並べて、何に払うかを決める",
    "におい": "開封後すぐ使うなら、レビューのにおいの記述を読んでおく",
    "性能・効果": "期待する性能を数値（仕様）で決めてから比べる",
}
USED = re.compile(r"中古|アウトレット|訳あり|訳アリ|わけあり|箱破損|箱汚れ|箱つぶれ|展示品|展示処分|再生品|整備済|"
                  r"リファービッシュ|リユース|未使用品|開封品|ジャンク")


def front(path: Path) -> tuple[dict, str]:
    t = path.read_text(encoding="utf-8")
    _, fm, body = t.split("---", 2)
    return yaml.safe_load(fm) or {}, body


def excluded() -> set[str]:
    out = {"バッファロー-wi-fiルーター", "ドクターエア-ストレッチロール", "lamy-safari-万年筆", "lenovo-tab-m11-pro"}
    pg = json.loads((ROOT / "tools" / "prune_groups_20261130.json").read_text())
    out |= {x["slug"] for x in pg["treat"] + pg["control"]}
    t2 = json.loads((ROOT / "tools" / "t2_groups_20261203.json").read_text())
    out |= {x["slug"] for x in t2["treat"] + t2["control"]}
    return out


def new_price(entry: dict | None):
    """Display price per T0: clean block if present, else legacy top rows minus used/outlet."""
    if not entry or not entry.get("min_price"):
        return None
    c = entry.get("clean")
    if c:
        return c.get("min_price")
    for t in entry.get("top") or []:
        if not USED.search(f"{t.get('name', '')} {t.get('shop', '')}"):
            return t["price"]
    return None


def snapshot_for(fm: dict):
    try:
        ref = pr.parse_item_ref(fm.get("rakuten_url", ""))
    except ValueError:
        return None, None, None
    key = pr.item_key(ref)
    f = pr.CACHE_DIR / f"{key}.json"
    if not f.exists():
        return ref, key, None
    return ref, key, json.loads(f.read_text())


def _fetch_title(url: str) -> str | None:
    import gzip
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": pr.UA, "Accept-Encoding": "gzip"})
    raw = urllib.request.urlopen(req, timeout=25).read()
    try:
        raw = gzip.decompress(raw)
    except OSError:
        pass
    m = re.search(rb"charset=[\"']?([A-Za-z0-9_-]+)", raw[:4000])
    enc = m.group(1).decode().lower() if m else "utf-8"
    html = raw.decode("euc_jp" if "euc" in enc else enc, "ignore")
    t = re.search(r"<title>(.*?)</title>", html, re.S)
    return re.sub(r"\s+", " ", t.group(1)).strip() if t else None


def _has(tok: str, text: str) -> bool:
    if re.fullmatch(r"[a-z0-9]+", tok):
        return re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", text) is not None
    return tok in text


def title_matches(title: str, product_name: str, siblings: list[str]) -> bool:
    """Every product-name token must appear (ASCII tokens as whole words), no accessory word the
    name lacks, and no sibling article's distinguishing tokens (e.g. Pro2 vs Pro, Ultra Fit vs Ultra)."""
    t = rl.norm(title)
    toks = rl.tokens(product_name)
    if not toks:
        return False
    for tok in toks:
        if not (_has(tok, t) or rl.BRAND_ALIASES.get(tok, "\x00") in t):
            return False
    pn = rl.norm(product_name)
    for w in rl.ACCESSORY_WORDS + ["充電器", "バッテリー", "互換"]:
        if w != "用" and rl.norm(w) in t and rl.norm(w) not in pn:
            return False
    own = set(toks)
    for sib in siblings:
        extra = [x for x in rl.tokens(sib) if x not in own]
        if extra and all(_has(x, t) for x in extra):
            return False
    return True


def verify_item(ref: dict, key: str, product_name: str, siblings: list[str], checks: dict) -> bool:
    """The snapshot's item must be the product (item page <title> check, cached in CHECK_FILE)."""
    if key in checks:
        return checks[key]["ok"]
    try:
        title = _fetch_title(f"https://item.rakuten.co.jp/{ref['shop_code']}/{ref['item_code']}/")
    except Exception:  # noqa: BLE001
        title = None
    time.sleep(pr.SLEEP_SECONDS)
    ok = bool(title) and title_matches(title, product_name, siblings)
    checks[key] = {"ok": ok, "product": product_name, "item_title": (title or "")[:120], "checked": TODAY.isoformat()}
    return ok


def price_ok(price, fm: dict) -> bool:
    """Live prices are sometimes accessories; show only when close to the article's own price."""
    ref = fm.get("price_jpy") or 0
    try:
        ref = float(ref)
    except (TypeError, ValueError):
        ref = 0
    return bool(price) and ref > 0 and 0.6 * ref <= price <= 1.6 * ref


PREV_PRODUCT = ["前の", "以前", "今まで", "これまで", "買い替え", "買替", "壊れたので", "壊れたため", "壊れてしまったので",
                "前回", "旧型", "他社", "他の"]


def complaint_sentences(review: dict):
    """Sentences of a dissatisfied review (★3 or lower), minus logistics/shop talk, explicit
    "no complaint" phrasing and sentences about a previous/other product."""
    if int(review.get("rating") or 5) > 3:
        return
    for s in pr._sentences(review):
        if any(k in s for k in pr.NOISE) or any(k in s for k in pr.NEG_FALSE):
            continue
        if any(k in s for k in PREV_PRODUCT):
            continue
        yield s


def classify(reviews: list[dict]) -> list[tuple[str, int]]:
    counts = {name: 0 for name, _ in CATS}
    for r in reviews:
        sents = list(complaint_sentences(r))
        for name, kws in CATS:
            if any(any(k in s for k in kws) for s in sents):
                counts[name] += 1
    return sorted([(n, c) for n, c in counts.items() if c >= 2], key=lambda x: (-x[1], [c[0] for c in CATS].index(x[0])))


def hub_category(fm: dict) -> str:
    return (fm.get("categories") or [""])[0]


def build(hub: str, ex: set[str], live: dict, checks: dict, report: dict):
    path = ROOT / "content" / "reviews" / f"{hub}-おすすめ.md"
    fm, _ = front(path)
    cat = hub_category(fm)
    pool = []
    order = {s: i for i, s in enumerate(fm.get("hub_items") or [])}
    for p in sorted((ROOT / "content" / "reviews").glob("*.md")):
        f, _ = front(p)
        s = f.get("slug") or p.stem
        if f.get("hub") or f.get("noindex") or s in ex or not f.get("product_name"):
            continue
        if cat not in (f.get("categories") or []):
            continue
        pool.append((order.get(s, 1000), s, f))
    pool.sort(key=lambda x: (x[0], x[1]))
    items = []
    all_names = []
    for p in (ROOT / "content" / "reviews").glob("*.md"):
        f, _ = front(p)
        if not f.get("hub") and cat in (f.get("categories") or []) and f.get("product_name"):
            all_names.append(f["product_name"])
    for _, s, f in pool[:MAX_ITEMS]:
        sib_names = [n for n in all_names if n != f["product_name"]]
        price = new_price(live.get(s))
        if not price_ok(price, f):
            price = None
        ref, key, snap = snapshot_for(f)
        data = {"slug": s, "name": f["product_name"], "price": price,
                "price_date": (live.get(s) or {}).get("updated"), "has_image": bool(f.get("product_image")),
                "rakuten": bool(f.get("rakuten_url")), "snapshot": key, "complaints": None, "n": None, "low": None, "fetched": None,
                "note": None}
        if snap is None:
            data["note"] = "no snapshot"
        else:
            reviews = snap.get("reviews") or []
            age = (TODAY - date.fromisoformat(snap.get("fetched_at", "1970-01-01"))).days
            if len(reviews) < MIN_REVIEWS:
                data["note"] = f"stored reviews {len(reviews)} < {MIN_REVIEWS}"
            elif len(reviews) < int(snap.get("total_count") or 0):
                # partial snapshots are biased (the review pages list high ratings first)
                data["note"] = f"partial snapshot {len(reviews)}/{snap.get('total_count')}"
            elif age > MAX_AGE_DAYS:
                data["note"] = f"snapshot {age} days old"
            elif not verify_item(ref, key, f["product_name"], sib_names, checks):
                data["note"] = "snapshot item does not match product"
            else:
                data["complaints"] = classify(reviews)[:2]
                data["n"] = len(reviews)
                data["low"] = sum(1 for r in reviews if int(r.get("rating") or 5) <= 3)
                data["fetched"] = snap.get("fetched_at")
        items.append(data)
    report[hub] = items
    return path, fm, cat, items


def yq(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def render(fm: dict, cat: str, items: list[dict]) -> tuple[dict, str]:
    n = len(items)
    with_c = [i for i in items if i["complaints"] is not None]
    priced = [i for i in items if i["price"]]
    if with_c:
        title = f"{cat}おすすめ・選び方｜楽天レビューの不満で比べる{n}商品【2026】"
        desc = (f"{cat}の候補{n}商品を、楽天レビュー（★3以下）で多い不満のカテゴリと件数、楽天の新品最安値で比べました。"
                f"用途別の結論と、各商品の口コミ調査へのリンクつき。")
    elif priced:
        title = f"{cat}おすすめ・選び方｜楽天の新品最安値で比べる{n}商品【2026】"
        desc = f"{cat}の候補{n}商品を、楽天の新品最安値（取得日つき）で比べました。各商品の口コミ調査へのリンクつき。"
    else:
        title = f"{cat}おすすめ・選び方｜候補{n}商品の口コミ調査まとめ【2026】"
        desc = f"{cat}の候補{n}商品と、各商品の口コミ調査へのリンクをまとめました。"
    notes = {}
    for i in items:
        if i["complaints"]:
            notes[i["slug"]] = "★3以下のレビューで多い不満: " + "・".join(f"{c} {k}件" for c, k in i["complaints"]) + f"（楽天レビュー{i['n']}件中★3以下{i['low']}件）"
        elif i["complaints"] is not None:
            notes[i["slug"]] = f"★3以下のレビューで2件以上重なる不満はなかった（楽天レビュー{i['n']}件中★3以下{i['low']}件）"
        else:
            notes[i["slug"]] = "楽天レビューの保存データが足りないため、不満の件数は出していない"
    new_fm = dict(fm)
    new_fm.update({
        "title": title, "description": desc, "lastmod": TODAY.isoformat(),
        "verdict": "避けたい不満と予算から選ぶ",
        "product_name": f"{cat} おすすめ{n}選",
        "hub_items": [i["slug"] for i in items],
        "hub_plain": True, "hub_notes": notes,
        "tags": [t for t in (fm.get("tags") or []) if t != "口コミ"],
        "keywords": [f"{cat} おすすめ", f"{cat} 比較", f"{cat} 選び方"] + [i["name"] for i in items],
    })
    new_fm.pop("total_reviews", None)

    L = [f"**集計・確認: タスク／最終確認日 {TODAY.isoformat()}**", ""]
    L.append(f"## 結論｜{cat}は「避けたい不満」と予算で選ぶ" if with_c else f"## 結論｜{cat}は予算と口コミ調査で選ぶ")
    L.append("")
    if priced:
        lo = min(priced, key=lambda i: i["price"])
        hi = max(priced, key=lambda i: i["price"])
        if len(priced) == 1:
            L.append(f"- 候補は{n}商品。価格を確認できたのは{lo['name']}で、楽天の新品最安値は{lo['price']:,}円（{lo['price_date']}取得）。")
        else:
            L.append(f"- 候補は{n}商品。価格を確認できた{len(priced)}商品の楽天の新品最安値は{lo['price']:,}円（{lo['name']}）から{hi['price']:,}円（{hi['name']}）まで（{lo['price_date']}取得）。")
    else:
        L.append(f"- 候補は{n}商品。")
    if with_c:
        L.append(f"- うち{len(with_c)}商品は、保存した楽天レビューのうち★3以下のものを不満のカテゴリ別に数えた。どの不満が多いかは商品ごとに違う。")
    else:
        L.append("- 楽天レビューの保存データがそろっていないため、このページでは不満の件数を出していない。")
    if with_c:
        L.append("- まず下の「選び方」で自分が避けたい不満を決め、商品ごとの要点と個別の口コミ調査で確かめてほしい。")
    else:
        L.append("- 予算で候補を絞り、個別の口コミ調査で不満の中身を確かめてから決めてほしい。")
    L.append("")
    L.append(f"## {cat}の候補{n}商品")
    L.append("")
    L.append("| 商品 | 楽天の新品最安値 | 個別の口コミ調査 |")
    L.append("|---|---|---|")
    for i in items:
        price = f"{i['price']:,}円（{i['price_date']}）" if i["price"] else "—"
        L.append(f"| {i['name']} | {price} | [{i['name']}の口コミ調査](/reviews/{i['slug']}/) |")
    L.append("")
    if with_c:
        L.append("## 選び方｜レビューで多い不満から逆算する")
        L.append("")
        L.append("| 商品 | ★3以下のレビューで多い不満（件数） | ★3以下の件数 / 保存した件数 | 取得日 |")
        L.append("|---|---|---|---|")
        for i in with_c:
            cs = "・".join(f"{c} {k}件" for c, k in i["complaints"]) or "該当なし（2件以上重なるカテゴリがない）"
            L.append(f"| {i['name']} | {cs} | {i['low']} / {i['n']} | {i['fetched']} |")
        L.append("")
        tally = {}
        for i in with_c:
            for c, _ in i["complaints"]:
                tally.setdefault(c, []).append(i["name"])
        for c, names in sorted(tally.items(), key=lambda x: -len(x[1])):
            L.append(f"- **{c}**（{len(names)}商品で上位）: {HINT[c]}。")
        L.append("")
    L.append("## 商品ごとの要点")
    L.append("")
    for i in items:
        L.append(f"### {i['name']}")
        L.append("")
        if i["price"]:
            L.append(f"- 楽天の新品最安値: {i['price']:,}円（{i['price_date']}取得、中古・アウトレットを除く）")
        if i["complaints"]:
            L.append("- ★3以下のレビューで多い不満: " + "・".join(f"「{c}」{k}件" for c, k in i["complaints"])
                     + f"（保存した楽天レビュー{i['n']}件のうち★3以下は{i['low']}件、{i['fetched']}取得）")
        elif i["complaints"] is not None:
            L.append(f"- ★3以下のレビューで多い不満: 2件以上重なるカテゴリはなかった（保存した楽天レビュー{i['n']}件のうち★3以下は{i['low']}件、{i['fetched']}取得）")
        else:
            L.append("- レビューで多い不満: 楽天レビューの保存データが足りないため、件数は出していない")
        L.append(f"- 詳しくは[{i['name']}の口コミ調査](/reviews/{i['slug']}/)で確かめてほしい。")
        L.append("")
    L.append("## 用途別の結論")
    L.append("")
    if priced:
        lo = min(priced, key=lambda i: i["price"])
        L.append(f"- **予算を抑えたい**: {lo['name']}（価格を確認できた{len(priced)}商品の中で新品最安値が一番低い {lo['price']:,}円、{lo['price_date']}取得）。[口コミ調査を読む](/reviews/{lo['slug']}/)")
    if with_c:
        tally = {}
        for i in with_c:
            for c, _ in i["complaints"]:
                tally.setdefault(c, set()).add(i["slug"])
        for c, bad in sorted(tally.items(), key=lambda x: -len(x[1])):
            good = [i for i in with_c if i["slug"] not in bad]
            if good and len(good) < len(with_c):
                L.append(f"- **「{c}」の不満を避けたい**: " + "、".join(f"[{g['name']}](/reviews/{g['slug']}/)" for g in good)
                         + f"（数えた{len(with_c)}商品のうち、不満の上位2つに「{c}」が入っていない）")
    L.append("- 迷ったら、上の表で予算に合う商品を選び、個別の口コミ調査で不満の原文を読んでから決めるのが確実だ。" if priced
             else "- 迷ったら、個別の口コミ調査で不満の原文を読んでから決めるのが確実だ。")
    L.append("")
    L.append("> **集計の方法**: 対象=楽天市場の各商品ページのレビュー（他サイトの口コミは入れていない）／取得経路=楽天の商品レビューページ"
             "／抽出=商品ページのレビューを全件保存できた商品だけ（一部しか保存できなかった商品と、10件未満の商品は件数を出していない）"
             "／分類=★3以下のレビューの文を、カテゴリごとのキーワード一致で振り分け（配送・店舗対応の文と、前に使っていた製品の話は除外）。"
             "1件が複数のカテゴリに入ることがある。2件以上重なったカテゴリだけを載せた"
             "／価格=楽天市場APIの新品の最安値（中古・アウトレットと、中央値から±50%を超える出品を除く）／取得日=各行に記載。")
    L.append("")
    return new_fm, "\n".join(L)


FM_ORDER = ["title", "description", "date", "lastmod", "slug", "categories", "tags", "verdict", "product_name", "hub",
            "hub_plain", "hub_items", "hub_notes", "rakuten_url", "amazon_url", "product_image", "price_jpy", "keywords"]


def dump_fm(fm: dict) -> str:
    keys = [k for k in FM_ORDER if k in fm] + [k for k in fm if k not in FM_ORDER]
    out = []
    for k in keys:
        v = fm[k]
        if isinstance(v, bool):
            out.append(f"{k}: {'true' if v else 'false'}")
        elif isinstance(v, (int, float)):
            out.append(f"{k}: {v}")
        elif isinstance(v, list):
            out.append(f"{k}: [" + ", ".join(yq(str(x)) for x in v) + "]")
        elif isinstance(v, dict):
            out.append(f"{k}:")
            for kk, vv in v.items():
                out.append(f"  {yq(kk)}: {yq(vv)}")
        elif hasattr(v, "isoformat"):
            out.append(f"{k}: {v.isoformat()}")
        else:
            out.append(f"{k}: {yq(str(v))}")
    return "---\n" + "\n".join(out) + "\n---\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    rl.load_env_shared()
    ex = excluded()
    live = json.loads((ROOT / "data" / "rakuten_live.json").read_text())
    checks = json.loads(CHECK_FILE.read_text()) if CHECK_FILE.exists() else {}
    report = {}
    for hub in HUBS:
        path, fm, cat, items = build(hub, ex, live, checks, report)
        new_fm, body = render(fm, cat, items)
        print(f"{hub}: {len(items)} items, counted {sum(1 for i in items if i['complaints'] is not None)}")
        if not a.dry_run:
            path.write_text(dump_fm(new_fm) + body, encoding="utf-8")
    CHECK_FILE.write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n")
    if a.report:
        Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
