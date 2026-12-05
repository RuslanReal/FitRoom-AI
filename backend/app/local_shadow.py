"""Compare the legacy verifier and pair score without authority to change a reply."""
from itertools import combinations
from statistics import mean

from .context_manager import PRODUCTS
from .compatibility_features import SEASONS, OCCASIONS
from .inference_service import Requirements
from .recommendations import eligible, pair_quality, verified

ROLES = {"tops":"верх","shirts":"верх","sweatshirts":"верх","bottoms":"низ",
         "shoes":"обувь","outerwear":"верхний слой","accessories":"дополнение"}


def requirements(c,slots):
    return Requirements(budget=c.budget, minimum=c.budget_min, excluded=c.excluded,
                        required_roles=list(dict.fromkeys(ROLES[k] for k in slots)),
                        gender=c.gender, season=c.season if "season" in c.strict else None,
                        style=c.style if "style" in c.strict else None)


def compare(inference,model,answer,stats):
    c = answer.context
    for outfit in answer.outfits:
        ids = [item.id for item in outfit.items]
        task = getattr(getattr(answer,"state",None),"task",None)
        slots = task.required_slots if task else c.categories
        result = inference.outfit(ids,requirements(c,slots)).result()["status"]
        if (c.pinned_ids or c.slot_requirements or c.category_limits or "colors" in c.strict
                or c.categories or task and task.locked_ids):
            stats["additional_harness_constraints"] += 1
        # These outfits already passed the real Harness including its selection pools.
        stats["inference_"+result] += 1
        if result!="admissible":
            stats["inference_disagreement"] += 1
        if model is None:
            continue
        season = c.season.strip().casefold() if c.season else None
        occasion = c.occasion.strip().casefold() if c.occasion else None
        missing = False
        for field,value,domain in (("season",season,SEASONS),("occasion",occasion,OCCASIONS)):
            if value not in domain:
                stats["mlp_skip_"+("unsupported_" if value else "missing_")+field] += 1
                missing = True
        if missing:
            continue
        first = model.score(ids,season,occasion)
        if first["score"] is None:
            stats["mlp_"+first["status"]] += 1
            continue
        stats["mlp_scored"] += 1
        # Counterfactual only for plain full outfit creation. Never propose it to the client.
        if not stats["reason_create"] or not task or task.type!="create" or task.locked_ids or task.photo_mode:
            continue
        pools = [[p for p in PRODUCTS.values() if p.category==PRODUCTS[i].category and eligible(p,c)] for i in ids]
        for index,pool in enumerate(pools):
            alt = next((ids[:index]+[p.id]+ids[index+1:] for p in pool if p.id!=ids[index]
                        and verified(ids[:index]+[p.id]+ids[index+1:],pools,c)),None)
            if alt:
                other = model.score(alt,season,occasion)["score"]
                def quality(items):
                    return mean(pair_quality(PRODUCTS[a],PRODUCTS[b]) for a,b in combinations(items,2))
                delta = (first["score"]-other)*(quality(ids)-quality(alt))
                stats["mlp_tie" if delta==0 else "mlp_agree" if delta>0 else "mlp_disagree"] += 1
                break
