"""Small dependency-free SVG figures."""
from collections import Counter
from html import escape
from .compatibility_data import ROOT


def render(rows,curves,metrics,errors,net):
    def save(name,title,body,height):
        (ROOT/(name+".svg")).write_bytes((f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{height}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" font-size="14"><text x="12" y="23">{escape(title)}</text>{body}</g></svg>').encode())

    def bars(name,title,data):
        body = ""
        for i,(label,v) in enumerate(data.items()):
            y = 48+22*i
            w = 380*v/max(data.values())
            body+=f'<text x="12" y="{y}">{escape(label)}</text><rect x="235" y="{y-12}" width="{w}" height="14" fill="#247891"/><text x="{244+w}" y="{y}">{v:.4g}</text>'
        save(name,title,body,65+22*len(data))

    bins = Counter(min(9,int(r["target"]*10)) for r in rows)
    bars("distribution","Целевые оценки: интервалы шириной 0.1",{f"{i/10:.1f}–{(i+1)/10:.1f}":bins[i] for i in range(10)})
    for key in ("loss","val_mae"):
        body = ""
        peak = max(r[key] for history in curves.values() for r in history)
        for i,((label,history),color) in enumerate(zip(curves.items(),("#006699","#d04010","#609000","#775599"))):
            points = " ".join(f"{35+10*j},{225-180*r[key]/peak}" for j,r in enumerate(history))
            body+=f'<polyline points="{points}" fill="none" stroke="{color}"/><text x="650" y="{55+i*24}" fill="{color}">{label}</text>'
        save(key,f"{key}: y = 0 … {peak:.4f}; x = эпохи 1 … 60",body,250)
    bars("architectures","Минимальная внешняя validation MAE",{k:min(r["val_mae"] for r in h) for k,h in curves.items()})
    bars("baselines","MAE по независимым панелям",{s+" / "+k:r["mae"] for s in ("test","challenge","cold") for k,r in metrics[s].items()})
    bars("errors","Абсолютные ошибки MLP: число примеров",{f"{s} / {a}–{b}":sum(a<=abs(r["prediction"]-r["target"])<b for r in rs) for s,rs in errors.items() for a,b in ((0,.1),(.1,.25),(.25,1.01))})
    dims = [len(net["features"]),*(len(b) for b in net["biases"])]
    body = ""
    for i,n in enumerate(dims):
        x = 60+175*i
        body+=f'<rect x="{x}" y="58" width="95" height="42" fill="#cef"/><text x="{x+12}" y="84">{n} units</text>'
        if i<len(dims)-1:
            body+=f'<path d="M {x+95} 79 h 80" stroke="black"/>'
    save("network","Обученная полносвязная сеть: размерности слоёв",body,136)
