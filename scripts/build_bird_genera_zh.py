#!/usr/bin/env python3
"""Build scripts/bird_genera_zh.tsv: a Simplified Chinese name for each genus
of the newest Clements checklist, read by generate_bird_names_zh.py.

Names are gathered in tiers; each row records which one it came from.

  0. 懂鸟 (dongniao). The taxonomy tree at https://dongniao.net/taxonomy_tree.html
     names nearly every genus of a Clements-based checklist. Its data file
     (speciesData.<n>.js, linked from that page) is downloaded and matched by
     scientific name. A genus it lists without a Chinese name falls through.
  1. Published. Wikidata labels of the bird genus with that scientific name
     (restricted to descendants of Aves, so plant and insect homonyms are
     excluded), and the title of its Chinese Wikipedia article. Traditional
     labels are converted with Chinese Wikipedia's own zh-cn converter, then
     the sources vote: the Wikipedia title counts 2, zh-hans / zh-cn / zh 1,
     zh-tw / zh-hant ½, so one stray label cannot win alone (Hirundo's zh-hans
     label says 岩燕属; four other sources say 燕属). A name not ending in 属
     gets it appended (鹤鸵 → 鹤鸵属).
  2. Derived. For genera with no 懂鸟 or published name, the name is built from
     eBird's Chinese names of its species: a one-species genus takes that
     species' name, otherwise the ending shared by most of its species
     (柳莺, 拟䳍), with leading descriptors such as colours or body parts
     trimmed. Checked against genera that do have a published name, this
     agrees about 78% of the time when the result is unique, and is usually a
     close variant when it does not. When the result would be shared with
     another genus (啄木鸟属, 雀属) it is generic and usually wrong, so the
     genus is left unnamed and the page shows its scientific name.

Rows can be edited by hand; change the source column to "manual" so the edit
is easy to spot. Rerunning overwrites the file, so keep manual edits in
MANUAL below, which always wins.

Wikidata's query service is often rate-limited (one request a minute), so a
full run takes about ten minutes. Downloads are cached in --cache (default:
a .cache folder beside this script, not committed), so reruns are instant.

Usage: python3 scripts/build_bird_genera_zh.py [--cache DIR] [--refresh]
"""
import argparse
import collections
import csv
import html
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate_bird_names_zh as G

DST = HERE / "bird_genera_zh.tsv"
UA = {"User-Agent": "birdtree-names/1.0 (personal site script)"}
CJK = re.compile(r"[\u3400-\u9fff]")
ALL_CJK = re.compile(r"^[\u3400-\u9fff]+$")

# Hand corrections: genus -> name. These override everything else.
MANUAL = {
    # "Genus": "中文名属",
}

# Leading characters trimmed from a derived name: colours, sizes, patterns and
# body parts that describe species rather than name the genus.
DESCRIPTORS = set("大小白黑红黄绿蓝灰褐棕栗紫粉橙金银赤朱青乌暗淡纯杂斑纹点条横纵"
                  "长短宽细尖钝弯直粗厚扁圆方叉凤冠嘴头尾胸腹背翅喉颈眼眉脸颊额顶"
                  "枕颏腰胁腿脚爪羽肩眶耳须冕领")


def http(url, data=None, tries=6):
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=UA)
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                raise
            wait = int(e.headers.get("Retry-After") or 65)
            print(f"   {e.code}, waiting {wait}s", file=sys.stderr, flush=True)
            time.sleep(wait + 5)
    sys.exit(f"giving up on {url[:80]}")


def dongniao(cache, refresh):
    """genus -> Chinese name from 懂鸟's taxonomy tree."""
    f = cache / "dongniao_speciesData.js"
    if f.exists() and not refresh:
        text = f.read_text(encoding="utf-8")
    else:
        page = http("https://dongniao.net/taxonomy_tree.html")
        m = re.search(r'src="(speciesData[^"]*\.js)"', page)
        if not m:
            sys.exit("dongniao: no speciesData script on taxonomy_tree.html")
        text = http("https://dongniao.net/" + m.group(1))
        f.write_text(text, encoding="utf-8")
    # const speciesData=[[order, [[family, [[genus, [species…]]…]]…]]…];
    # each rank is [Chinese, English, scientific].
    data = json.loads(text[text.index("["):text.rstrip().rstrip(";").rindex("]") + 1])
    out = {}
    for _order, families in data:
        for _family, genera in families:
            for genus, _species in genera:
                zh, sci = genus[0].strip(), genus[2].strip()
                if zh and zh != sci and ALL_CJK.match(zh):
                    out[sci] = zh
    return out


