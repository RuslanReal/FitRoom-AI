import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from app.catalog import SOURCE, compact_catalog, load_catalog
from app.gemini import SYSTEM_INSTRUCTION


class CatalogTests(unittest.TestCase):
    def test_shared_catalog_and_provider_projection(self):
        products = load_catalog()
        self.assertEqual(Counter(p.category for p in products), dict(tops=8, shirts=6, sweatshirts=6,
                         bottoms=8, outerwear=6, shoes=8, accessories=8))
        self.assertEqual(len({p.id for p in products}), 50)
        data = json.loads(SOURCE.read_bytes())
        self.assertEqual([(p.id, p.price, p.sizes) for p in products],
                         [(r["id"], r["price"], r["sizes"]) for r in data["products"]])
        compact = compact_catalog(products)
        self.assertNotIn(compact, SYSTEM_INSTRUCTION)
        self.assertEqual(len(compact.splitlines()), 51)
        self.assertNotIn("product_tee_white", compact)
        self.assertNotIn(products[0].description, compact)
        self.assertNotIn("hoodie|", compact_catalog(products[4:]))

    def test_no_fallback_on_missing_or_invalid_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "products.json"
            for content in (None, b"{", b'{"schemaVersion":2,"products":[]}'):
                if content is not None:
                    path.write_bytes(content)
                with self.assertRaisesRegex(RuntimeError, "каталог"):
                    load_catalog(path)
            for change in ({"id": "shirt"}, {"category": "bad"}, {"price": -1}, {"sizes": []}, {"name": " "}):
                data = json.loads(SOURCE.read_bytes())
                data["products"][0].update(change)
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(RuntimeError):
                    load_catalog(path)
