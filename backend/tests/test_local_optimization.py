import json
import statistics
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.config import Settings
from app.context_manager import PRODUCTS
from app.gemini import GeminiService
from app.recommendations import money
from app.schemas import Context
from app.context_manager import migrate_context
from test_local_processing import request, setup_sdk

DIALOGUES = json.loads(Path(__file__).with_name("xiaomi_dialogues.json").read_bytes())


class OptimizationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        factory = self.enterContext(patch("app.gemini.genai.Client"))
        self.sdk = setup_sdk(factory)
        self.service = GeminiService(Settings(local_ai_mode="active",api_key="mock"),client_factory=factory)

    async def turn(self,text,action="advice",state=None,**kw):
        self.sdk.return_value = SimpleNamespace(text=json.dumps(dict(action=action,kind="consultation",
            explanation="Сочетайте гладкую ткань с одной выраженной фактурой.",outfits=[])))
        return await self.service.reply(request(text,state,**kw))

    async def test_item_limit(self):
        r = await self.turn(DIALOGUES[2][3],"find")
        self.assertEqual([p.id for p in PRODUCTS.values() if p.name+" —" in r.reply],
                         ["shoe_canvas","shoe_court","shoe_run","shoe_sandal"])
        self.assertNotIn("19 990",r.reply)

    async def test_material(self):
        r = await self.turn(DIALOGUES[2][2])
        self.assertIn("хлопок",r.reply)
        self.sdk.assert_not_awaited()

    async def test_remove(self):
        r = await self.turn(DIALOGUES[2][4],"create")
        r = await self.turn(DIALOGUES[2][5],"update",r.state)
        self.assertIsNone(r.state.task.constraints.budget)

    async def test_boundaries_and_units(self):
        for expression,low,high in [
            ("до 15000",0,15000),("не дороже 14990",0,14990),("дешевле 14990",0,14989),
            ("максимум 15000",0,15000),("в пределах 15000",0,15000),
            ("от 9990 до 14990",9990,14990),("не меньше 19990",19990,10**9),
            ("до 15 тысяч",0,15000),("до 15 000 ₸",0,15000),("до 15 тыс. тенге",0,15000),
            ("до 15к",0,15000),("дешевле 7990",0,7989)]:
            with self.subTest(expression=expression):
                r = await self.turn("покажи обувь "+expression)
                expected = [p for p in PRODUCTS.values() if p.category=="shoes" and low<=p.price<=high]
                lines = [f"• {p.name} — {money(p.price)}" for p in sorted(expected,key=lambda p:p.price)]
                self.assertEqual([s for s in r.reply.splitlines() if s.startswith("•")],lines)
                self.assertEqual(r.kind,"consultation" if lines else "no_match")
                self.assertIsNone(r.context.budget)
        self.sdk.assert_not_awaited()

    async def test_inflections_and_references(self):
        for text in ("Цена tee_white.","Какая цена белой футболки?","Почём белая футболка?",
                     "Сколько стоит футболка белого цвета?"):
            self.assertIn("3 490",(await self.turn(text)).reply,text)
        for text in ("Из чего сделана белая футболка?","Какой материал у белой футболки?",
                     "Из какой ткани сшита футболка белого цвета?"):
            self.assertIn("хлопок",(await self.turn(text)).reply,text)
        for text in ("Сравни цену чёрной и белой футболки","Насколько чёрная футболка дороже белой?"):
            self.assertIn("2 000",(await self.turn(text)).reply)
        for text in ("Какая футболка дешевле?","Какая цена футболки?","Из чего она сделана?"):
            self.assertEqual((await self.turn(text)).kind,"clarification")
        history = [{"role":"user","text":"Какая цена белой футболки?"},{"role":"assistant","text":"иная ткань"}]
        for text in ("Какая ткань у этой футболки?","Из чего она сделана?"):
            self.assertIn("хлопок",(await self.turn(text,history=history)).reply)
        self.sdk.assert_not_awaited()

    async def test_cancel_preserves_other_constraints(self):
        state = migrate_context(Context(budget=45000,budget_min=20000,category_limits={"shoes":20000},
            season="осень",occasion="офис",style="деловой",excluded=["shoe_boot"],pinned_ids=["pants_chino"],
            last=["shirt_oxford","pants_chino","shoe_loaf"]))
        for text in ("убери бюджет","без ограничения по цене","больше не ограничивай стоимость",
                     "бюджет больше не важен","цена не имеет значения","теперь без бюджета","сними общий лимит"):
            with self.subTest(text=text):
                r = await self.turn(text,state=state)
                expected = state.model_copy(deep=True)
                expected.task.constraints.budget = expected.task.constraints.budget_min = None
                self.assertEqual(r.state,expected)
                follow = await self.turn("цена tee_white",state=r.state)
                self.assertIsNone(follow.context.budget)
                self.assertEqual(follow.state,expected)
        r = await self.turn("отмени лимит",state=state)
        self.assertEqual(r.kind,"clarification")
        self.assertEqual(r.state.task,state.task)
        self.assertIsNone((await self.turn("отмени лимит",context=Context(budget=45000))).context.budget)
        self.sdk.assert_not_awaited()

    async def test_cloud_cannot_inject_prices(self):
        for mode in ("off","shadow","active"):
            factory = self.enterContext(patch("app.gemini.genai.Client"))
            sdk = setup_sdk(factory)
            proposal = dict(action="explain",kind="recommendation",explanation="Дерби за 1 ₸",outfits=[["shoe_derby"]])
            visual = mode=="active"
            if visual:
                proposal.update(mode="assessment",visual={"garments":["tops"],"colors":["белый"]})
            sdk.return_value = SimpleNamespace(text=json.dumps(proposal))
            svc = GeminiService(Settings(api_key="mock",local_ai_mode=mode),client_factory=factory)
            r = await svc.reply(request("Покажи обувь строго дешевле 14990"),b"mock" if visual else None)
            if visual:
                self.assertEqual(svc.routing.counts["CLOUD"],1)
            self.assertNotIn("Дерби",r.reply)
            self.assertFalse(r.outfits)
            self.assertIn("Совпадений: 3.",r.reply)
            sdk.assert_awaited_once()

    async def test_panel(self):
        actions = [["chat","find","find","compare"],["create","replace","find","update","explain"],
                   ["find","find","advice","find","create","update"]]
        answers = []
        routes = []
        elapsed = []
        for dialogue,plans in zip(DIALOGUES,actions):
            state = None
            for text,action in zip(dialogue,plans):
                prev = self.service.routing.counts.copy()
                r = await self.turn(text,action,state)
                answers.append(r)
                state = r.state
                diff = self.service.routing.counts-prev
                routes.append(next(k for k in ("LOCAL","HYBRID","CLOUD") if diff[k]))
                elapsed.append(diff["local_us"]/1000)
        print("XIAOMI",routes,"mock",self.sdk.await_count,"mean_ms",round(statistics.mean(elapsed),3),
              "p95_ms",round(statistics.quantiles(elapsed,n=100,method="inclusive")[94],3))
        self.assertIn("Здравствуйте",answers[0].reply)
        self.assertIn("3 490",answers[1].reply)
        self.assertIn("Совпадений: 1",answers[2].reply)
        self.assertIn("2 000",answers[3].reply)
        first,changed = answers[4:6]
        self.assertEqual(first.context.occasion,"офис")
        self.assertEqual(len(first.context.last),3)
        self.assertEqual(first.context.last[:2],changed.context.last[:2])
        self.assertLess(changed.outfits[0].total,first.outfits[0].total)
        self.assertIn(money(changed.outfits[0].remaining),answers[6].reply)
        self.assertLessEqual(answers[7].outfits[0].total,40000)
        self.assertNotIn("pants_jog",answers[7].context.last)
        self.assertIn("оговорка",answers[7].reply)
        self.assertEqual(answers[8].state,answers[7].state)
        self.assertTrue(any(PRODUCTS[i].name in answers[8].reply for i in answers[7].context.last))
        self.assertEqual(answers[9].kind,"clarification")
        self.assertFalse(answers[9].context.last)
        self.assertIn("3 490",answers[10].reply)
        self.assertIn("хлопок",answers[11].reply)
        self.assertIn("14 990",answers[12].reply)
        self.assertNotIn("19 990",answers[12].reply)
        self.assertLessEqual(answers[13].outfits[0].total,30000)
        self.assertEqual(answers[14].context.last,answers[13].context.last)
        self.assertIsNone(answers[14].state.task.constraints.budget)
        self.assertIn("снято",answers[14].reply)
        self.assertGreater(self.service.routing.counts["mlp_skip_missing_occasion"],0)
        self.assertEqual(self.service.routing.counts["mlp_unknown_context"],0)
        self.sdk.assert_not_awaited()
