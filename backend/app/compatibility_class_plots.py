from html import escape

from .compatibility_classifier import CLASSES


def render(folder, counts, curves, meta, results):
    colors = ("#287594","#bd581b","#52782b")

    def svg(name,title,body,height):
        text = (f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{height}">'
                '<rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" font-size="14">'
                f'<text x="12" y="23">{escape(title)}</text>{body}</g></svg>')
        (folder/(name+".svg")).write_bytes(text.encode())

    def bars(name,title,data,maximum=1):
        body = ""
        for i,(key,value) in enumerate(data.items()):
            y = 51+24*i
            width = value/maximum*340
            body += (f'<text x="12" y="{y}">{escape(key)}</text><rect x="302" y="{y-12}" '
                     f'width="{width}" height="14" fill="{colors[0]}"/><text x="{310+width}" y="{y}">{value:.4g}</text>')
        svg(name,title,body,60+24*len(data))

    data = {s+" / "+k:v.get(k,0) for s,v in counts.items() for k in CLASSES}
    bars("distribution","Число примеров",data,max(data.values()))
    bars("architectures","Macro F1 на validation",{str(m["architecture"]):m["val_macro_f1"] for m in meta["architectures"]})
    bars("baselines","Macro F1 по выборкам",{s+" / "+n:m["macro"]["f1-score"] for s,d in results.items() for n,m in d.items()})
    bars("class_f1","F1 каждого класса",{s+" / "+k:d["MLP"]["per_class"][k]["f1-score"] for s,d in results.items() for k in CLASSES})
    peak = max(r["loss"] for h in curves.values() for r in h)
    body = ""
    for i,(key,h) in enumerate(curves.items()):
        points = " ".join(f'{20+7*r["epoch"]},{220-170*r["loss"]/peak}' for r in h)
        body += f'<polyline fill="none" stroke="{colors[i]}" points="{points}"/><text x="605" y="{60+24*i}" fill="{colors[i]}">{key}</text>'
    svg("loss",f'Потери train: y = 0 … {peak:.3f}; x = эпохи 1 … {meta["epochs"]}',body,240)
    matrix = results["test"]["MLP"]["matrix"]
    body = ""
    for i,row in enumerate(matrix):
        body += f'<text x="10" y="{91+44*i}">{CLASSES[i]}</text>'
        for j,value in enumerate(row):
            x,y = 205+195*j,66+44*i
            if i==0:
                body += f'<text x="{x}" y="57">{CLASSES[j]}</text>'
            body += f'<rect x="{x}" y="{y}" width="180" height="38" fill="#287594" opacity="{.1+.55*value/max(map(max,matrix))}"/><text x="{x+80}" y="{y+25}">{value}</text>'
    svg("confusion","Test: строки — метки, столбцы — прогноз MLP",body,210)
