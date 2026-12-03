import unittest

from app.recommendations import PRODUCTS, Proposal, interpret, options, respond, validate_context, verified
from app.schemas import Context


def answer(text, context=None, outfits=None, kind="recommendation"):
    proposal = Proposal(action="advice" if kind == "consultation" else "create", kind=kind, explanation="Сумма всего 1 тенге, всё в наличии.",
                        outfits=outfits or [], context_updates=[])
    return respond(text, context or Context(), proposal)


class RecommendationTests(unittest.TestCase):
    def test_different_variants_use_recent_unordered_ids(self):
        first = answer("Собери мужской образ до 40000")
        c = first.context
        seen = {frozenset(c.last)}
        for _ in range(4):
            r = answer("Давай что-нибудь другое", c, outfits=[list(reversed(c.last))])
            key = frozenset(r.context.last)
            self.assertNotIn(key, seen)
            self.assertLessEqual(r.outfits[0].total, 40000)
            seen.add(key)
            c = r.context
        self.assertEqual(len(c.recent), 5)
        only = answer("Собери образ до 18470").context
        exhausted = answer("Предложи другой вариант", only)
        self.assertEqual(exhausted.kind, "no_match")
        self.assertIn("уже были показаны", exhausted.reply)

    def test_typo_extension_and_budget_replanning(self):
        first = answer("Летний образ до 25000").context
        for q in ("А что насчёт аусесуаров?", "Добавь что-нибудь к этому образу", "Хочу дополнить образ"):
            r = answer(q, first)
            self.assertEqual(r.context.intent in ("extend", "accessories"), True)
            self.assertIn("530 ₸", r.introduction)
            self.assertIn("2 990 ₸", r.introduction)
            self.assertIn("аксессуар", r.introduction)
            self.assertTrue(any(PRODUCTS[i].category == "accessories" for i in r.context.last))
            self.assertLessEqual(r.outfits[0].total, 25000)

    def test_semantic_action_without_matching_keyword_and_free_conversation(self):
        c = answer("Летний образ до 25000").context
        p = Proposal(action="alternative", kind="consultation", outfits=[], context_updates=[], explanation="...")
        r = respond("Не то. Скучновато!", c.model_copy(deep=True), p)
        self.assertNotEqual(set(r.context.last), set(c.last))
        p = Proposal(action="chat", kind="consultation", outfits=[], context_updates=[], explanation="Привет! Как настроение?")
        r = respond("Хай!", Context(), p)
        self.assertEqual(r.reply, p.explanation)
        self.assertFalse(r.outfits)
        p.action = "advice"
        p.explanation = "Пусть один оттенок повторится в деталях, а контраст останется мягким."
        self.assertEqual(respond("Как сочетать цвета?", Context(), p).reply, p.explanation)

    def test_untrusted_advice_and_programmatic_intents(self):
        for kind in ("clarification", "consultation"):
            proposal = Proposal(action="advice" if kind == "consultation" else "create", kind=kind, explanation="Возьмите обувь дороже, чтобы уложиться в бюджет.",
                                outfits=[], context_updates=[])
            for query in ("А если иначе?", "Как сочетать цвета?", "Сравни tee_white и pants_linen",
                          "Сколько стоят кеды?", "Подбери образ до 25000"):
                r = respond(query, interpret(Context(), query), proposal)
                self.assertNotIn("дороже", r.reply)
                if "Сравни" in query:
                    self.assertIn("3 490 ₸", r.reply)
                    self.assertIn("12 990 ₸", r.reply)
                if "Подбери" in query:
                    self.assertLessEqual(r.outfits[0].total, 25000)

    def test_accessory_adds_to_total_not_a_separate_budget(self):
        c = Context(budget=25000, last=["tee_white", "pants_jog", "shoe_canvas"], excluded=["acc_hat"])
        r = answer("Добавь аксессуар", c, kind="consultation")
        self.assertEqual(r.context.last[:3], c.last)
        self.assertEqual(len(r.context.last), 4)
        self.assertNotIn("acc_hat", r.context.last)
        self.assertEqual(r.outfits[0].total, sum(PRODUCTS[i].price for i in r.context.last))
        self.assertLessEqual(r.outfits[0].total, 25000)
        c.budget = 18500
        self.assertEqual(answer("Добавь аксессуар", c, kind="clarification").kind, "no_match")
    def test_date_outfit_and_catalog_arithmetic(self):
        r = answer("Мужской образ на свидание до 40 000 ₸", outfits=[["hoodie", "pants_wool", "shoe_boot"]])
        self.assertEqual(r.context.occasion, "свидание")
        self.assertEqual(r.context.gender, "мужской")
        self.assertIn("свидания", r.introduction)
        outfit = r.outfits[0]
        self.assertEqual(len(outfit.items), 3)
        self.assertNotIn("trousers", r.context.last)
        self.assertLessEqual(outfit.total, 40000)
        self.assertEqual(outfit.total, sum(PRODUCTS[p.id].price for p in outfit.items))
        self.assertEqual(outfit.remaining, 40000 - outfit.total)
        self.assertNotIn("1 тенге", r.reply)
        self.assertNotIn("наличии", r.reply)

    def test_summer_strict_vs_preferred_and_budget_change(self):
        first = answer("Образ до 40 000")
        summer = answer("Летний образ до 25 000 ₸", first.context)
        self.assertEqual(summer.context.budget, 25000)
        # The only summer bottom and shoes already cost 22,980; cheapest tee is 3,490.
        self.assertEqual(summer.context.last, ["tee_white", "pants_linen", "shoe_canvas"])
        self.assertEqual((summer.outfits[0].total, summer.outfits[0].remaining), (24470, 530))
        strict = answer("Только товары с меткой лето", summer.context)
        self.assertEqual(strict.kind, "no_match")
        soft = answer("Желательно летний образ", summer.context)
        self.assertLessEqual(soft.outfits[0].total, 25000)
        self.assertTrue(any("лето" in PRODUCTS[item.id].seasons for item in soft.outfits[0].items))

    def test_exclusions_outlive_history_and_are_reversible(self):
        ctx = interpret(Context(), "Исключи худи и джинсы")
        for _ in range(6):
            ctx = answer("Новый образ до 40 000", ctx).context
        excluded = {i for i,p in PRODUCTS.items() if p.name.startswith(("Джинсы", "Худи"))}
        self.assertEqual(set(ctx.excluded), excluded)
        self.assertFalse(excluded.intersection(ctx.last))
        ctx = interpret(ctx, "Теперь можно джинсы")
        self.assertIn("hoodie", ctx.excluded)
        self.assertNotIn("jeans_blue", ctx.excluded)
        self.assertIsNone(interpret(ctx, "Отмени бюджет").budget)

    def test_replace_shoes_preserves_other_items(self):
        before = answer("Подбери образ до 40 000").context
        before.excluded = ["shoe_court"]
        after = answer("Замени обувь", before).context
        self.assertEqual(set(before.last[:-1]), set(after.last[:-1]))
        self.assertNotEqual(before.last[-1], after.last[-1])
        self.assertNotIn("shoe_court", after.last)
        self.assertEqual(after.budget, 40000)
        self.assertLessEqual(sum(PRODUCTS[i].price for i in after.last), 40000)

    def test_concrete_catalog_facts_and_missing_color(self):
        self.assertEqual(answer("Есть ли красное пальто?").kind, "no_match")
        price = answer("Сколько стоит coat_wool?", Context(budget=10000))
        self.assertIn("44 990 ₸ (выше бюджета)", price.reply)
        self.assertIn("Наличие на складе неизвестно", price.reply)
        self.assertFalse(price.outfits)

    def test_reject_invalid_candidates_and_search_even_on_model_no_match(self):
        c = Context(budget=30000)
        pools = options("образ", c)
        for ids in (["unknown"], ["tee_white"]*3, ["shirt", "polo_navy", "polo_knit"],
                    ["hoodie", "pants_wool", "shoe_boot"]):
            self.assertFalse(verified(ids, pools, c))
            self.assertLessEqual(answer("Подбери образ", c, [ids]).outfits[0].total, 30000)
        self.assertTrue(answer("Подбери образ", c, kind="no_match").outfits)
        self.assertFalse(answer("Подбери образ до 100 ₸").outfits)
        with self.assertRaises(ValueError):
            validate_context(Context(excluded=["injected"]))

    def test_plain_consultation_and_untrusted_changes(self):
        p = Proposal(action="advice", kind="consultation", explanation="Попробуйте сочетать разные фактуры.", outfits=[],
                     context_updates=[{"field":"style", "operation":"set", "value":"деловой", "evidence":"деловой"}])
        r = respond("Как сочетать фактуры?", Context(), p)
        self.assertIn("фактур", r.reply)
        self.assertIsNone(r.context.style)
        self.assertEqual(r.outfits, [])
