"""Freeze V2 inputs independently of model fitting and evaluation."""
import csv
from collections import Counter, defaultdict
import json
import math
import random
import re

from .intent_data import CLASSES, ROOT as V1, digest, normalize, shingles

ROOT = V1.parent / "intent_v2"
SEED = 13641
VERSION = "ru-intent-2"
CRITICAL = {"UPDATE_BUDGET","REMOVE_BUDGET","UPDATE_PREFERENCES","REPLACE_ITEM"}
FILES = ("scenarios.txt","challenge.txt","requests.csv","split.json","challenge.jsonl")


def light(text):
    """Conservative suffix folding for word features; keep negation and actual numbers."""
    return " ".join(re.sub(r"(ами|ями|ого|ему|ому|ых|ую|ая|ой|ые|ий|ов|ам|ах)$","",w)
                    if len(w)>=6 else w for w in normalize(text).split())


def save(name, data):
    (ROOT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")


def load_json(name):
    return json.loads((ROOT/name).read_bytes())


def near_pairs(texts, threshold=.75):
    """Exact Jaccard threshold join via rare-first prefix index, no fitted features."""
    sets = [shingles(t) for t in texts]
    counts = Counter(g for s in sets for g in s)
    index = defaultdict(list)
    for i,s in enumerate(sets):
        prefix = sorted(s,key=lambda g:(counts[g],g))[:len(s)-math.ceil(threshold*len(s))+1]
        candidates = {j for g in prefix for j in index[g]}
        for j in sorted(candidates):
            other = sets[j]
            if len(s)*threshold<=len(other)<=len(s)/threshold:
                n = len(s & other)
                if n >= threshold*(len(s)+len(other)-n):
                    yield j,i
        for g in prefix:
            index[g].append(i)


def challenge():
    rows = []
    for line in (ROOT/"challenge.txt").read_text("utf8").splitlines():
        if line.startswith("#") or not line:
            continue
        label,tag,text = line.split("|")
        if label!="?" and label not in CLASSES:
            raise ValueError(label)
        rows.append(dict(id=f"h{len(rows):02}",intent=None if label=="?" else label,tag=tag,text=text))
    return rows


def scenarios():
    rows = []
    rng = random.Random(SEED)
    counts = Counter()
    for line in (ROOT/"scenarios.txt").read_text("utf8").splitlines():
        if line.startswith("#") or not line:
            continue
        if line.startswith("["):
            label = line.strip("[]")
            if label not in CLASSES:
                raise ValueError(label)
            continue
        condition,a,b = line.split("|")
        counts[label] += 1
        family = f"{label}.{counts[label]:02}"
        for q in (a,b):
            for tag,text in (("short",q),("qualified",q+" — "+condition.lower()),
                             ("continuation",condition+". "+q)):
                if tag=="continuation" and rng.random()<.40:
                    pos = rng.choice([i for i in range(1,len(q)-1) if q[i:i+2].isalpha() and q[i]!=q[i+1]])
                    text = condition+". "+q[:pos]+q[pos+1]+q[pos]+q[pos+2:]
                    tag = "typo"
                rows.append(dict(id=f"v2-{len(rows):05}",text=text,intent=label,family=family,
                                 condition=condition,tag=tag))
    return rows


def freeze():
    rows = scenarios()
    hard = challenge()
    with (V1/"requests.csv").open(encoding="utf8") as f:
        old = list(csv.DictReader(f))
    old += [json.loads(l) for l in (V1/"challenge.jsonl").read_text("utf8").splitlines()]
    parents = {r["family"]:r["family"] for r in rows}
    def root(f):
        while parents[f]!=f:
            f = parents[f]
        return f
    def merge(a,b):
        a,b = sorted((root(a),root(b)))
        parents[b] = a
    # Deliberate contrast scenarios stay together, including when labels differ.
    for a,b in (("CREATE_OUTFIT.01","UPDATE_BUDGET.01"),("REPLACE_ITEM.02","MAKE_CHEAPER.02"),
                ("EXPLAIN.02","PRODUCT_INFO.01"),("PHOTO_ANALYSIS.01","STYLE_ADVICE.05")):
        merge(a,b)
    conditions = {}
    for r in rows:
        key = normalize(r["condition"])
        merge(conditions.setdefault(key,r["family"]),r["family"])
    combined = old+hard+rows
    base = len(old)+len(hard)
    overlaps = set()
    pairs = 0
    for i,j in near_pairs([r["text"] for r in combined]):
        if j < base:
            if i<len(old)<=j or len(old)<=i<j:
                raise ValueError(f"Non-independent challenge: {combined[j]['text']}")
        elif i<base:
            if i>=len(old):
                raise ValueError("Challenge overlaps V2")
            overlaps.add(combined[j]["family"])
        elif combined[i]["family"]!=combined[j]["family"]:
            merge(combined[i]["family"],combined[j]["family"])
            pairs += 1
    # Exclude historically similar families from both training and benchmark.
    contaminated = {root(f) for f in overlaps}
    kept,seen = [],{}
    for r in rows:
        group = root(r["family"])
        if group in contaminated:
            continue
        key = normalize(r["text"])
        if key in seen:
            if seen[key]!=r["intent"]:
                raise ValueError("Conflicting labels")
            continue
        seen[key] = r["intent"]
        kept.append({**r,"group_id":group})
    split = assign(kept)
    with (ROOT/"requests.csv").open("w",encoding="utf8",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(kept[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(kept)
    save("split.json",split)
    (ROOT/"challenge.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in hard),encoding="utf8")
    manifest = dict(seed=SEED,source_families=len(parents),excluded_families=len(parents)-len({r["family"] for r in kept}),
                    groups=len({r["group_id"] for r in kept}),merged_near_pairs=pairs,
                    classes=dict(Counter(r["intent"] for r in kept)),split=dict(Counter(split.values())),
                    hashes={k:digest((ROOT/k).read_bytes()) for k in FILES})
    save("manifest.json",manifest)
    return manifest


def assign(rows):
    groups = defaultdict(Counter)
    totals = Counter()
    for r in rows:
        groups[r["group_id"]][r["intent"]] += 1
        totals[r["intent"]] += 1
    rng = random.Random(SEED)
    keys = sorted(groups)
    rng.shuffle(keys)
    parts = {k:Counter() for k in ("train","validation","test")}
    mapping = {}
    for g in sorted(keys,key=lambda k:-sum(groups[k].values())):
        def gain(k):
            fraction = .70 if k=="train" else .15
            return sum((2*(fraction*totals[c]-parts[k][c])-n)*n/(fraction*totals[c])
                       for c,n in groups[g].items())
        k = max(parts,key=gain)
        parts[k].update(groups[g])
        mapping[g] = k
    return {r["id"]:mapping[r["group_id"]] for r in rows}


def frozen():
    manifest = load_json("manifest.json")
    if any(digest((ROOT/k).read_bytes())!=manifest["hashes"][k] for k in FILES):
        raise ValueError("Frozen dataset checksum mismatch")
    with (ROOT/"requests.csv").open(encoding="utf8") as f:
        return list(csv.DictReader(f)),load_json("split.json")