def checklist_genera():
    """genus -> list of species codes, in checklist order."""
    _, path = G.newest_checklist()
    out = collections.OrderedDict()
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if (r.get("category") or "").strip().lower() != "species":
                continue
            out.setdefault(r["scientific name"].split()[0], []).append(r["species_code"].strip())
    return out


def wikidata(genera, cache, refresh):
    """genus -> {label kind -> [labels]} for bird genera on Wikidata."""
    f = cache / "wikidata_genera.json"
    if f.exists() and not refresh:
        rows = json.loads(f.read_text(encoding="utf-8"))
    else:
        rows, names = [], list(genera)
        for i in range(0, len(names), 300):
            vals = " ".join(f'"{n}"' for n in names[i:i + 300])
            q = f"""SELECT ?item ?name ?hans ?cn ?zh ?hant ?tw ?zhwiki WHERE {{
 VALUES ?name {{ {vals} }}
 ?item wdt:P225 ?name ; wdt:P105 wd:Q34740 ; wdt:P171+ wd:Q5113 .
 OPTIONAL {{ ?item rdfs:label ?hans FILTER(lang(?hans)="zh-hans") }}
 OPTIONAL {{ ?item rdfs:label ?cn   FILTER(lang(?cn)="zh-cn") }}
 OPTIONAL {{ ?item rdfs:label ?zh   FILTER(lang(?zh)="zh") }}
 OPTIONAL {{ ?item rdfs:label ?hant FILTER(lang(?hant)="zh-hant") }}
 OPTIONAL {{ ?item rdfs:label ?tw   FILTER(lang(?tw)="zh-tw") }}
 OPTIONAL {{ ?a schema:about ?item ; schema:isPartOf <https://zh.wikipedia.org/> ;
             schema:name ?zhwiki }}
}}"""
            body = urllib.parse.urlencode({"query": q, "format": "json"}).encode()
            text = http("https://query.wikidata.org/sparql", body)
            rows += json.loads(text)["results"]["bindings"]
            print(f"   wikidata {min(i + 300, len(names))}/{len(names)}", file=sys.stderr, flush=True)
            if i + 300 < len(names):
                time.sleep(65)
        f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    out = collections.defaultdict(lambda: collections.defaultdict(set))
    for b in rows:
        name = b["name"]["value"]
        for k in ("hans", "cn", "zh", "hant", "tw", "zhwiki"):
            v = b.get(k, {}).get("value", "")
            if CJK.search(v):
                out[name][k].add(v.strip())
    return out


def to_simplified(strings, cache, refresh):
    """Convert strings to mainland Simplified with Chinese Wikipedia's converter."""
    f = cache / "zh_cn_conversion.json"
    conv = {} if refresh or not f.exists() else json.loads(f.read_text(encoding="utf-8"))
    todo = sorted(s for s in strings if s not in conv)
    for i in range(0, len(todo), 250):
        chunk = todo[i:i + 250]
        text = "\n".join(f"* K{j}K {s}" for j, s in enumerate(chunk))
        body = urllib.parse.urlencode({
            "action": "parse", "format": "json", "formatversion": 2,
            "contentmodel": "wikitext", "prop": "text", "variant": "zh-cn",
            "disablelimitreport": 1, "text": text}).encode()
        out = json.loads(http("https://zh.wikipedia.org/w/api.php", body))["parse"]["text"]
        for m in re.finditer(r"<li>K(\d+)K (.*?)</li>", out):
            conv[chunk[int(m.group(1))]] = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        f.write_text(json.dumps(conv, ensure_ascii=False), encoding="utf-8")
        print(f"   converted {min(i + 250, len(todo))}/{len(todo)}", file=sys.stderr, flush=True)
        time.sleep(15)
    return conv


