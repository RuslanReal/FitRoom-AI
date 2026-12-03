import json
import tempfile
import unittest
from pathlib import Path

from app.catalog import SOURCE
from app.frames import FrameSystem
from app.semantic_network import Edge, Node, SemanticNetwork


class SemanticTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.frames = FrameSystem(Path(tmp.name) / "frames.db")
        self.graph = SemanticNetwork.from_frames(self.frames)

    def test_projection_of_catalog_and_unknowns(self):
        catalog = json.loads(SOURCE.read_bytes())["products"]
        products = self.graph.nodes(kind="product")
        self.assertEqual(len(products), 50)
        self.assertEqual({p.id for p in products}, {p["id"] for p in catalog})
        mapping = {"colors": ("HAS_COLOR","color"), "styles": ("HAS_STYLE","style"),
                   "seasons": ("SUITABLE_FOR_SEASON","season"), "purpose": ("SUITABLE_FOR_OCCASION","occasion"),
                   "gender": ("HAS_GENDER","gender"), "material": ("HAS_MATERIAL","material"),
                   "category": ("HAS_CATEGORY","class")}
        for p in catalog:
            for slot, (relation, prefix) in mapping.items():
                values = p[slot] if isinstance(p[slot], list) else [p[slot]]
                links = self.graph.links(p["id"], relations=[relation])
                self.assertEqual({e.target for e in links},
                                 {f"{prefix}:{v}" for v in values if v != "не указан"})
                self.assertTrue(all((e.layer,e.mode,e.basis)==("catalog","explicit",slot) for e in links))
        self.assertFalse(self.graph.nodes("не указан"))

    def test_identity_integrity_and_parallel_relations(self):
        graph = self.graph
        data = graph.export()
        ids = {n["id"] for n in data["nodes"]}
        self.assertEqual(len(ids), len(data["nodes"]))
        self.assertEqual(len({e["id"] for e in data["edges"]}),len(data["edges"]))
        for edge in data["edges"]:
            self.assertTrue({edge["source"],edge["target"]} <= ids)
        edges = [e for e in graph.links("shirt_oxford") if e.target=="class:shirts"]
        self.assertEqual({e.relation for e in edges},{"HAS_CATEGORY","INSTANCE_OF"})
        n = graph.node("shirt_oxford")
        for nodes, links in (([n,n],[]), ([n],edges), ([n,graph.node("class:shirts")],edges*2)):
            with self.assertRaises(ValueError):
                SemanticNetwork(nodes, links)
        self.assertEqual(data, SemanticNetwork.from_frames(self.frames).export())

    def test_search(self):
        g = self.graph
        conditions = [("HAS_COLOR","color:рыжий"),("HAS_STYLE","style:повседневный"),
                      ("SUITABLE_FOR_SEASON","season:зима"),("HAS_CATEGORY","class:shoes")]
        self.assertEqual([n.id for n in g.products(conditions)],["shoe_boot"])
        singles = [{n.id for n in g.products([condition])} for condition in conditions]
        self.assertEqual([n.id for n in g.products(conditions,"or")],sorted(set.union(*singles)))
        self.assertIn(g.node("shoe_boot"),g.nodes("БОТИН",kind="product"))

    def test_walk_path_directions_and_depth(self):
        g = self.graph
        rel = ["INSTANCE_OF","IS_A"]
        nodes = g.neighbors("shoe_boot", 2, relations=rel)
        self.assertEqual([n.id for n in nodes],["class:boots","class:shoes"])
        self.assertIn(g.node("shoe_boot"),g.neighbors("class:shoes",2,"in",rel))
        self.assertIsNone(g.path("shoe_boot","class:wardrobe",2,relations=rel))
        steps = g.path("shoe_boot","class:wardrobe")
        self.assertEqual([e.relation for _,e,_ in steps],["HAS_CATEGORY","IS_A"])
        self.assertIsNone(g.path("class:wardrobe","shoe_boot"))
        self.assertEqual(g.path("shoe_boot","shoe_boot"),[])
        with self.assertRaises(ValueError):
            g.path("missing","shoe_boot")
        with self.assertRaises(ValueError):
            g.links("shoe_boot",relations=["UNKNOWN"])

    def test_cycles_and_disconnected_component(self):
        nodes = [Node(n,"class",n) for n in ("a","b","c")]
        links = [Edge(a,"IS_A",b,"taxonomy",a,"fixture") for a,b in (("a","b"),("b","a"))]
        g = SemanticNetwork(nodes,links)
        self.assertEqual([n.id for n in g.neighbors("a",100)],["b"])
        self.assertIsNone(g.path("a","c",direction="both"))

    def test_common_and_rule_scope(self):
        g = self.graph
        facts = g.common("shoe_boot","shoe_sandal")
        self.assertIn(("HAS_STYLE","style:повседневный"),facts)
        self.assertNotIn(("SUITABLE_FOR_SEASON","season:зима"),facts)
        self.assertNotIn("COMPATIBLE_WITH",g.stats()["edges"])
        inputs = dict(source="shoe_boot",target="pants_wool",rule="test-rule",evidence="fixture")
        with self.assertRaises(ValueError):
            g.with_compatibility(**inputs,context="")
        view = g.with_compatibility(**inputs,context="test-context")
        edge, = view.links("shoe_boot",relations=["COMPATIBLE_WITH"])
        self.assertEqual((edge.layer,edge.mode,edge.context),("rule","inferred","test-context"))
        self.assertFalse(g.links("shoe_boot",relations=["COMPATIBLE_WITH"]))

    def test_overlay_rebuild_and_provenance(self):
        before = SOURCE.read_bytes()
        edge, = self.graph.links("shoe_boot",relations=["HAS_OUTFIT_ROLE"])
        self.assertEqual(self.graph.explain(edge.id),edge)
        self.assertEqual((edge.layer,edge.owner,edge.mode),("taxonomy","class:shoes","inherited"))
        self.frames.set_slot("class:boots","accent_candidate",False)
        rebuilt = SemanticNetwork.from_frames(self.frames)
        accent, = rebuilt.links("shoe_boot",relations=["HAS_ACCENT_ASSESSMENT"])
        self.assertEqual((accent.layer,accent.owner,accent.mode,accent.target),
                         ("overlay","class:boots","inherited","accent:false"))
        self.assertFalse(self.graph.nodes(kind="accent"))
        self.frames.set_slot("shoe_boot","styling_note",None)
        self.assertFalse(SemanticNetwork.from_frames(self.frames).links("shoe_boot",relations=["HAS_STYLING_NOTE"]))
        self.assertEqual(before,SOURCE.read_bytes())

    def test_subgraph_export(self):
        data = json.loads(json.dumps(self.graph.export("shoe_boot",1)))
        self.assertEqual(len(data["nodes"]),11)
        self.assertEqual(len(data["edges"]),15)
        self.assertEqual(self.graph.export("shoe_boot",0)["edges"],[])
        dot = self.graph.dot(root="shoe_boot")
        self.assertEqual(dot.count(" -> "),len(data["edges"]))
        self.assertIn('"shoe_boot" -> "class:boots" [label="INSTANCE_OF"];',dot)
        self.frames.set_slot("shoe_boot","styling_note",'Проверить "тон".')
        self.assertIn(r'\"тон\"',SemanticNetwork.from_frames(self.frames).dot(root="shoe_boot"))
