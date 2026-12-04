"""python -m app.compatibility_cli --help"""
import argparse
import json
from collections import Counter
from time import perf_counter

from .compatibility_data import ROOT
from .compatibility_model import CompatibilityModel


def load(name):
    return json.loads((ROOT/(name+".json")).read_bytes())


def benchmark(model,n=1000):
    start = perf_counter()
    for _ in range(n):
        result = model.score(["shirt","trousers"],"осень","офис")
    return dict(status=result["status"],calls=n,ms_per_score=(perf_counter()-start)*1000/n)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command",required=True)
    for name in ("train","evaluate","dataset-stats","model-info","benchmark","predict","rank"):
        cmd = sub.add_parser(name)
        if name in ("predict","rank"):
            cmd.add_argument("--season",required=True)
            cmd.add_argument("--occasion",required=True)
            cmd.add_argument("sku",nargs="+",help="rank: один кандидат через запятые на аргумент")
    a = parser.parse_args()
    if a.command=="train":
        from .compatibility_experiment import train
        result = train()
    elif a.command=="evaluate":
        from .compatibility_experiment import metrics
        import numpy as np
        model = CompatibilityModel()
        rows = load("dataset")
        result = load("metrics")
        for split in result:
            part = [r for r in rows if r["split"]==split]
            preds = [model.score(r["ids"],r["season"],r["occasion"]) for r in part]
            if model.status!="ok":
                result = {"status":model.status}
                break
            result[split]["MLP"] = metrics(part,np.array([r["target"] for r in part]),np.array([p["score"] for p in preds]),model.extractor.products)
    elif a.command=="dataset-stats":
        rows = load("dataset")
        result = {k:Counter(r[k] for r in rows) for k in ("split","source","season","occasion")}
        result["sizes"] = Counter(len(r["ids"]) for r in rows)
    else:
        model = CompatibilityModel()
        if a.command=="benchmark":
            result = benchmark(model)
        elif a.command=="model-info":
            result = dict(status=model.status,metadata=load("metadata") if model.status=="ok" else None)
        elif a.command=="rank":
            result = model.rank([s.split(",") for s in a.sku],a.season,a.occasion)
        else:
            result = model.score(a.sku,a.season,a.occasion)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