WEIGHTS = {"zhwiki": 2, "hans": 1, "cn": 1, "zh": 1, "tw": 0.5, "hant": 0.5}


def published(cands, conv):
    """Best published name for one genus by weighted vote, or ''."""
    votes = collections.Counter()
    for kind, w in WEIGHTS.items():
        for x in cands.get(kind, ()):
            n = conv.get(x, x)
            # Labels that are only partly Chinese ("Hemignathus属") are not names.
            if not ALL_CJK.match(n):
                continue
            votes[n if n.endswith("属") else n + "属"] += w
    if not votes:
        return ""
    # Ties go to the name some source gave with 属 (a genus label, not a
    # species name), then to the earlier source in WEIGHTS order.
    rank = {k: i for i, k in enumerate(WEIGHTS)}
    def key(n):
        given = [k for k in WEIGHTS for x in cands.get(k, ()) if conv.get(x, x) in (n, n[:-1])]
        with_shu = any(conv.get(x, x) == n for k in WEIGHTS for x in cands.get(k, ()))
        return (votes[n], with_shu, -min(rank[k] for k in given))
    return max(votes, key=key)


def derive(species_names):
    """Genus name from its species' Chinese names, without the trailing 属."""
    names = [re.sub(r"\s*[（(].*?[)）]\s*", "", n).strip() for n in species_names]
    if len(names) == 1:
        return names[0]
    best = ""
    for L in range(min(map(len, names)), 1, -1):
        suf, k = collections.Counter(n[-L:] for n in names if len(n) >= L).most_common(1)[0]
        if k / len(names) >= 0.6:
            best = suf
            break
    if not best:
        return ""
    full = set(names)
    while len(best) > 2 and best[0] in DESCRIPTORS and best not in full:
        best = best[1:]
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cache", type=pathlib.Path, default=HERE / ".cache")
    ap.add_argument("--refresh", action="store_true", help="ignore cached downloads")
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)

    genera = checklist_genera()
    ebird = G.fetch()
    dn = dongniao(args.cache, args.refresh)
    wd = wikidata(genera, args.cache, args.refresh)
    conv = to_simplified({x for v in wd.values() for xs in v.values() for x in xs},
                         args.cache, args.refresh)

    rows = {}
    for g in genera:
        if g in MANUAL:
            rows[g] = (MANUAL[g], "manual")
        elif g in dn:
            rows[g] = (dn[g], "dongniao")
        elif (n := published(wd.get(g, {}), conv)):
            rows[g] = (n, "published")
    taken = collections.Counter(n for n, _ in rows.values())
    derived = {}
    for g, codes in genera.items():
        if g in rows:
            continue
        d = derive([ebird[c]["COMMON_NAME"] for c in codes if c in ebird])
        if d:
            derived[g] = d + "属"
    dup = collections.Counter(derived.values())
    for g, n in derived.items():
        if dup[n] == 1 and not taken[n]:
            rows[g] = (n, "derived")

    counts = collections.Counter(src for _, src in rows.values())
    lines = ["# Simplified Chinese genus names. Built by scripts/build_bird_genera_zh.py;",
             "# see its docstring for sources. Columns: genus, name, source",
             "# (dongniao = 懂鸟 taxonomy tree; published = Wikidata / Chinese Wikipedia;",
             "# derived = from eBird species names; manual = hand edit).",
             "# An empty name shows the scientific name."]
    for g in genera:
        n, src = rows.get(g, ("", "none"))
        lines.append(f"{g}\t{n}\t{src}")
    DST.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"genera    : {len(genera):,}")
    for src in ("manual", "dongniao", "published", "derived"):
        print(f"{src:<10}: {counts[src]:,}")
    print(f"unnamed   : {len(genera) - len(rows):,}")
    print(f"wrote     : {DST}")


if __name__ == "__main__":
    main()
