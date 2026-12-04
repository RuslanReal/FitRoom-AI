"""Permutation-invariant catalog descriptors, independent of supervision."""
from itertools import combinations

from .catalog import load_catalog

SEASONS = ("весна","лето","осень","зима")
OCCASIONS = ("офис","прогулка","активный отдых")
STYLES = ("деловой","повседневный","спортивный")
ROLES = ("upper","bottoms","shoes","outerwear","accessories")
NEUTRAL = {"белый","чёрный","бежевый","серый","кремовый","молочный","песочный","графитовый"}


def role(p):
    return "upper" if p.category in ("shirts","sweatshirts","tops") else p.category


def known(p,key):
    value = getattr(p,key)
    return frozenset(v for v in ([value] if isinstance(value,str) else value or []) if v and v!="не указан")


def describe(items,season,occasion):
    """Named numeric channels; absent/unobserved is masked rather than imputed."""
    n = len(items)
    pairs = n*(n-1)//2
    f = {"item_count":n}
    for category in ("shirts","sweatshirts","tops","bottoms","shoes","outerwear","accessories"):
        f[f"category:{category}"] = sum(p.category==category for p in items)/n
    for r in ROLES:
        f[f"role:{r}"] = sum(role(p)==r for p in items)
    for key,domain,query in (("seasons",SEASONS,season),("purpose",OCCASIONS,occasion),("styles",STYLES,None)):
        for v in domain:
            f[f"{key}:{v}"] = sum(v in known(p,key) for p in items)/n
            if query is not None:
                f[f"context:{key}:{v}"] = int(query==v)
    for key in ("colors","material","styles","seasons","purpose"):
        groups = [known(p,key) for p in items]
        observed = [(a,b) for a,b in combinations(groups,2) if a and b]
        f[f"missing:{key}"] = sum(not a for a in groups)/n
        f[f"observed_pairs:{key}"] = len(observed)/pairs
        f[f"pair_overlap:{key}"] = sum(len(a&b)/len(a|b) for a,b in observed)/max(1,len(observed))
        f[f"distinct:{key}"] = len(set().union(*groups))
    f["neutral_share"] = sum(bool(known(p,"colors")&NEUTRAL) for p in items)/n
    for r in ROLES:
        group = [p for p in items if role(p)==r]
        for name,key,target in (("season","seasons",season),("occasion","purpose",occasion),("business","styles","деловой")):
            f[f"{r}:{name}"] = sum(target in known(p,key) for p in group)/max(1,len(group))
    return f


class Extractor:
    def __init__(self):
        self.products = {p.id:p for p in load_catalog()}

    def vector(self,ids,season,occasion):
        if season not in SEASONS or occasion not in OCCASIONS:
            raise ValueError("unknown_context")
        if isinstance(ids,str) or not 2<=len(ids)<=5 or len(set(ids))!=len(ids):
            raise ValueError("invalid_composition")
        if any(i not in self.products for i in ids):
            raise ValueError("unknown_sku")
        items = [self.products[i] for i in sorted(ids)]
        roles = {role(p) for p in items}
        if len(roles)!=len(items) or len(items)>2 and not set(ROLES[:3])<=roles:
            raise ValueError("unsupported_roles")
        return describe(items,season,occasion)
