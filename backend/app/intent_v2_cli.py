"""V2-only offline experiment; V1 CLI keeps its existing commands and paths."""
import argparse
import json

from .intent_classifier import IntentClassifier
from .intent_v2_data import ROOT, VERSION, freeze, load_json


def render():
    from .intent_data import CLASSES
    from .intent_plots import plots
    metrics,meta = load_json("metrics.json"),load_json("model.json")
    grid = [dict(algorithm=r["spec"][0],features=r["spec"][1],param=r["spec"][2],macro_f1=r["macro_f1"])
            for r in meta["grid"]]
    plots(dict(distribution=load_json("manifest.json")["classes"],test=metrics["v2"]["test"],classes=CLASSES),
          dict(validation=grid),root=ROOT)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="690" height="380" font-family="sans-serif">',
             '<rect width="100%" height="100%" fill="white"/>',
             '<text x="30" y="25">Validation V2: точность среди принятых по покрытию</text>',
             '<path d="M65 50V320H610" fill="none" stroke="black"/>']
    for i in range(6):
        parts.extend([f'<text x="{57+i*107}" y="342">{20*i}%</text>',
                      f'<text x="20" y="{322-i*52}">{20*i}%</text>'])
    parts.append('<text x="235" y="370">Доля принятых запросов</text>')
    for row in [*meta["curve"],meta["validation_policy"]]:
        if row["accuracy"] is not None:
            color = "#bc3f15" if row==meta["validation_policy"] else "#277d8a"
            parts.append(f'<circle cx="{65+535*row["coverage"]}" cy="{320-260*row["accuracy"]}" r="4" fill="{color}"/>')
    (ROOT/"coverage.svg").write_text("".join(parts)+"</svg>",encoding="utf8")
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="730" height="270" font-family="sans-serif">',
             '<rect width="100%" height="100%" fill="white"/>',
             '<text x="8" y="20">Общий новый test: V1 (серый) / V2 (зелёный)</text>']
    for i,title in enumerate(("Accuracy","Macro F1","Покрытие","Точность принятых")):
        parts.append(f'<text x="8" y="{54+i*57}">{title}</text>')
        for j,(key,color) in enumerate((("v1","#888"),("v2","#208572"))):
            t = metrics[key]["test"]
            value = (t["accuracy"],t["report"]["macro avg"]["f1-score"],t["policy"]["coverage"],t["policy"]["accuracy"])[i]
            y = 38+i*57+j*20
            parts.extend([f'<rect x="190" y="{y}" width="{420*value}" height="15" fill="{color}"/>',
                          f'<text x="625" y="{y+13}">{value:.3f}</text>'])
    (ROOT/"versions.svg").write_text("".join(parts)+"</svg>",encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description="FitRoom intents: отдельный эксперимент V2")
    cmds = parser.add_subparsers(dest="cmd",required=True)
    for cmd in ("freeze","train","evaluate","info","demo"):
        cmds.add_parser(cmd)
    pred = cmds.add_parser("predict")
    pred.add_argument("text",nargs="+")
    pred.add_argument("--version",choices=["v1","v2"],default="v2")
    a = parser.parse_args()
    if a.cmd=="freeze":
        result = freeze()
    elif a.cmd=="info":
        result = load_json("model.json")
    elif a.cmd=="predict":
        c = IntentClassifier(VERSION if a.version=="v2" else "ru-intent-1")
        result = [dict(text=t,**c.predict(t)) for t in a.text]
    else:
        from .intent_v2_experiment import DEMOS, evaluate, train
        if a.cmd=="train":
            result = train()
        elif a.cmd=="evaluate":
            result = evaluate()
            render()
        else:
            v1,v2 = IntentClassifier(),IntentClassifier(VERSION)
            result = [dict(text=t,truth=y,v1=v1.predict(t),v2=v2.predict(t)) for y,t in DEMOS]
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
