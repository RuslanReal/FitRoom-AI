"""Standalone SVG plots, without a plotting/runtime dependency."""
from .intent_data import ROOT


def plots(metrics,meta,root=ROOT):
    def bars(name,title,pairs,limit):
        elements = []
        for i,(key,value) in enumerate(pairs):
            y = 54+i*24
            elements.extend([f'<text x="8" y="{y}">{key}</text>',
                             f'<rect x="210" y="{y-13}" width="{360*value/limit}" height="14" fill="#298078"/>',
                             f'<text x="584" y="{y}">{value:.3f}</text>'])
        svg(name,title,670,y+20,elements)
    def svg(name,title,width,height,elements):
        (root/f"{name}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'font-family="sans-serif" font-size="13"><rect width="100%" height="100%" fill="white"/>'
            f'<text x="8" y="23" font-size="17">{title}</text>'+''.join(elements)+'</svg>',encoding="utf8")
    distribution = metrics["distribution"]
    bars("distribution","Размеченные запросы",sorted(distribution.items()),max(distribution.values()))
    bars("comparison","Macro F1 на validation",[(f"{r['algorithm']} / {r['features']} / {r['param']}",r["macro_f1"])
         for r in meta["validation"]],1)
    labels = metrics["classes"]
    bars("class_f1","F1 по классам на test",[(k,metrics["test"]["report"][k]["f1-score"]) for k in labels],1)
    cells = []
    for i,k in enumerate(labels):
        cells.extend([f'<text x="4" y="{233+29*i}">{k}</text>',
                      f'<text transform="translate({192+29*i},208) rotate(-65)">{k}</text>'])
        for j,n in enumerate(metrics["test"]["matrix"][i]):
            x,y = 181+j*29,213+i*29
            cells.extend([f'<rect x="{x}" y="{y}" width="28" height="28" fill="#007588" opacity="{.04+.9*n/max(metrics["test"]["matrix"][i])}"/>',
                          f'<text x="{x+7}" y="{y+19}">{n}</text>'])
    svg("confusion","Test: строки — разметка, столбцы — предсказания",725,665,cells)
