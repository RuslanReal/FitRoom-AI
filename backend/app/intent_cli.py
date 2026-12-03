import argparse
from collections import Counter
import json
from time import perf_counter

from .intent_classifier import IntentClassifier, META
from .intent_data import build_corpus, load, partition


def main():
    parser = argparse.ArgumentParser(description="FitRoom: локальная классификация намерения")
    commands = parser.add_subparsers(dest="cmd",required=True)
    for name in ("dataset-stats","build-dataset","train","evaluate","benchmark","model-info"):
        commands.add_parser(name)
    commands.add_parser("predict").add_argument("text",nargs="+")
    a = parser.parse_args()
    if a.cmd=="build-dataset":
        build_corpus()
        return
    if a.cmd=="dataset-stats":
        rows = load()
        split,near = partition(rows)
        result = dict(n=len(rows),classes=Counter(r["intent"] for r in rows),split=Counter(split.values()),
                      near_cross_family_pairs=near)
    elif a.cmd=="model-info":
        result = json.loads(META.read_bytes())
    elif a.cmd=="predict":
        c = IntentClassifier()
        result = [dict(text=t,**c.predict(t)) for t in a.text]
    else:
        from .intent_experiment import train,evaluate,DEMO
        if a.cmd=="train":
            result = train()
        elif a.cmd=="evaluate":
            result = evaluate()
        else:
            c = IntentClassifier()
            if not c.model:
                parser.error(c.reason)
            start = perf_counter()
            for t in DEMO*10:
                c.predict(t)
            result = dict(n=len(DEMO)*10,mean_ms=(perf_counter()-start)*1000/(len(DEMO)*10))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
