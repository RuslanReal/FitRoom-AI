from dataclasses import replace
import tempfile
from pathlib import Path
import unittest

from app.catalog import SOURCE
from app.frames import FrameSystem
from app.inference import Activation, Fact, Memory, validate_rules
from app.inference_rules import RULES, rule
from app.inference_service import InferenceService, Requirements


def production(id, input, output, op="copy", **changes):
    r = rule(id,id,input,op,output,"fixture","Test production")
    return Activation(replace(r,**changes),"x",(("x",input),))


class EngineTests(unittest.TestCase):
    def test_typed_facts_and_rule_schema(self):
        for pred, val in (("price",True),("price",-1),("x",False),("roles",("верх",1))):
            with self.assertRaises(ValueError):
                Fact(pred,"x",val,"test")
        self.assertNotEqual(Fact("accent","x",False,"test").id,Fact("accent","x",None,"test").id)
        validate_rules(RULES)
        for bad in (RULES+(RULES[0],),(replace(RULES[0],operation="unknown"),),
                    (replace(RULES[0],inputs=("roles","price")),)):
            with self.assertRaises(ValueError):
                validate_rules(bad)

    def test_single_activation_and_cycle(self):
        seed = Fact("accent","x",True,"fixture")
        a = production("A","accent","accent_signal")
        b = production("B","accent_signal","accent")
        m = Memory([seed],[a,a,b])
        self.assertEqual(m.firings,2)
        self.assertEqual(len(m.facts),2)
        self.assertEqual(m.explain("x","accent_signal")[-1]["premises"],[seed.id])
        self.assertFalse(Memory([], [a,b]).facts)

    def test_conflicts_and_priorities(self):
        seed = Fact("accent","x",True,"fixture")
        hard = production("H","accent","accent_signal",op="not",priority=1)
        soft = production("S","accent","accent_signal",priority=100,strength="advisory")
        weaker = production("L","accent","accent_signal",priority=0)
        tail = production("T","accent_signal","style_signal")
        m = Memory([seed],[soft,tail,weaker,hard])
        self.assertIs(m.facts["x","style_signal"].value,False)
        self.assertEqual(m.facts["x","accent_signal"].rule,"H")
        self.assertEqual({c["other_rule"] for c in m.conflicts},{"L","S"})
        self.assertEqual(m.explain("x","style_signal"),Memory([seed],[tail,hard,soft,weaker]).explain("x","style_signal"))
        with self.assertRaises(ValueError):
            Memory([seed,replace(seed,value=False)],[])

    def test_late_mandatory_conclusion_replaces_tentative_advice(self):
        a = production("S","accent","accent_signal",strength="advisory")
        b = production("B","accent","gender_ok",op="not")
        c = production("C","gender_ok","accent_signal")
        d = production("D","accent_signal","style_signal")
        m = Memory([Fact("accent","x",True,"fixture")],[a,b,c,d])
        self.assertEqual([s["rule"] for s in m.explain("x","style_signal")],[None,"B","C","D"])
        self.assertIs(m.facts["x","style_signal"].value,False)

    def test_limits(self):
        a = production("A","accent","accent_signal")
        seed = Fact("accent","x",True,"fixture")
        for bound in (dict(max_rounds=1),dict(max_facts=1)):
            with self.assertRaises(ValueError):
                Memory([seed],[a],**bound)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.frames = FrameSystem(Path(tmp.name) / "overlay.sqlite3")
        self.service = InferenceService(self.frames)

    def product(self, sku="shoe_boot", **kwargs):
        return self.service.product(sku,Requirements(**kwargs)).result()

    def test_budget_season_and_exclusion(self):
        self.assertEqual(self.product(budget=27990,season="зима")["status"],"admissible")
        r = self.product(budget=27989,season="лето",excluded=["shoe_boot"],preferred=["shoe_boot"])
        self.assertEqual(set(r["violated"]),{"shoe_boot.budget_ok","shoe_boot.season_ok","shoe_boot.exclusion_ok"})
        self.assertIs(r["advisory"]["shoe_boot.preferred_signal"],True)
        self.assertEqual(r["status"],"rejected")

    def test_soft_constraints_and_unknown(self):
        self.assertEqual(self.product(soft_season="лето")["status"],"admissible")
        self.assertFalse(self.product(soft_season="лето")["advisory"]["shoe_boot.season_signal"])
        r = self.product("sneakers",gender="мужской")
        self.assertEqual(r["status"],"unknown")
        self.assertEqual(r["unknown"],["sneakers.gender_ok"])
        self.assertEqual(self.product("sneakers",gender="мужской",budget=0)["status"],"rejected")

    def test_catalog_matches(self):
        req = dict(style="повседневный",occasion="прогулка",category="shoes",gender="женский")
        self.assertEqual(self.product(**req)["status"],"admissible")
        self.assertIn("shoe_boot.category_ok",self.product(category="bottoms")["violated"])

    def test_exact_outfit_total_and_proof(self):
        members = ["tee_white","pants_chino","shoe_boot"]
        ev = self.service.outfit(members,Requirements(budget=40470,minimum=40470))
        trace = ev.explain()
        self.assertEqual(ev.result()["status"],"admissible")
        total, = [s for s in trace if s["rule"]=="O01"]
        self.assertEqual(total["value"],40470)
        self.assertEqual(len(total["premises"]),3)
        self.assertTrue(any(total["id"] in s["premises"] and s["rule"]=="O02" for s in trace))
        self.assertTrue(any("taxonomy:class:shoes:outfit_role:inherited" in s["source"] for s in trace))
        self.assertEqual(trace[-1]["rule"],"O08")
        for req in (Requirements(budget=40469),Requirements(minimum=40471)):
            self.assertEqual(self.service.outfit(members,req).result()["status"],"rejected")

    def test_missing_role_duplicate_and_scoped_role_conflict(self):
        ev = self.service.outfit(["shoe_boot","shoe_boot"])
        r = ev.result()
        self.assertEqual(set(r["violated"]),{"@outfit.unique_ok","@outfit.complete_ok","@outfit.roles_ok"})
        self.assertEqual(ev.memory.facts["@outfit","total"].value,55980)
        self.assertTrue(ev.explain("role_conflict")[-1]["value"])
        self.assertEqual(self.service.outfit(["shoe_boot"],Requirements(required_roles=["обувь"])).result()["status"],
                         "admissible")

    def test_provenance_isolation_and_repeatability(self):
        before = SOURCE.read_bytes()
        self.frames.set_slot("class:boots","accent_candidate",False)
        svc = InferenceService(self.frames)
        ev = svc.product("shoe_boot")
        self.assertIn("overlay:class:boots:accent_candidate:inherited",ev.explain("accent_signal")[0]["source"])
        reference = ev.result()
        svc.product("shoe_boot",Requirements(budget=1))
        self.assertEqual(reference,ev.result())
        self.assertEqual(reference,svc.product("shoe_boot").result())
        self.assertEqual(SOURCE.read_bytes(),before)
