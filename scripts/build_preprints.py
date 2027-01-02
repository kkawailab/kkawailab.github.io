#!/usr/bin/env python3
"""Zenodo の公開業績データから「プレプリント・公開資料」の一覧を生成する。

  # データを更新して作り直す(kklab-my-zenodo の public/publications.json を渡す)
  python3 scripts/build_preprints.py ../kklab-my-zenodo/public/publications.json

  # リポジトリ内のデータ(_data/zenodo_publications.json)から作り直す
  python3 scripts/build_preprints.py

書き換えるのは次の 2 か所だけで、目印コメントの外側は手書きのまま残る。
  preprints.html  <!-- ZENODO-LIST:BEGIN --> 〜 <!-- ZENODO-LIST:END -->
  works.html      <!-- ZENODO-SUMMARY:BEGIN --> 〜 <!-- ZENODO-SUMMARY:END -->

渡してよいのは公開用の publications.json だけ。非公開分(unpublished.json)を
渡すと、公開サイトに載ってしまうので中断する。
"""
import collections
import html
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "_data" / "zenodo_publications.json"

RECENT_COUNT = 10  # works.html の「最近の更新」に載せる件数

TYPE_LABELS = {
    "technicalnote": "テクニカルノート",
    "workingpaper": "ワーキングペーパー",
    "book": "書籍",
    "preprint": "プレプリント",
    "datapaper": "データペーパー",
}


def e(text):
    return html.escape(text or "", quote=True)


def type_label(key):
    return TYPE_LABELS.get(key, key or "種別未設定")


def check_public(data, source):
    """公開用データであることを確かめる。違えば何も書かずに終了する。"""
    works = data.get("works")
    if not isinstance(works, list) or not works:
        sys.exit(f"{source}: works がありません。public/publications.json を指定してください。")
    for w in works:
        if "status" in w or not w.get("doi") or not str(w.get("doi_url", "")).startswith("https://doi.org/"):
            sys.exit(f"{source}: 非公開のレコードが含まれています(id {w.get('id')})。"
                     "public/publications.json を指定してください。")


def merge_same_title(works):
    """同じタイトルで別レコードとして公開されているものは、新しいほうだけ残す。"""
    def key(w):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", w["title"])).lower()

    kept = {}
    for w in sorted(works, key=lambda w: (w["date"], w["id"]), reverse=True):
        if key(w) in kept:
            print(f"同じタイトルのため 1 件にまとめました: {w['title']}"
                  f"(掲載 doi:{kept[key(w)]['doi']}、省略 doi:{w['doi']})")
        else:
            kept[key(w)] = w
    return list(kept.values())


def replace_between(path, name, body):
    begin, end = f"<!-- {name}:BEGIN -->", f"<!-- {name}:END -->"
    text = path.read_text(encoding="utf-8")
    if text.count(begin) != 1 or text.count(end) != 1:
        sys.exit(f"{path.name}: 目印コメント {begin} / {end} が見つかりません。")
    head, rest = text.split(begin)
    indent = head[len(head.rstrip(" ")):]
    tail = rest.split(end)[1]
    block = "\n".join(indent + line if line else "" for line in body.split("\n"))
    path.write_text(f"{head}{begin}\n{block}\n{indent}{end}{tail}", encoding="utf-8")


def topic_list(groups, prefix):
    rows = "\n".join(
        f'  <li><a href="{prefix}#{cat["key"]}">{e(cat["label"])}</a>'
        f'<span class="count">{len(items)} 件</span></li>'
        for cat, items in groups)
    return f'<ul class="topic-list">\n{rows}\n</ul>'


def breakdown(works):
    types = collections.Counter(w["type"] for w in works)
    return "、".join(f"{type_label(t)} {n} 件" for t, n in types.most_common())


