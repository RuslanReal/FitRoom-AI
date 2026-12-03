"""Read-only semantic projection of one FrameSystem snapshot."""
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass
import json
from urllib.parse import quote


# slot -> (relation, target node type)
ATTRIBUTES = {
    "colors": ("HAS_COLOR", "color"),
    "styles": ("HAS_STYLE", "style"),
    "seasons": ("SUITABLE_FOR_SEASON", "season"),
    "purpose": ("SUITABLE_FOR_OCCASION", "occasion"),
    "gender": ("HAS_GENDER", "gender"),
    "outfit_role": ("HAS_OUTFIT_ROLE", "role"),
    "material": ("HAS_MATERIAL", "material"),
    "styling_note": ("HAS_STYLING_NOTE", "note"),
    "accent_candidate": ("HAS_ACCENT_ASSESSMENT", "accent"),
}
RELATIONS = {"IS_A", "INSTANCE_OF", "HAS_CATEGORY", "COMPATIBLE_WITH",
             *(relation for relation, _ in ATTRIBUTES.values())}


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    name: str


@dataclass(frozen=True)
class Edge:
    source: str
    relation: str
    target: str
    layer: str
    owner: str
    basis: str
    mode: str = "explicit"
    context: str = ""

    @property
    def id(self):
        return "|".join(quote(part, safe=":") for part in (self.source, self.relation, self.target))


