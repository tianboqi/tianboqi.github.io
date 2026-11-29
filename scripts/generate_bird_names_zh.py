#!/usr/bin/env python3
"""Write files/bird_names_zh.js: Simplified Chinese names for every species,
family and order of the newest Clements checklist, for birdtree.html's
Chinese mode.

Species come from eBird (below). Orders and families come from the curated
table in scripts/bird_taxa_zh.py, since eBird has no Chinese family names.
Genera come from scripts/bird_genera_zh.tsv (genus, name, source), built by
scripts/build_bird_genera_zh.py and editable by hand.

Source: the eBird taxonomy API with locale=zh_SIM. These are the same localized
names Merlin and eBird show for "Chinese (SIM)". The endpoint needs no API key.

Names are keyed by eBird species_code rather than scientific name, because
codes survive the renames Clements makes every year. Every species in the
newest files/Clements_v*.csv is checked against the download, and missing or
untranslated names are reported. When eBird has no Chinese name it returns the
English one, so that case is caught by looking for CJK characters.

The Clements CSV itself is left untouched (see generate_clements_data.py).

Output: window.BIRD_NAMES_ZH = {species: {code: name},
                                genus:   {scientific name: name},
                                family:  {scientific name: name},
                                order:   {scientific name: name}}

Usage: python3 scripts/generate_bird_names_zh.py
"""
import csv
import io
import json
import pathlib
import re
import sys
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import bird_taxa_zh as T

ROOT  = pathlib.Path(__file__).resolve().parent.parent
FILES = ROOT / "files"
DST   = FILES / "bird_names_zh.js"
GENERA_TSV = pathlib.Path(__file__).resolve().parent / "bird_genera_zh.tsv"
URL   = "https://api.ebird.org/v2/ref/taxonomy/ebird?fmt=csv&locale=zh_SIM&cat=species"
PATTERN = re.compile(r"^Clements_v(\d{4})-([A-Za-z]+)-\d{4}$")
CJK = re.compile(r"[\u3400-\u9fff]")


def newest_checklist():
    found = [(int(m.group(1)), p) for p in FILES.glob("Clements_v*.csv")
             if (m := PATTERN.match(p.stem))]
    if not found:
        sys.exit(f"No Clements_v<year>-<Month>-<year>.csv found in {FILES}")
    return max(found)


def load_genera():
    """(genus -> Chinese name, every genus listed) from bird_genera_zh.tsv.
    A row with an empty name is a genus deliberately left unnamed."""
    names, listed = {}, set()
    if not GENERA_TSV.exists():
        return names, listed
    for line in GENERA_TSV.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        listed.add(parts[0].strip())
        if len(parts) >= 2 and parts[1].strip():
            names[parts[0].strip()] = parts[1].strip()
    return names, listed


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "birdtree-names/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        text = resp.read().decode("utf-8-sig")
    return {r["SPECIES_CODE"]: r for r in csv.DictReader(io.StringIO(text))}


def main():
    year, path = newest_checklist()
    with open(path, encoding="utf-8-sig", newline="") as fh:
        species = [r for r in csv.DictReader(fh)
                   if (r.get("category") or "").strip().lower() == "species"]

    ebird = fetch()
    names, missing, untranslated, renamed = {}, [], [], []
    for r in species:
        code = r["species_code"].strip()
        e = ebird.get(code)
        if not e:
            missing.append(f"{code} {r['scientific name']}")
            continue
        if e["SCIENTIFIC_NAME"] != r["scientific name"]:
            renamed.append(f"{code}: Clements {r['scientific name']} / eBird {e['SCIENTIFIC_NAME']}")
        zh = e["COMMON_NAME"].strip()
        if CJK.search(zh):
            names[code] = zh
        else:
            untranslated.append(f"{code} {r['scientific name']} ({zh})")

    genera_zh, genera_listed = load_genera()
    fams, orders, genera = set(), set(), set()
    for r in species:
        genera.add(r["scientific name"].split()[0])
        fam = r["family"].split(" (")[0].strip()
        if fam:
            fams.add(fam)
        if r["order"].strip():
            orders.add(r["order"].strip())
    for kind, have, table, src in (("genus", genera, genera_listed, GENERA_TSV.name),
                                   ("family", fams, T.FAMILIES, "bird_taxa_zh.py"),
                                   ("order", orders, T.ORDERS, "bird_taxa_zh.py")):
        lacking = sorted(have - set(table))
        unused  = sorted(set(table) - have)
        if lacking:
            more = f" … and {len(lacking) - 30} more" if len(lacking) > 30 else ""
            print(f"  !! {len(lacking)} {kind} names missing from {src}: "
                  f"{', '.join(lacking[:30])}{more}", file=sys.stderr)
        if unused:
            print(f"  .. {len(unused)} {kind} names in {src} not in this checklist: "
                  f"{', '.join(unused[:30])}", file=sys.stderr)

    for label, items in (("not in eBird taxonomy", missing),
                         ("no Chinese name", untranslated),
                         ("scientific name differs (name still used)", renamed)):
        if items:
            print(f"  !! {len(items)} {label}:", file=sys.stderr)
            for s in items[:20]:
                print(f"     {s}", file=sys.stderr)
            if len(items) > 20:
                print(f"     … and {len(items) - 20} more", file=sys.stderr)

    data = {"species": dict(sorted(names.items())),
            "genus":   {g: genera_zh[g] for g in sorted(genera) if g in genera_zh},
            "family":  dict(sorted(T.FAMILIES.items())),
            "order":   dict(sorted(T.ORDERS.items()))}
    js = ("// Generated by scripts/generate_bird_names_zh.py. Species: eBird taxonomy\n"
          "// (locale zh_SIM), keyed by species_code. Genera: scripts/bird_genera_zh.tsv.\n"
          "// Families and orders: scripts/bird_taxa_zh.py. Both keyed by scientific name.\n"
          "window.BIRD_NAMES_ZH = "
          + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
          + ";\n")
    DST.write_text(js, encoding="utf-8")
    print(f"checklist : {path.name} ({len(species):,} species)")
    print(f"named     : {len(names):,} species, "
          f"{len(genera & set(genera_zh)):,}/{len(genera):,} genera "
          f"({len(genera & genera_listed - set(genera_zh))} left unnamed), "
          f"{len(fams & set(T.FAMILIES))}/{len(fams)} families, "
          f"{len(orders & set(T.ORDERS))}/{len(orders)} orders")
    print(f"wrote     : {DST} ({len(js.encode()):,} bytes)")


if __name__ == "__main__":
    main()