def item_html(w, abstract=True):
    meta = [f'<time datetime="{e(w["date"])}">{e(w["date"])}</time>', f'doi:{e(w["doi"])}']
    if w["versions"] > 1:
        meta.append(f'第 {w["versions"]} 版（初版 {e(w["first_date"])}）')
    lines = [
        '<li class="item pub">',
        f'  <div class="item-head"><a class="item-name" href="{e(w["doi_url"])}" target="_blank" '
        f'rel="noopener noreferrer">{e(w["title"])}</a><span class="badge">{e(type_label(w["type"]))}</span></div>',
        f'  <p class="pub-meta">{"<span>・</span>".join(meta)}</p>',
    ]
    if abstract and w["abstract"]:
        paras = "".join(f"<p>{e(p)}</p>" for p in w["abstract"].split("\n"))
        lines.append(f'  <details class="pub-abstract"><summary>概要</summary>{paras}</details>')
    lines.append("</li>")
    return "\n".join("  " + line for line in lines)


def list_html(groups, works, today):
    out = [
        f'<p class="muted">全 {len(works)} 件（{today} 現在）。種別の内訳: {breakdown(works)}。</p>',
        '<div class="pub-filter" id="pub-filter" hidden>',
        '  <label for="pub-q">キーワードで絞り込み</label>',
        '  <input type="search" id="pub-q" placeholder="例: Mesa、ゲーム理論、e-Stat" autocomplete="off">',
        '  <p class="pub-hits" id="pub-hits" aria-live="polite"></p>',
        "</div>",
        '<nav aria-label="分類">',
        topic_list(groups, ""),
        "</nav>",
    ]
    for cat, items in groups:
        out += [
            "",
            f'<section class="pub-section" id="{cat["key"]}" aria-labelledby="{cat["key"]}-h">',
            f'  <h2 id="{cat["key"]}-h">{e(cat["label"])}<span class="count">{len(items)} 件</span></h2>',
            f'  <p class="muted">{e(cat["description"])}</p>',
            '  <ul class="item-list">',
            "\n".join(item_html(w) for w in items),
            "  </ul>",
            "</section>",
        ]
    return "\n".join(out)


def summary_html(groups, works, today):
    return "\n".join([
        f'<p class="muted">全 {len(works)} 件（{today} 現在）。種別の内訳: {breakdown(works)}。</p>',
        "",
        '<div class="category">',
        "  <h3>最近の更新</h3>",
        '  <p class="muted">新しく公開した資料と改訂した資料を、日付の新しい順に表示しています。</p>',
        '  <ul class="item-list">',
        "\n".join(item_html(w, abstract=False) for w in works[:RECENT_COUNT]),
        "  </ul>",
        "</div>",
        "",
        '<div class="category">',
        "  <h3>分類別の件数</h3>",
        topic_list(groups, "/preprints.html"),
        "</div>",
        "",
        '<div class="actions">',
        f'  <a class="btn btn-primary" href="/preprints.html">一覧を見る（{len(works)} 件）</a>',
        "</div>",
    ])


def main():
    if len(sys.argv) > 2:
        sys.exit(__doc__)
    if len(sys.argv) == 2:
        source = Path(sys.argv[1])
        data = json.loads(source.read_text(encoding="utf-8"))
        check_public(data, source)
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"データを更新しました: {DATA.relative_to(ROOT)}")
    elif not DATA.exists():
        sys.exit(f"{DATA.relative_to(ROOT)} がありません。publications.json のパスを指定してください。")

    data = json.loads(DATA.read_text(encoding="utf-8"))
    check_public(data, DATA.name)
    works = merge_same_title(data["works"])
    works.sort(key=lambda w: (w["date"], w["id"]), reverse=True)

    groups = []
    for cat in data["categories"]:
        items = [w for w in works if w["category"] == cat["key"]]
        if items:
            groups.append((cat, items))
    missing = [w["title"] for w in works if w["category"] not in {c["key"] for c, _ in groups}]
    if missing:
        sys.exit("分類が定義されていない資料があります: " + "、".join(missing))

    today = data["generated"]
    replace_between(ROOT / "preprints.html", "ZENODO-LIST", list_html(groups, works, today))
    replace_between(ROOT / "works.html", "ZENODO-SUMMARY", summary_html(groups, works, today))
    print(f"preprints.html と works.html を更新しました({len(works)} 件、{today} 現在)")


if __name__ == "__main__":
    main()
