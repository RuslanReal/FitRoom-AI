"""Ground, typed production engine. No provider calls or persistent working memory."""
from dataclasses import dataclass
import json
from types import SimpleNamespace

from .budget_manager import within_total
from .inference_rules import RULES, Rule


TYPES = {}
for typ, names in (
    (int, "price budget minimum total"),
    (str, "sku season style occasion category gender soft_season soft_style soft_occasion"),
    (tuple, "seasons styles purposes categories genders roles excluded preferred members required_roles"),
    (bool, "distinct_roles accent budget_ok season_ok style_ok occasion_ok category_ok gender_ok exclusion_ok "
           "preferred_signal season_signal style_signal occasion_signal accent_signal product_ok total_ok "
           "minimum_ok unique_ok complete_ok roles_ok members_ok outfit_ok role_conflict"),
):
    TYPES.update(dict.fromkeys(names.split(), typ))


@dataclass(frozen=True)
class Fact:
    predicate: str
    subject: str
    value: object
    source: str
    rule: str = ""
    premises: tuple = ()

    def __post_init__(self):
        typ = TYPES.get(self.predicate)
        if typ is None or not isinstance(self.subject,str) or not self.subject or not self.source:
            raise ValueError("Invalid predicate, subject or source")
        if self.value is not None:
            if type(self.value) is not typ or (typ is tuple and not all(type(x) is str for x in self.value)):
                raise ValueError(f"Invalid value for {self.predicate}")
            if typ is int and self.value < 0:
                raise ValueError("Negative monetary amount")

    @property
    def key(self):
        return self.subject, self.predicate

    @property
    def id(self):
        return json.dumps([self.subject,self.predicate,self.value],ensure_ascii=False,separators=(",",":"))


def conjunction(values):
    if False in values:
        return False
    return None if None in values else True


def calculate(op, values):
    if op == "all":
        return conjunction(values)
    if op == "covers":
        required, *roles = values
        if required is None:
            return None
        known = {r for group in roles if group for r in group}
        if set(required) <= known:
            return True
        return None if None in roles else False
    if op == "distinct_roles":
        enabled, *roles = values
        if enabled is False:
            return True
        known = [r for group in roles if group for r in group]
        if len(known) != len(set(known)):
            return False if enabled else None
        return None if None in roles else True
    if None in values:
        return None
    if op == "sum":
        return sum(values)
    if op == "copy":
        return values[0]
    if op == "not":
        return not values[0]
    if op == "unique":
        return len(set(values[0])) == len(values[0])
    a,b = values
    return {"cap": lambda: within_total(a,SimpleNamespace(budget=b,budget_min=None)),
            "floor": lambda: within_total(a,SimpleNamespace(budget=None,budget_min=b)),
            "match": lambda: b in a, "audience": lambda: b in a or "унисекс" in a,
            "in": lambda: a in b, "not_in": lambda: a not in b}[op]()


OPS = {"cap","floor","match","audience","in","not_in","all","sum","copy","unique","not","covers","distinct_roles"}
SIGNATURES = {"cap":(int,int),"floor":(int,int),"match":(tuple,str),"audience":(tuple,str),
              "in":(str,tuple),"not_in":(str,tuple),"copy":(bool,),"unique":(tuple,),"not":(bool,)}


def validate_rules(rules):
    ids = set()
    for r in rules:
        if (not all((r.id,r.name,r.description,r.source,r.inputs)) or r.id in ids
            or r.output not in TYPES or r.operation not in OPS or type(r.priority) is not int
            or r.strength not in ("mandatory","advisory")
            or any(k.lstrip("*") not in TYPES and k not in ("@product_checks","@outfit_checks") for k in r.inputs)):
            raise ValueError(f"Invalid rule: {r.id}")
        ids.add(r.id)
        args = tuple(bool if k.startswith("@") else TYPES[k.lstrip("*")] for k in r.inputs)
        variadic = {"all":bool,"sum":int,"covers":tuple}
        if (TYPES[r.output] is not (int if r.operation == "sum" else bool)
            or (r.operation in SIGNATURES and args != SIGNATURES[r.operation])
            or (r.operation == "distinct_roles" and (args[0] is not bool or any(t is not tuple for t in args[1:])))
            or (r.operation in variadic and any(t is not variadic[r.operation] for t in args))):
            raise ValueError(f"Invalid rule signature: {r.id}")


@dataclass(frozen=True)
class Activation:
    rule: Rule
    subject: str
    inputs: tuple  # ground (subject, predicate) references, preserving multiplicity


class Memory:
    def __init__(self, seeds, activations, *, max_rounds=64, max_facts=4096):
        self.facts = {}
        self.conflicts = []
        self.firings = 0
        for f in seeds:
            if f.key in self.facts and self.facts[f.key] != f:
                raise ValueError(f"Contradictory source facts: {f.key}")
            self.facts[f.key] = f
        seeds = self.facts.copy()
        plan = sorted(set(activations), key=lambda a:(a.rule.strength != "mandatory",-a.rule.priority,
                                                      a.rule.id,a.subject,a.inputs))
        validate_rules(set(a.rule for a in plan))
        if len(seeds) > max_facts:
            raise ValueError("Fact limit")
        cache = {}
        proofs = {}
        for _ in range(max_rounds):
            next_facts = seeds.copy()
            conflicts = []
            for a in plan:
                if not all(key in self.facts for key in a.inputs):
                    continue
                args = tuple(self.facts[key] for key in a.inputs)
                # Compute a logical activation once. Refresh its evidence if the winning
                # upstream proof changes without changing the input value.
                signature = (a, tuple((f.id,f.rule) for f in args))
                if signature not in cache:
                    if len(cache) >= max_facts:
                        raise ValueError("Activation limit")
                    cache[signature] = calculate(a.rule.operation,[f.value for f in args])
                    self.firings += 1
                previous = proofs.get(signature)
                if previous is None or any(p is not q for p,q in zip(previous.premises,args)):
                    proofs[signature] = Fact(a.rule.output,a.subject,cache[signature],"production",a.rule.id,args)
                fact = proofs[signature]
                winner = next_facts.setdefault(fact.key,fact)
                if winner.value != fact.value:
                    conflicts.append({"winner":winner.id,"winner_rule":winner.rule,
                                      "other":fact.id,"other_rule":fact.rule})
            if len(next_facts) > max_facts or len(cache) > max_facts:
                raise ValueError("Fact or activation limit")
            stable = {k:(v.value,v.rule) for k,v in next_facts.items()} == {
                k:(v.value,v.rule) for k,v in self.facts.items()}
            self.facts = next_facts
            self.conflicts = conflicts
            if stable:
                return
        raise ValueError("Inference did not converge within round limit")

    def explain(self, subject, predicate):
        root = self.facts[subject,predicate]
        steps = []
        seen = set()
        def visit(fact):
            if id(fact) in seen:
                return
            seen.add(id(fact))
            for premise in fact.premises:
                visit(premise)
            steps.append({"id":fact.id,"subject":fact.subject,"predicate":fact.predicate,"value":fact.value,
                          "source":fact.source,"rule":fact.rule or None,"premises":[p.id for p in fact.premises]})
        visit(root)
        return steps


validate_rules(RULES)
