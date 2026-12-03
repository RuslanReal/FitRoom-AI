"""Offline corpus preparation; no user histories or catalog mutations."""
from collections import Counter, defaultdict
import csv
import hashlib
from itertools import combinations
from pathlib import Path
import random
import re
import unicodedata

ROOT = Path(__file__).resolve().parents[1] / "ml/intent"
CORPUS = ROOT / "requests.csv"
CLASSES = tuple(sorted("""CREATE_OUTFIT FIND_PRODUCT REPLACE_ITEM ALTERNATIVE MAKE_CHEAPER
UPDATE_BUDGET REMOVE_BUDGET UPDATE_PREFERENCES EXPLAIN PRODUCT_INFO COMPLETE_OUTFIT
PHOTO_ANALYSIS STYLE_ADVICE GREETING OUT_OF_SCOPE""".split()))
SEED = 1364
VERSION = "ru-intent-1"


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё","е")
    return " ".join(re.findall(r"[а-яa-z0-9]+|₸",text))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_corpus():
    """Author pairs are expanded equally per family, not randomly split by row."""
    rng = random.Random(SEED)
    counters = Counter()
    rows = []
    for line in (ROOT/"families.txt").read_text("utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            label = line.strip("[]")
            continue
        counters[label] += 1
        group = f"{label}-{counters[label]:02d}"
        for text in line.split("|"):
            positions = [i for i in range(1,len(text)-1) if text[i:i+2].isalpha() and text[i]!=text[i+1]]
            i = rng.choice(positions)
            typo = text[:i] + text[i+1] + text[i] + text[i+2:]
            lead = rng.choice(["Если коротко: ","Слушай, ","Пишу на ходу: ","В общем, ","От меня такое: ","Ну вот, "])
            tail = rng.choice([" — вот мой запрос"," если можно","; надеюсь, понятно"," — это всё"," пожалуйста"," вот что хотел сказать"])
            for variant, tag in ((text,"authored"),(typo,"typo"),(lead+text.lower(),"spoken"),(text+tail,"extended")):
                rows.append(dict(id=f"r{len(rows)+1:04}",text=variant,intent=label,group_id=group,tag=tag))
    rows = validate(rows)
    with CORPUS.open("w",encoding="utf8",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def validate(rows):
    ids, labels, seen = set(), {}, {}
    clean = []
    for r in rows:
        if not all(isinstance(r.get(k),str) and r[k].strip() for k in ("id","text","intent","group_id","tag")):
            raise ValueError("Missing field")
        key = normalize(r["text"])
        if not key or r["id"] in ids or r["intent"] not in CLASSES:
            raise ValueError(f"Invalid row: {r['id']}")
        ids.add(r["id"])
        for mapping, idx in ((labels,r["group_id"]),(seen,key)):
            if idx in mapping and mapping[idx] != r["intent"]:
                raise ValueError(f"Conflicting label: {idx}")
        labels[r["group_id"]] = r["intent"]
        if key not in seen:
            clean.append(r)
        seen[key] = r["intent"]
    return clean


def load():
    with CORPUS.open(encoding="utf8",newline="") as f:
        return validate(csv.DictReader(f))


def shingles(text):
    s = normalize(text)
    return {s[i:i+3] for i in range(max(1,len(s)-2))}


def partition(rows):
    """Unite highly similar families, then stratify whole components."""
    parent = {r["group_id"]:r["group_id"] for r in rows}
    def root(g):
        while parent[g] != g:
            parent[g] = parent[parent[g]]
            g = parent[g]
        return g
    grams = [shingles(r["text"]) for r in rows]
    near = 0
    for i,j in combinations(range(len(rows)),2):
        a,b = rows[i]["group_id"],rows[j]["group_id"]
        if a==b:
            continue
        x,y = grams[i],grams[j]
        if min(len(x),len(y)) < .80*max(len(x),len(y)):
            continue
        common = len(x & y)
        if common >= .80*(len(x)+len(y)-common):
            near += 1
            parent[root(a)] = root(b)
    components = defaultdict(set)
    for r in rows:
        components[r["intent"]].add(root(r["group_id"]))
    rng = random.Random(SEED)
    assignment = {}
    for label in sorted(components):
        groups = sorted(components[label])
        rng.shuffle(groups)
        n = max(1,round(len(groups)*.15))
        if len(groups)<=2*n or any(g in assignment for g in groups):
            raise ValueError("Too few independent families or overlapping labels; inspect corpus")
        for i,g in enumerate(groups):
            assignment[g] = "validation" if i<n else "test" if i<2*n else "train"
    return {r["id"]:assignment[root(r["group_id"])] for r in rows},near
