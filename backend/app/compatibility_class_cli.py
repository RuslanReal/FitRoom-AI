import argparse
import json
from time import perf_counter

from .compatibility_classifier import CompatibilityClassifier, ROOT
from .compatibility_class_experiment import evaluate, read, train


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command",required=True)
    for name in ("dataset-stats","train","evaluate","predict","model-info","benchmark"):
        cmd = sub.add_parser(name)
        if name=="predict":
            cmd.add_argument("--season")
            cmd.add_argument("--occasion")
            cmd.add_argument("sku",nargs="+")
    args = parser.parse_args()
    if args.command=="train":
        result = train()
    elif args.command=="evaluate":
        result = evaluate()
    elif args.command=="dataset-stats":
        result = read(ROOT/"distribution.json")
    else:
        model = CompatibilityClassifier()
        if args.command=="model-info":
            result = dict(status=model.status)
            if model.status=="ok":
                meta = read(ROOT/"model.json")
                result.update({k:meta[k] for k in ("version","bytes","selected","parameters","thresholds","classes")})
        elif args.command=="predict":
            result = model.predict(args.sku,args.season,args.occasion)
        elif model.status!="ok":
            result = dict(status=model.status)
        else:
            args = (["shirt_oxford","pants_wool","shoe_derby"],"осень","офис")
            model.predict(*args)
            start = perf_counter()
            for _ in range(1000):
                model.predict(*args)
            result = dict(status=model.status,calls=1000,mean_ms=perf_counter()-start)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
