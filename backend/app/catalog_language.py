"""Closed noun phrases: product identity comes from the catalog, not a learned label."""
import re

from .context_manager import PRODUCTS, norm, word_color

CATEGORIES = {"обувь":"shoes","рубашки":"shirts","низ":"bottoms","аксессуары":"accessories",
              "верхняя одежда":"outerwear","худи и свитшоты":"sweatshirts"}
NOUNS = {"футболк":"футболка","рубашк":"рубашка","куртк":"куртка","кед":"кеды",
         "кроссовк":"кроссовки","брюк":"брюки","ботинк":"ботинки","свитшот":"свитшот",
         "джинс":"джинсы","шапк":"шапка","сумк":"сумка","лофер":"лоферы"}
ENDING = r"(?:а|у|и|е|ой|ою|ы|ах|ов|ами)?"
FACT = re.compile(r"(?P<price>сколько сто(?:ит|ят)|(?:какая )?цена|почем)|"
                  r"(?P<material>материал|из (?:какого материала|какой ткани|чего) (?:сделан[аыо]?|сшит[аыо]?)|"
                  r"(?:какой материал|какая ткань) у)|(?P<sizes>размеры|какие размеры у)|"
                  r"(?P<description>характеристики)")


def fact_request(text):
    m = FACT.match(text)
    if m and text[m.end():].startswith(" "):
        return m.lastgroup,text[m.end():].strip()
    m = re.fullmatch(r"из чего (он[аои]?) (?:сделан[аыо]?|сшит[аыо]?)",text)
    return ("material",m[1]) if m else (None,None)


def exact(text):
    name = text.removeprefix("«").removesuffix("»")
    for p in PRODUCTS.values():
        if name.replace(" ","_")==p.id or name==norm(p.name):
            return p.id


def noun_color(text):
    noun = color = None
    for word in text.split():
        if word in ("цвета","цвет","этой","этого","эта","эти"):
            continue
        shade = word_color(word)
        if shade and color is None:
            color = shade
            continue
        kind = next((v for k,v in NOUNS.items() if re.fullmatch(k+ENDING,word)),None)
        if not kind or noun:
            return None,None
        noun = kind
    return noun,color


def candidates(text, *, noun_hint=None, graph=None):
    sku = exact(text)
    if sku:
        return [sku]
    noun,color = noun_color(text)
    noun = noun or noun_hint
    if not noun and not color:
        return None
    if graph and color:
        if not graph.nodes(kind="color",text=color):
            return []
        pool = [n.id for n in graph.products([("HAS_COLOR","color:"+color)])]
    else:
        pool = PRODUCTS
    return [i for i in pool if (not noun or noun in norm(PRODUCTS[i].name).split())
            and (not color or color in PRODUCTS[i].colors)]


def resolve(text,c,history,graph):
    reference = re.search(r"\b(?:этой|этого|эта|эти|он|она|они|оно)\b",text)
    if not reference:
        return candidates(text,graph=graph)
    ids = c.last
    if history:
        _,prior = fact_request(norm(history[-2].text).rstrip("."))
        if not prior:
            return []
        ids = candidates(prior,graph=graph) or []
    noun,_ = noun_color(text)
    if not noun and text not in ("он","она","они","оно"):
        return None
    return [i for i in ids if not noun or noun in norm(PRODUCTS[i].name).split()]


def comparison(text,graph):
    m = (re.fullmatch(r"(?:сравни (?:цены|цену|стоимость)|что дешевле) (.+?) и (.+)",text)
         or re.fullmatch(r"насколько (.+?) (?:дороже|дешевле) (.+)",text))
    if not m:
        return None
    left,right = m.groups()
    args = []
    for phrase,other in ((left,right),(right,left)):
        noun,color = noun_color(phrase)
        hint = noun_color(other)[0] if color and not noun else None
        args.append(candidates(phrase,noun_hint=hint,graph=graph) or [])
    return args
