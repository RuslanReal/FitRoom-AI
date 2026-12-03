"""Bind v1 productions to a single, structured catalog evaluation."""
from pydantic import BaseModel, ConfigDict, Field

from .frames import FrameSystem
from .semantic_network import SemanticNetwork
from .inference import Activation, Fact, Memory
from .inference_rules import RULES


class Requirements(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    budget: int | None = Field(None,ge=0)
    minimum: int | None = Field(None,ge=0)
    season: str | None = None
    style: str | None = None
    occasion: str | None = None
    category: str | None = None
    gender: str | None = None
    soft_season: str | None = None
    soft_style: str | None = None
    soft_occasion: str | None = None
    excluded: list[str] = Field(default_factory=list)
    preferred: list[str] = Field(default_factory=list)
    required_roles: list[str] = Field(default_factory=lambda:["верх","низ","обувь"])
    distinct_roles: bool = True


ATTRS = {
    "seasons":"SUITABLE_FOR_SEASON","styles":"HAS_STYLE","purposes":"SUITABLE_FOR_OCCASION",
    "categories":"HAS_CATEGORY","genders":"HAS_GENDER","roles":"HAS_OUTFIT_ROLE",
}
REQUEST_TYPES = {"season":"season","style":"style","occasion":"occasion","category":"class","gender":"gender"}


class Evaluation:
    def __init__(self, memory, subject, goal, checks, advisory):
        self.memory = memory
        self.subject = subject
        self.goal = goal
        self.checks = checks
        self.advisory = advisory

    def explain(self, predicate=None, subject=None):
        return self.memory.explain(subject or self.subject,predicate or self.goal)

    def result(self):
        facts = self.memory.facts
        value = facts[self.subject,self.goal].value
        def selected(keys):
            return {f"{s}.{p}":facts[s,p].value for s,p in keys}
        checks = selected(self.checks)
        return {"status":{True:"admissible",False:"rejected",None:"unknown"}[value],
                "satisfied":[k for k,v in checks.items() if v is True],
                "violated":[k for k,v in checks.items() if v is False],
                "unknown":[k for k,v in checks.items() if v is None],
                "advisory":selected(self.advisory),"trace":self.explain(),
                "conflicts":self.memory.conflicts}


class InferenceService:
    def __init__(self, frames=None):
        self.frames = frames if frames is not None else FrameSystem()
        self.graph = SemanticNetwork.from_frames(self.frames)

    def product(self, sku, requirements=None):
        return self._evaluate([sku],requirements,False)

    def outfit(self, members, requirements=None):
        return self._evaluate(list(members),requirements,True)

    def _evaluate(self, members, requirements, outfit):
        req = requirements or Requirements()
        if not 1 <= len(members) <= 50:
            raise ValueError("Expected 1–50 catalog positions")
        for sku in [*members,*req.excluded,*req.preferred]:
            if self.graph.node(sku).kind != "product":
                raise ValueError("Expected catalog product")
        if req.budget is not None and req.minimum is not None and req.minimum > req.budget:
            raise ValueError("Empty budget range")
        if not outfit and req.minimum is not None:
            raise ValueError("Minimum is an outfit constraint")
        seeds = []
        request = {}
        for key,val in req.model_dump().items():
            if val is None:
                continue
            kind = REQUEST_TYPES.get(key.removeprefix("soft_"))
            if kind:
                node = self.graph.node(f"{kind}:{val}")
                if key == "category" and not self.graph.links(node.id,"in",["HAS_CATEGORY"]):
                    raise ValueError("Expected a catalog category, not a parent or subclass")
            if key == "required_roles":
                for role in val:
                    self.graph.node(f"role:{role}")
            request[key] = ("@request",key)
            seeds.append(Fact(key,"@request",tuple(val) if isinstance(val,list) else val,"request"))

        plan = []
        checks = []
        advisory = []
        for sku in sorted(set(members)):
            price = self.frames.slot(sku,"price")
            seeds.extend([Fact("sku",sku,sku,"catalog:id"),
                          Fact("price",sku,price.value,f"frame:{price.source}:{price.layer}:price")])
            for pred, rel in {**ATTRS,"accent":"HAS_ACCENT_ASSESSMENT"}.items():
                edges = self.graph.links(sku,relations=[rel])
                labels = tuple(e.target.split(":",1)[1] for e in edges)
                val = labels or None
                if pred == "accent":
                    val = labels[0]=="true" if labels else None
                source = "; ".join(f"graph:{e.id} {e.layer}:{e.owner}:{e.basis}:{e.mode}" for e in edges)
                seeds.append(Fact(pred,sku,val,source or f"graph:{sku}:{rel}:unknown"))
            local = []
            for r in (rule for rule in RULES if rule.id.startswith("P")):
                if r.inputs == ("@product_checks",):
                    args = tuple(local)
                else:
                    if any(k in Requirements.model_fields and k not in request for k in r.inputs):
                        continue
                    if "preferred" in r.inputs and not req.preferred:
                        continue
                    args = tuple(request.get(k,(sku,k)) for k in r.inputs)
                    (local if r.strength == "mandatory" else advisory).append((sku,r.output))
                plan.append(Activation(r,sku,args))
            checks.extend(local)
        subject = members[0]
        goal = "product_ok"
        if outfit:
            subject,goal = "@outfit","outfit_ok"
            seeds.append(Fact("members",subject,tuple(members),"request:outfit"))
            local = []
            for r in (rule for rule in RULES if rule.id.startswith("O")):
                if any(k in Requirements.model_fields and k not in request for k in r.inputs):
                    continue
                args = []
                for k in r.inputs:
                    if k == "@outfit_checks":
                        args.extend(local)
                    elif k.startswith("*"):
                        args.extend((sku,k[1:]) for sku in members)
                    else:
                        args.append(request.get(k,(subject,k)))
                plan.append(Activation(r,subject,tuple(args)))
                if r.output.endswith("_ok") and r.output != goal:
                    local.append((subject,r.output))
            checks.extend(local)
        return Evaluation(Memory(seeds,plan),subject,goal,checks,advisory)
