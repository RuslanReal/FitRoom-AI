import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.catalog import SOURCE
from app.frames import TAXONOMY, FrameError, FrameSystem, SlotValue


class FrameTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "overlay.sqlite3"
        self.kb = FrameSystem(self.path)

    def test_catalog_projection(self):
        products = json.loads(SOURCE.read_bytes())["products"]
        frames = [f for f in self.kb.search() if f.kind == "instance"]
        self.assertEqual(len(frames),50)
        self.assertEqual({f.id for f in frames},{p["id"] for p in products})
        for product in products:
            own = self.kb.own(product["id"])
            self.assertEqual({k:v.value for k,v in own.items()},product)
        self.assertFalse(self.path.exists())

    def test_relations_and_provenance(self):
        self.assertEqual([f.id for f in self.kb.parents("shoe_boot")],
                         ["class:boots","class:shoes","class:wardrobe"])
        edges = self.kb.relations()
        self.assertIn(("shoe_boot","instance-of","class:boots"),edges)
        self.assertIn(("class:boots","is-a","class:shoes"),edges)
        self.assertEqual(self.kb.slot("shoe_boot","outfit_role"),SlotValue("обувь","class:shoes","taxonomy"))
        self.assertEqual(self.kb.slot("shoe_boot","price"),SlotValue(27990,"shoe_boot","catalog"))

    def test_search(self):
        kb = self.kb
        self.assertIn(kb.frame("shoe_boot"),kb.search("БОтИН",where={"outfit_role":"обувь","price":27990}))
        self.assertEqual(kb.search("SHOE_BOOT",where={"outfit_role":"обувь"},own_only=True),[])
        self.assertEqual(kb.search("shoe_boot",where={"category":"shoes"},own_only=True),[kb.frame("shoe_boot")])

    def test_overrides_and_reset_after_reload(self):
        before = SOURCE.read_bytes()
        kb = self.kb
        kb.set_slot("class:boots","styling_note","Проверить сочетание.")
        self.assertEqual(kb.slot("shoe_boot","styling_note"),SlotValue("Проверить сочетание.","class:boots","overlay"))
        kb.set_slot("shoe_boot","styling_note",None)
        kb = FrameSystem(self.path)
        self.assertEqual(kb.slot("shoe_boot","styling_note"),SlotValue(None,"shoe_boot","overlay"))
        self.assertEqual(kb.search(where={"styling_note":None}),[kb.frame("shoe_boot")])
        kb.reset_slot("shoe_boot","styling_note")
        self.assertEqual(FrameSystem(self.path).slot("shoe_boot","styling_note").source,"class:boots")
        kb.reset_slot("class:boots","styling_note")
        self.assertEqual(kb.slot("shoe_boot","styling_note").source,"class:shoes")
        self.assertIsNone(kb.slot("shoe_boot","accent_candidate"))
        self.assertEqual(before,SOURCE.read_bytes())

    def test_edits_do_not_clobber_other_writers(self):
        other = FrameSystem(self.path)
        self.kb.set_slot("class:boots","accent_candidate",True)
        other.set_slot("shoe_boot","accent_candidate",False)
        self.kb.reload()
        self.assertIs(self.kb.slot("class:boots","accent_candidate").value,True)
        self.assertIs(self.kb.slot("shoe_boot","accent_candidate").value,False)

    def test_protected_and_invalid_slots(self):
        for slot in ("id","name","category","price","material","colors","outfit_role","parent","unexpected"):
            with self.subTest(slot=slot), self.assertRaises(FrameError):
                self.kb.set_slot("shoe_boot",slot,"other")
            with self.assertRaises(FrameError):
                self.kb.reset_slot("shoe_boot",slot)
        for key, bad in (("accent_candidate",1),("accent_candidate","false"),("styling_note",["note"])):
            with self.assertRaises(FrameError):
                self.kb.set_slot("shoe_boot",key,bad)
        self.assertFalse(self.path.exists())

    def test_invalid_taxonomies(self):
        for defect in ("cycle","missing parent","duplicate","bad type"):
            data = json.loads(TAXONOMY.read_bytes())
            nodes = data["prototypes"]
            if defect == "cycle":
                nodes[0]["parent"] = nodes[-1]["id"]
            elif defect == "missing parent":
                nodes[1]["parent"] = "class:nothing"
            elif defect == "duplicate":
                nodes.append(nodes[0])
            else:
                nodes[0]["slots"] = {"outfit_role":False}
            path = self.path.with_suffix(".json")
            path.write_text(json.dumps(data), encoding="utf8")
            with self.subTest(defect=defect), self.assertRaises(FrameError):
                FrameSystem(self.path,taxonomy=path)

    def test_corrupt_overlay_is_not_reinitialized(self):
        for content in (b"",b"not a database"):
            self.path.write_bytes(content)
            with self.assertRaises(FrameError):
                FrameSystem(self.path)
            with self.assertRaises(FrameError):
                self.kb.set_slot("shoe_boot","styling_note","new")
            self.assertEqual(self.path.read_bytes(),content)

    def test_invalid_persisted_slot_blocks_edits(self):
        self.kb.set_slot("shoe_boot","accent_candidate",False)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE overrides SET slot='price', value='1'")
        db.close()
        with self.assertRaises(FrameError):
            self.kb.reload()
        with self.assertRaises(FrameError):
            self.kb.reset_slot("shoe_boot","accent_candidate")