class SemanticNetwork:
    def __init__(self, nodes, edges):
        self._nodes = {}
        self._edges = {}
        self._out = defaultdict(list)
        self._in = defaultdict(list)
        for node in sorted(nodes, key=lambda n: n.id):
            if node.id in self._nodes:
                raise ValueError(f"Duplicate node: {node.id}")
            self._nodes[node.id] = node
        for edge in sorted(edges, key=lambda e: (e.source, e.relation, e.target)):
            self.node(edge.source)
            self.node(edge.target)
            if edge.relation not in RELATIONS or edge.id in self._edges:
                raise ValueError(f"Invalid or duplicate relation: {edge.id}")
            if edge.relation == "COMPATIBLE_WITH" and not (
                edge.layer == "rule" and edge.mode == "inferred" and edge.context.strip()
                and edge.owner.strip() and edge.basis.strip() and edge.source != edge.target
                and all(self.node(n).kind == "product" for n in (edge.source, edge.target))
            ):
                raise ValueError("Compatibility requires two products, rule evidence and context")
            self._edges[edge.id] = edge
            self._out[edge.source].append(edge)
            self._in[edge.target].append(edge)

    @classmethod
    def from_frames(cls, frames):
        nodes = {}
        edges = []
        for frame in frames.search():
            kind = "product" if frame.kind == "instance" else "class"
            nodes[frame.id] = Node(frame.id, kind, frame.name)
            slots = frames.effective(frame.id)
            if kind == "product":
                category = slots["category"].value
                edges.append(Edge(frame.id, "HAS_CATEGORY", f"class:{category}", "catalog", frame.id, "category"))
            for key, (relation, target_kind) in ATTRIBUTES.items():
                slot = slots.get(key)
                if slot is None:
                    continue
                values = slot.value if isinstance(slot.value, list) else [slot.value]
                for value in values:
                    if value is None or value == "не указан":
                        continue
                    label = str(value).lower() if isinstance(value, bool) else value
                    target = f"{target_kind}:{label}"
                    nodes[target] = Node(target, target_kind, label)
                    edges.append(Edge(frame.id, relation, target, slot.layer, slot.source, key,
                                      "inherited" if slot.source != frame.id else "explicit"))
        for child, relation, parent in frames.relations():
            if relation == "is-a":
                edges.append(Edge(child, "IS_A", parent, "taxonomy", child, "parent"))
            else:
                category = frames.slot(child, "category").value
                basis = f"catalog.category={category}"
                if parent != f"class:{category}":
                    basis += f"; catalog.name={nodes[child].name}; taxonomy.catalog_noun"
                edges.append(Edge(child, "INSTANCE_OF", parent, "taxonomy", parent, basis, "inferred"))
        return cls(nodes.values(), edges)

    def with_compatibility(self, source, target, *, rule, evidence, context):
        """Return a separate, context-scoped view; never mutate the factual graph."""
        if any(e.context and e.context != context for e in self._edges.values()):
            raise ValueError("Cannot combine different contexts")
        edge = Edge(source, "COMPATIBLE_WITH", target, "rule", rule, evidence, "inferred", context)
        return SemanticNetwork(self._nodes.values(), [*self._edges.values(), edge])

    def stats(self):
        return {"nodes": dict(sorted(Counter(n.kind for n in self._nodes.values()).items())),
                "edges": dict(sorted(Counter(e.relation for e in self._edges.values()).items()))}

    def node(self, node_id):
        if node_id not in self._nodes:
            raise ValueError(f"Unknown node: {node_id}")
        return self._nodes[node_id]

    def nodes(self, text="", kind=None):
        query = text.casefold()
        return [n for n in self._nodes.values() if (not kind or n.kind == kind)
                and (query in n.name.casefold() or query in n.id.casefold())]

    def explain(self, edge_id):
        if edge_id not in self._edges:
            raise ValueError(f"Unknown edge: {edge_id}")
        return self._edges[edge_id]

    def links(self, node_id, direction="out", relations=()):
        self.node(node_id)
        if direction not in ("in", "out", "both") or set(relations) - RELATIONS:
            raise ValueError("Invalid direction or relation filter")
        edges = []
        if direction != "in":
            edges.extend(self._out.get(node_id, ()))
        if direction != "out":
            edges.extend(self._in.get(node_id, ()))
        return sorted({e for e in edges if not relations or e.relation in relations},
                      key=lambda e: (e.source, e.relation, e.target))

    def _walk(self, start, depth, direction, relations):
        if depth < 0:
            raise ValueError("Depth must be nonnegative")
        self.node(start)
        parents = {start: None}
        queue = deque([(start, 0)])
        while queue:
            current, level = queue.popleft()
            if level >= depth:
                continue
            for edge in self.links(current, direction, relations):
                nxt = edge.target if edge.source == current else edge.source
                if nxt not in parents:
                    parents[nxt] = current, edge
                    queue.append((nxt, level + 1))
        return parents

    def neighbors(self, start, depth=1, direction="out", relations=()):
        return [self.node(n) for n in self._walk(start, depth, direction, relations) if n != start]

    def path(self, start, end, depth=None, direction="out", relations=()):
        self.node(end)
        parents = self._walk(start, len(self._nodes) if depth is None else depth, direction, relations)
        if end not in parents:
            return None
        steps = []
        while end != start:
            prev, edge = parents[end]
            steps.append((prev, edge, end))
            end = prev
        return steps[::-1]

    def common(self, left, right):
        """Same relation AND same value; exclude taxonomy links, rules and advisory notes."""
        allowed = {"HAS_CATEGORY", *(rel for key, (rel, _) in ATTRIBUTES.items()
                                     if key not in ("styling_note", "accent_candidate"))}
        def facts(product):
            if self.node(product).kind != "product":
                raise ValueError(f"Expected product: {product}")
            return {(e.relation, e.target) for e in self.links(product, relations=allowed)}
        return sorted(facts(left) & facts(right))

    def products(self, conditions, mode="and"):
        """Each condition is one outgoing (relation, target ID); empty AND/OR is invalid."""
        if not conditions or mode not in ("and", "or"):
            raise ValueError("Expected conditions and mode and/or")
        matches = []
        for relation, target in conditions:
            matches.append({e.source for e in self.links(target, "in", (relation,))
                            if self.node(e.source).kind == "product"})
        ids = set.intersection(*matches) if mode == "and" else set.union(*matches)
        return [self.node(n) for n in sorted(ids)]

    def export(self, root=None, depth=1, direction="out", relations=()):
        ids = set(self._nodes) if root is None else set(self._walk(root, depth, direction, relations))
        return {"nodes": [asdict(self.node(n)) for n in sorted(ids)],
                "edges": [dict(id=e.id, **asdict(e)) for e in self._edges.values()
                          if e.source in ids and e.target in ids and (not relations or e.relation in relations)]}

    def dot(self, **selection):
        data = self.export(**selection)
        q = lambda s: json.dumps(s, ensure_ascii=False)
        lines = ["digraph FitRoom {"]
        for n in data["nodes"]:
            lines.append(f'  {q(n["id"])} [label={q(n["name"] + " (" + n["kind"] + ")")}];')
        for e in data["edges"]:
            lines.append(f'  {q(e["source"])} -> {q(e["target"])} [label={q(e["relation"])}];')
        return "\n".join([*lines, "}"]) + "\n"
