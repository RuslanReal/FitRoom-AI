"""State round-trips over the public API. Only the remote SDK is replaced."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.config import Settings
from app.main import create_app
from app.recommendations import PRODUCTS
from test_backend import client


class DialogueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        sdk = self.enterContext(patch("app.gemini.genai.Client"))
        self.generate = AsyncMock()
        sdk.return_value.aio.__aenter__.return_value.models.generate_content = self.generate
        self.http = client(create_app(Settings(api_key="mock-only", requests_per_minute=100)))
        self.addAsyncCleanup(self.http.aclose)
        self.context = {}
        self.history = []

    async def turn(self, text, action, **extra):
        plan = dict(action=action, explanation="Песочные оттенки хорошо сочетаются с молочным и приглушённым синим.",
                    outfits=[], kind="consultation")
        plan.update(extra)
        self.generate.return_value = SimpleNamespace(text=json.dumps(plan))
        r = await self.http.post("/api/ai/stylist", json={
            "message":text, "context":self.context, "history":self.history[-8:]})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.context = data["context"]
        self.history.extend([{"role":"user","text":text}, {"role":"assistant","text":data["reply"]}])
        for outfit in data["outfits"]:
            ids = [p["id"] for p in outfit["items"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertFalse(set(ids) & set(self.context["excluded"]))
            self.assertEqual(outfit["total"], sum(PRODUCTS[i].price for i in ids))
            if self.context["budget"] is not None:
                self.assertGreaterEqual(outfit["remaining"], 0)
                self.assertEqual(outfit["remaining"], self.context["budget"] - outfit["total"])
        return data

    async def test_single_slot_even_when_provider_requests_a_new_look(self):
        basic = ["polo_knit", "pants_chino", "shoe_canvas"]
        cases = [
            ("Предложи другую обувь", basic, "shoe_canvas", 40000),
            ("Замени верхнюю часть одежды", basic, "polo_knit", 40000),
            ("Предложи другие брюки", basic, "pants_chino", 40000),
            ("Поменяй аксессуар", basic + ["acc_cap"], "acc_cap", 50000),
            ("Замени верхнюю одежду", basic + ["coat_wool"], "coat_wool", 90000),
        ]
        for query, prior, target, budget in cases:
            with self.subTest(query=query):
                self.context = {"budget": budget, "last": prior, "occasion":"свидание"}
                self.history = []
                r = await self.turn(query, "alternative", scope="new", target_ids=["pants_chino"],
                                    outfits=[["tee_white","pants_linen","shoe_court"]])
                self.assertEqual(r["kind"], "recommendation")
                self.assertEqual(self.context["intent"], "replace")
                for outfit in r["outfits"]:
                    actual = {p["id"] for p in outfit["items"]}
                    self.assertEqual(set(prior) - actual, {target})
                    self.assertEqual(len(actual - set(prior)), 1)

    async def test_unaffordable_replacement_preserves_verified_outfit(self):
        prior = ["polo_knit", "pants_chino", "shoe_canvas"]
        self.context = {"budget": 28470, "last": prior, "recent":[prior]}
        r = await self.turn("Предложи другую обувь", "alternative")
        self.assertEqual(r["kind"], "no_match")
        self.assertFalse(r["outfits"])
        self.assertIn("Не хватает", r["reply"])
        self.assertEqual(self.context["last"], prior)
        self.assertEqual(self.context["recent"], [prior])

    async def test_invalid_engine_replacement_is_not_persisted(self):
        prior = ["polo_knit", "pants_chino", "shoe_canvas"]
        self.context = {"budget": 40000, "last": prior}
        with patch("app.recommendations.best_combination", return_value=["tee_white","pants_linen","shoe_court"]):
            r = await self.turn("Предложи другую обувь", "alternative")
        self.assertFalse(r["outfits"])
        self.assertEqual(self.context["last"], prior)

    async def test_preferences_survive_alternative_partial_reset_and_new_look(self):
        await self.turn("Собери образ до 40000", "create")
        await self.turn("Мне не нравится худи и джинсы", "update")
        hoodies = {p.id for p in PRODUCTS.values() if p.name.startswith("Худи")}
        jeans = {p.id for p in PRODUCTS.values() if p.name.startswith("Джинсы")}
        self.assertEqual(set(self.context["excluded"]), hoodies | jeans)
        await self.turn("Предложи другой образ", "alternative")
        self.assertFalse(set(self.context["last"]) & (hoodies | jeans))
        await self.turn("Теперь можно джинсы", "update")
        self.assertEqual(set(self.context["excluded"]), hoodies)
        await self.turn("Отмена бюджета", "update")
        self.assertIsNone(self.context["budget"])
        self.assertEqual(set(self.context["excluded"]), hoodies)
        r = await self.turn("Собери новый образ", "create", scope="new")
        self.assertEqual(r["kind"], "recommendation")
        self.assertEqual(set(self.context["excluded"]), hoodies)
        saved = self.context
        self.context, self.history = {}, []
        await self.turn("Собери новый образ до 30000", "create")
        self.assertEqual(self.context["excluded"], [])
        self.assertIsNone(saved["budget"])

    async def test_eleven_turn_dialogue(self):
        await self.turn("Подбери мужской образ на свидание до 40000 тенге", "create", scope="new")
        self.assertEqual((self.context["budget"], self.context["gender"], self.context["occasion"]),
                         (40000,"мужской","свидание"))
        old = set(self.context["last"])
        await self.turn("Предложи другую обувь", "replace")
        self.assertEqual(len(old - set(self.context["last"])), 1)
        # Even an erroneous context-only classification cannot swallow an explicit outfit request.
        r = await self.turn("Собери летний образ до 25000", "update",
                            context_updates=[{"field":"budget","operation":"set","value":"25000","evidence":"до 25000"}])
        self.assertEqual(r["kind"], "recommendation")
        self.assertEqual((self.context["budget"], self.context["season"], self.context["occasion"]), (25000,"лето",None))
        r = await self.turn("Что насчёт аусесуаров", "accessories")
        self.assertTrue(any(PRODUCTS[i].category == "accessories" for i in self.context["last"]))
        for q in ("Предложи другой вариант", "А ещё какой-нибудь вариант"):
            seen = [set(ids) for ids in self.context["recent"]]
            r = await self.turn(q, "alternative")
            self.assertEqual(r["kind"], "recommendation")
            self.assertNotIn(set(self.context["last"]), seen)
        r = await self.turn("Мне не нравится худи и джинсы", "update")
        self.assertIn("Исключаю", r["reply"])
        self.assertIn("Джинсы", r["reply"])
        excluded = self.context["excluded"]
        r = await self.turn("Отмена бюджета", "update")
        self.assertIsNone(self.context["budget"])
        self.assertFalse(r["outfits"])
        self.assertEqual(self.generate.await_count, 8)
        self.assertEqual(self.context["excluded"], excluded)
        for suffix in ("", "?"):
            r = await self.turn("Какие цвета хорошо сочетаются с бежевым" + suffix, "advice")
            self.assertEqual(r["kind"], "consultation")
            self.assertIn("молочным", r["reply"])
            self.assertEqual(self.context["colors"], [])
        r = await self.turn("Есть ли у вас красное пальто?", "find")
        self.assertIn(PRODUCTS["coat_wool"].name, r["reply"])
        self.assertIn(PRODUCTS["coat_wool"].colors[0], r["reply"])
        self.assertFalse(r["outfits"])
        self.assertEqual(self.generate.await_count, 11)

    async def test_repeated_new_look_and_cancel_during_selection(self):
        for _ in range(2):
            r = await self.turn("Собери летний образ до 25000", "update")
            self.assertEqual(r["kind"], "recommendation")
            self.assertEqual((self.context["season"], self.context["budget"]), ("лето",25000))
        r = await self.turn("Увеличь бюджет до 50000", "update")
        self.assertFalse(r["outfits"])
        self.assertEqual(self.context["budget"], 50000)
        r = await self.turn("Отмени бюджет и собери летний образ", "create", scope="new")
        self.assertEqual(r["kind"], "recommendation")
        self.assertIsNone(self.context["budget"])

    async def test_pending_conflicts_resets_and_old_snapshot(self):
        self.context = {"last":[], "budget":None, "excluded":["hoodie"]}
        for _ in range(2):
            r = await self.turn("Теперь максимум 30000", "update")
            self.assertEqual(self.context["budget"],30000)
            self.assertFalse(r["outfits"])
        r = await self.turn("Собери его сейчас", "clarify")
        self.assertEqual(r["kind"], "recommendation")
        r = await self.turn("Теперь максимум 1000", "update")
        self.assertIn("Превышение", r["reply"])
        self.assertNotIn("остаток", r["reply"].lower())
        for q in ("Цена не важна", "Без ограничений по цене", "Отмени бюджет"):
            self.assertFalse((await self.turn(q, "update"))["outfits"])
            self.assertIsNone(self.context["budget"])
        await self.turn("Теперь можно худи", "update")
        self.assertNotIn("hoodie", self.context["excluded"])
        r = await self.turn("Бюджет до 25000", "update", context_updates=[
            {"field":"budget","operation":"set","value":"25000","evidence":"до 25000"},
            {"field":"budget","operation":"clear","evidence":"Бюджет"}])
        self.assertEqual(r["kind"], "clarification")
        self.assertIsNone(self.context["budget"])
        self.assertEqual((await self.turn("Что дальше?", "bogus"))["kind"], "clarification")
