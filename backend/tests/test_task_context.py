"""Contract 2 with negotiated stylist state; mock only the remote model."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from unittest import IsolatedAsyncioTestCase

from app.config import Settings
from app.main import create_app
from app.context_manager import PRODUCTS
from test_backend import client
from test_photos import picture


class TaskTests(IsolatedAsyncioTestCase):
    async def test_photo_owns_pending_task_and_delegated_choices(self):
        await self.turn("Собери летний образ до 45к","create")
        summer = self.state["task"]
        meta = json.dumps(dict(context_version=2,state=self.state,message=
            "Проанализируй мой образ и предложи дополнения до 30 тысяч, на обувь не больше 100")).encode()
        visual = dict(garments=["sweatshirts","bottoms"],colors=["красный","чёрный"],
                      style="повседневный",observations=[dict(category="sweatshirts",garment="худи",color="красный"),
                      dict(category="bottoms",garment="брюки",color="чёрный")])
        self.sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="create",relation="continue",
            kind="recommendation",mode="complement",visual=visual,purchases=["shoes"],outfits=[],explanation="")))
        response = await self.http.post("/api/ai/stylist/photo",
            content=len(meta).to_bytes(4,"big")+meta+picture(),headers={"Content-Type":"application/octet-stream"})
        self.assertEqual(response.status_code,200,response.text)
        result = response.json()
        self.assertEqual(result["kind"],"no_match")
        blocked = result["state"]
        task = blocked["task"]
        self.assertNotEqual(task["task_id"],summer["task_id"])
        self.assertEqual(task["last_verified_ids"],[])
        self.assertEqual(task["photo_mode"],"complement")
        self.assertEqual(task["constraints"]["budget"],30000)
        self.assertIsNone(task["constraints"]["season"])
        self.assertEqual(task["status"],"blocked")
        for answer in ("На твоё усмотрение","Выбери сам","Предложи что-нибудь подходящее"):
            self.state = blocked
            r = await self.turn(answer,"resume","new",mode="ordinary",purchases=["accessories"])
            self.assertEqual(r["kind"],"recommendation")
            item, = r["outfits"][0]["items"]
            self.assertEqual(PRODUCTS[item["id"]].category,"accessories")
            self.assertEqual(self.state["task"]["task_id"],task["task_id"])
            self.assertEqual(self.state["task"]["visual"],task["visual"])
            self.assertEqual(r["context"]["category_limits"],{"shoes":100})
            self.assertEqual(r["outfits"][0]["remaining"],30000-item["price"])
            parts = self.sdk.await_args.kwargs["contents"][-1].parts
            self.assertTrue(all(part.inline_data is None for part in parts))
        snapshot = self.state
        why = await self.turn("Объясни, почему это подходит к моей одежде","explain",calls=0)
        for fact in ("худи","брюки","красный",item["name"]):
            self.assertIn(fact,why["reply"])
        self.assertEqual(snapshot,self.state)
        r = await self.turn("Покажи другой вариант","create","new",mode="assessment")
        self.assertEqual(len(r["outfits"][0]["items"]),1)
        self.assertNotIn(item["id"],r["context"]["last"])
        self.assertEqual(r["context"]["budget"],30000)
        self.state = None
        r = await self.turn("На твоё усмотрение","create",calls=0)
        self.assertEqual(r["kind"],"clarification")
        self.assertIsNone(self.state["task"])

    async def test_office_upgrade_is_only_a_quote(self):
        r = await self.turn("Собери образ с рубашкой для офиса до 40 тысяч","create")
        self.assertEqual(r["kind"],"recommendation")
        self.assertTrue(all(o["total"]<=40000 for o in r["outfits"]))
        self.assertEqual(r["context"]["budget"],40000)
        for fact in ("Необязательная альтернатива","Рубашка Оксфорд","Брюки Чинос","Лоферы","40 970 ₸","970 ₸"):
            self.assertIn(fact,r["introduction"])
        r = await self.turn("Увеличь до 45 тысяч","update")
        self.assertNotIn("Необязательная альтернатива",r["introduction"])
        self.assertTrue(all("деловой" in PRODUCTS[i].styles for i in r["context"]["last"]))
        r = await self.turn("Собери образ с рубашкой для офиса до 40 тысяч, на обувь до 15к","create")
        self.assertNotIn("Необязательная альтернатива",r["introduction"])

    async def test_new_photo_clarification_commits_before_any_cards(self):
        await self.turn("Собери летний образ","create")
        old = self.state["task"]["task_id"]
        message = "Проанализируй мой образ и предложи дополнения до 30 тысяч"
        meta = json.dumps(dict(context_version=2,state=self.state,message=message)).encode()
        self.sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="clarify",relation="ambiguous",
            kind="clarification",mode="assessment",visual=dict(garments=["tops","bottoms"],colors=["красный","чёрный"]),
            purchases=[],outfits=[],explanation="",clarification="Что предпочитаете: обувь или аксессуар?")))
        response = await self.http.post("/api/ai/stylist/photo",
            content=len(meta).to_bytes(4,"big")+meta+picture(),headers={"Content-Type":"application/octet-stream"})
        result = response.json()
        self.assertEqual(result["kind"],"clarification")
        self.state = json.loads(json.dumps(result["state"]))
        task = self.state["task"]
        self.assertNotEqual(old,task["task_id"])
        self.assertEqual(task["goal"],message)
        self.assertEqual(task["status"],"awaiting_answer")
        self.assertEqual(task["constraints"]["budget"],30000)
        self.assertEqual(task["last_verified_ids"],[])
        pending = self.state
        chosen = await self.turn("На твоё усмотрение","resume","new",mode="ordinary")
        self.assertEqual(chosen["kind"],"recommendation")
        self.assertEqual(self.state["task"]["task_id"],task["task_id"])
        self.assertEqual(chosen["context"]["budget"],30000)
        self.assertEqual(len(chosen["outfits"][0]["items"]),1)
        self.state = pending
        r = await self.turn("Аксессуар","clarify","new",mode="ordinary",purchases=[])
        self.assertEqual(r["kind"],"recommendation")
        item, = r["outfits"][0]["items"]
        self.assertEqual(PRODUCTS[item["id"]].category,"accessories")
        self.assertEqual(self.state["task"]["task_id"],task["task_id"])
        self.assertEqual(r["context"]["budget"],30000)
    async def test_explanations_use_last_cards_without_changing_snapshot(self):
        await self.turn("Подбери образ до 70к","create")
        await self.turn("Покажи ещё","alternative")
        saved = json.loads(json.dumps(self.state))
        selected = [PRODUCTS[i] for i in saved["task"]["last_verified_ids"]]
        for text in ("Почему ты выбрал эти вещи?","Объясни, почему они сочетаются",
                     "Почему эта обувь подходит?","Подойдёт ли этот образ для офиса?"):
            answer = await self.turn(text,"create","new",calls=0)
            self.assertEqual(self.state,saved)
            self.assertEqual(answer["kind"],"consultation")
            self.assertFalse(answer["outfits"])
            self.assertNotIn("₸",answer["reply"])
            self.assertTrue(any(p.name in answer["reply"] for p in selected))
            if "обувь" in text:
                self.assertIn(next(p.name for p in selected if p.category=="shoes"),answer["reply"])
            if "офиса" in text:
                self.assertIn("офис",answer["reply"])
        semantic = await self.turn("Разбери последний вариант подробнее","explain","new")
        self.assertEqual(self.state,saved)
        self.assertFalse(semantic["outfits"])
        self.assertTrue(any(p.name in semantic["reply"] for p in selected))
        self.state = None
        empty = await self.turn("Почему ты выбрал эти вещи?","advice",calls=0)
        self.assertEqual(empty["kind"],"clarification")
        self.assertIsNone(self.state["task"])
        self.assertEqual(self.sdk.await_count,3)

    async def test_seasonal_clash_reranked_unless_requested(self):
        unusual = ["tee_white","pants_linen","shoe_boot"]
        base = "Собери образ с белой футболкой и песочными брюками"
        r = await self.turn(base,"create",outfits=[unusual])
        self.assertTrue(set(unusual[:2]) <= set(r["context"]["last"]))
        shoe = next(PRODUCTS[i] for i in r["context"]["last"] if PRODUCTS[i].category=="shoes")
        self.assertNotEqual(shoe.seasons,["зима"])
        r = await self.turn(base+" и рыжими ботинками","create",outfits=[unusual])
        self.assertEqual(set(r["context"]["last"]),set(unusual))
        reason = await self.turn("Объясни, почему эта обувь подходит","advice",calls=0)
        self.assertIn("жарко",reason["reply"])
        self.assertIn(PRODUCTS["shoe_boot"].name,reason["reply"])
    async def test_noisy_budget_commands_keep_direction_and_last_good_range(self):
        await self.turn("Собери образ до 40 000","create")
        for text,expected in (("увещич бюджет на 10000",50000),("урежь бюджет на 5к",45000),
                              ("уменьш бюджет до 40 тыс.",40000),("подними лимит до 55 тысяч",55000)):
            r = await self.turn(text,"advice")
            self.assertEqual(r["context"]["budget"],expected)
        saved = self.state["task"]
        for text in ("Собери образ от 60 до 30 тысяч","Не снижай бюджет до 30к","Бюджет на 10к"):
            r = await self.turn(text,"update",calls=0)
            self.assertEqual(r["kind"],"clarification")
            self.assertEqual(self.state["task"],saved)
            if "60" in text:
                self.assertIn("60 000",r["reply"])
                self.assertIn("выше верхней",r["reply"])
        self.assertEqual(self.sdk.await_count,5)

    async def test_dialogue_tastes_and_latest_required_garment(self):
        await self.turn("Я вообще не люблю джинсы","advice","side_question")
        d = self.state["dialogue"]
        self.assertIn("jeans_blue",d["disliked_ids"])
        self.assertIsNone(self.state["task"])
        await self.turn("Предпочитаю свободную посадку","update")
        await self.turn("Я вообще не люблю бордовый","update")
        self.assertEqual(self.state["dialogue"]["preferred_fit"],"свободный")
        r = await self.turn("Подбери новый образ с синими джинсами","create")
        self.assertIn("jeans_blue",r["context"]["last"])
        self.assertIn("бордовый",r["context"]["disliked_colors"])
        r = await self.turn("Теперь я люблю джинсы","update")
        self.assertNotIn("jeans_blue",self.state["dialogue"]["disliked_ids"])
        self.assertIn("jeans_blue",self.state["dialogue"]["preferred_ids"])
        r = await self.turn("Собери образ без джинсов","create")
        self.assertTrue(set(r["context"]["last"]).isdisjoint(self.state["dialogue"]["preferred_ids"]))
        self.assertIn("jeans_blue",r["context"]["excluded"])
        self.assertEqual(self.sdk.await_count,6)

    async def test_whole_outfit_quality_and_diversity(self):
        r = await self.turn("Подбери образ для офиса до 90к, на обувь до 35к","create",
                            outfits=[["tee_white","jeans_blue","shoe_sandal"]])
        first = r["context"]["last"]
        self.assertTrue(all("деловой" in PRODUCTS[i].styles for i in first))
        self.assertLessEqual(r["outfits"][0]["total"],90000)
        self.assertLessEqual(next(PRODUCTS[i].price for i in first if PRODUCTS[i].category=="shoes"),35000)
        await self.turn("Оставь обувь","update")
        r = await self.turn("Покажи ещё","advice","new",outfits=[first])
        second = r["context"]["last"]
        self.assertTrue(set(r["context"]["pinned_ids"]) <= set(second))
        self.assertGreaterEqual(len(set(first)-set(second)),2)
        r = await self.turn("Замени только верх","replace")
        self.assertEqual(len(set(second)-set(r["context"]["last"])),1)
        self.assertTrue(any(PRODUCTS[i].name in r["introduction"] for i in set(r["context"]["last"])-set(second)))
        self.assertEqual(self.sdk.await_count,4)
    async def test_budget_edits_retry_and_auto_resume(self):
        r = await self.turn("Подбери деловой образ до 10 000","create")
        self.assertEqual(r["kind"],"no_match")
        self.assertIn("Не хватает",r["reply"])
        blocked = json.loads(json.dumps(self.state))
        key = blocked["task"]["task_id"]
        for q,limit in [("Увеличь бюджет на 10 тысяч",20000),("Увеличь бюджет до 50 тысяч",50000),
                        ("Уменьши бюджет на 5 тысяч",45000)]:
            r = await self.turn(q,"update","new")
            self.assertEqual(r["context"]["budget"],limit)
            self.assertEqual(key,self.state["task"]["task_id"])
            if limit >= 45000:
                self.assertEqual(r["kind"],"recommendation")
                outfit = r["outfits"][0]
                self.assertEqual(len(outfit["items"]),3)
                self.assertEqual(outfit["remaining"],limit-outfit["total"])
        self.state = blocked
        r = await self.turn("Увеличь бюджет на 10 тысяч","update")
        self.assertEqual(r["context"]["budget"],20000)  # Retry from last committed snapshot.
        await self.turn("Как сочетать цвета?","advice")
        r = await self.turn("Тогда без бюджета","advice","side_question")
        self.assertEqual(r["kind"],"recommendation")
        self.assertIsNone(r["outfits"][0]["remaining"])
        self.assertEqual(r["context"]["style"],"деловой")
        self.assertEqual(self.sdk.await_count,7)

    async def test_range_caps_transfer_and_reset(self):
        r = await self.turn("Собери образ от 20 до 40 тысяч, на обувь не больше 15к","create",
                            context_updates=[{"field":"budget","operation":"set","value":"15000","evidence":"на обувь не больше 15к"}])
        c = r["context"]
        self.assertEqual((c["budget_min"],c["budget"],c["category_limits"]),(20000,40000,{"shoes":15000}))
        for text in ("Оставь обувь, сделай образ строже","Собери новый образ с тем же бюджетом"):
            key = self.state["task"]["task_id"]
            r = await self.turn(text,"resume")
            self.assertEqual(r["kind"],"recommendation")
            c = r["context"]
            total = r["outfits"][0]["total"]
            self.assertTrue(20000 <= total <= 40000)
            self.assertLessEqual(next(PRODUCTS[i].price for i in c["last"] if PRODUCTS[i].category=="shoes"),15000)
            if text.startswith("Оставь"):
                self.assertTrue(set(c["pinned_ids"]) <= set(c["last"]))
                self.assertTrue(c["pinned_ids"])
            else:
                self.assertNotEqual(key,self.state["task"]["task_id"])
                self.assertEqual((c["budget_min"],c["budget"],c["category_limits"]),(20000,40000,{"shoes":15000}))
                self.assertFalse(c["pinned_ids"])
        r = await self.turn("На обувь не больше 100 ₸","update")
        self.assertEqual(r["kind"],"no_match")
        self.assertIn("обувь",r["reply"])
        self.assertIn("100 ₸",r["reply"])
        r = await self.turn("Собери новый образ","create")
        self.assertEqual((r["context"]["budget"],r["context"]["budget_min"],r["context"]["category_limits"]),(None,None,{}))
        r = await self.turn("На обувь не больше 15 тыс.","update")
        self.assertEqual(len(r["outfits"][0]["items"]),3)
        self.assertIsNone(r["context"]["budget"])
        self.assertEqual(self.sdk.await_count,6)

    async def test_cheaper_compares_full_catalog_total(self):
        r = await self.turn("Подбери образ до 80к","create",outfits=[["shirt_oxford","pants_wool","shoe_derby"]])
        first = r["outfits"][0]["total"]
        r = await self.turn("Сделай дешевле","update")
        outfit = r["outfits"][0]
        self.assertLess(outfit["total"],first)
        savings = f'{first-outfit["total"]:,} ₸'.replace(",", " ")
        self.assertIn("Экономия — " + savings,r["introduction"])
        self.assertEqual(outfit["remaining"],80000-outfit["total"])
        self.assertEqual(len(outfit["items"]),3)
        self.assertEqual(r["context"]["budget"],80000)
        minimum_ids = [min((p for p in PRODUCTS.values() if p.category in categories),
                           key=lambda p:p.price).id for categories in
                       ({"tops","shirts","sweatshirts"},{"bottoms"},{"shoes"})]
        await self.turn("Подбери новый образ до 80к","create",outfits=[minimum_ids])
        r = await self.turn("Сделай дешевле","update")
        self.assertEqual(r["kind"],"no_match")
        self.assertFalse(r["outfits"])
        self.assertEqual(self.sdk.await_count,4)

    async def test_invalid_budget_no_task_cancel_and_old_context(self):
        for q in ("Увеличь бюджет на 10к","Бюджет -100","Уменьши бюджет на много",
                  "Собери образ от 40 до 20 тысяч","Бюджет 30к или 50к","Бюджет 2.5к"):
            r = await self.turn(q,"update",calls=0)
            self.assertEqual(r["kind"],"clarification")
            self.assertIsNone(self.state["task"])
        r = await self.turn("На обувь не больше 15000","update")
        self.assertFalse(r["outfits"])
        self.assertIsNone(r["context"]["pending"])
        self.state = None
        r = await self.turn("Увеличь до 40 000","update",legacy={"budget":10000,"pending":"create"})
        self.assertEqual(r["kind"],"recommendation")
        self.assertEqual(r["context"]["budget"],40000)
        saved = self.state
        r = await self.turn("Уменьши бюджет на 50к","update",calls=0)
        self.assertEqual(self.state["task"],saved["task"])
        r = await self.turn("Бюджет 0","update")
        self.assertEqual(r["kind"],"no_match")
        self.assertEqual(r["context"]["budget"],0)
        await self.turn("Отмени задачу","update",calls=0)
        self.assertIsNone(self.state["task"])
        r = await self.turn("Собери образ, размер до 50","create")
        self.assertIsNone(r["context"]["budget"])
        self.assertEqual(saved["task"]["constraints"]["budget"],40000)
        self.assertEqual(self.sdk.await_count,4)

    async def test_replan_pinned_item_range_and_unfinished_replace(self):
        await self.turn("Подбери образ до 80000","create",
                        outfits=[["tee_white","jeans_blue","shoe_derby"]])
        await self.turn("Оставь обувь","update")
        price = PRODUCTS["shoe_derby"].price
        r = await self.turn(f"На обувь не больше {price-1}","update")
        self.assertEqual(r["kind"],"no_match")
        self.assertIn("1 ₸",r["reply"])
        self.assertEqual(r["context"]["pinned_ids"],["shoe_derby"])
        r = await self.turn("Бюджет не важен","update")
        self.assertEqual(r["kind"],"recommendation")
        self.assertIn("shoe_derby",r["context"]["last"])
        r = await self.turn("Собери образ от 190 до 200 тысяч","create")
        self.assertEqual(r["kind"],"no_match")
        self.assertIn("190 000",r["reply"])
        await self.turn("Без бюджета","update")
        before = set(self.state["task"]["last_verified_ids"])
        r = await self.turn("Замени только обувь, бюджет до 1000","replace")
        self.assertEqual(r["kind"],"no_match")
        self.assertEqual(self.state["task"]["pending"],"replace")
        r = await self.turn("Увеличь до 50 тысяч","update")
        self.assertEqual(r["kind"],"recommendation")
        self.assertEqual(len(before-set(r["context"]["last"])),1)
        self.assertEqual(self.state["task"]["target_slot"],"shoes")
        self.assertEqual(self.sdk.await_count,8)

    async def test_budget_retry_after_provider_failure(self):
        await self.turn("Подбери образ до 20к","create")
        saved = json.loads(json.dumps(self.state))
        args = {"message":"Увеличь бюджет на 20 тыс.","context_version":2,"state":saved}
        self.sdk.side_effect = TimeoutError()
        failed = await self.http.post("/api/ai/stylist",json=args)
        self.assertEqual(failed.status_code,504)
        self.assertNotIn("state",failed.json())
        self.sdk.side_effect = None
        r = await self.turn(args["message"],"update")
        self.assertEqual(r["kind"],"recommendation")
        self.assertEqual(r["context"]["budget"],40000)
        self.assertEqual(saved["task"]["constraints"]["budget"],20000)
        self.assertEqual(self.sdk.await_count,3)

    async def test_scoped_catalog_requests(self):
        # All successful rows validate the actual returned catalog objects, not just reply.kind.
        cases = [
            ("с синими джинсами", {"jeans_blue"}),
            ("с чёрными джинсами", {"jeans_dark"}),
            ("с белыми кедами", {"shoe_court"}),
            ("с голубой рубашкой", {"shirt_oxford"}),
            ("с синими джинсами и белыми кедами", {"jeans_blue","shoe_court"}),
            ("с белой футболкой, синими джинсами и чёрными ботинками", None),
            ("с белой рубашкой и чёрными брюками", None),
            ("в синих тонах", set()),
            ("полностью чёрный", {"tee_black","jeans_dark"}),
        ]
        for phrase, required in cases:
            with self.subTest(phrase=phrase):
                result = await self.turn("Собери новый образ " + phrase, "create")
                c = result["context"]
                if required is None:
                    self.assertEqual(result["kind"],"no_match")
                    self.assertIn("цвет",result["reply"])
                    self.assertFalse(result["outfits"])
                    continue
                items = result["outfits"][0]["items"]
                self.assertEqual(len(items),3)
                self.assertTrue(required <= {i["id"] for i in items})
                self.assertEqual(sum(PRODUCTS[i["id"]].price for i in items),result["outfits"][0]["total"])
                if phrase == "полностью чёрный":
                    self.assertTrue(all("чёрный" in PRODUCTS[i["id"]].colors for i in items))
                elif phrase == "в синих тонах":
                    self.assertNotIn("colors",c["strict"])
                    self.assertIn("синий",c["colors"])
                else:
                    self.assertFalse(c["colors"])
        self.assertEqual(self.sdk.await_count,len(cases))

    async def test_controlled_two_colors(self):
        # Neither a white shirt nor black named trousers exist in the unmodified catalog.
        fixture = {i:PRODUCTS[i].model_copy(update={"colors":[color]}) for i,color in
                   (("shirt_oxford","белый"),("pants_wool","чёрный"))}
        with patch.dict(PRODUCTS,fixture):
            r = await self.turn("Собери образ с белой рубашкой и чёрными брюками","create")
            self.assertTrue(fixture.keys() <= set(r["context"]["last"]))
            self.assertEqual(len(r["context"]["last"]),3)

    async def test_scoped_task_boundary_and_shortlist(self):
        await self.turn("Подбери повседневный образ без джинсов","create")
        original = self.state["task"]
        self.assertIn("jeans_blue",original["constraints"]["excluded"])
        r = await self.turn("Собери новый образ с синими джинсами","create","continue")
        self.assertNotEqual(original["task_id"],self.state["task"]["task_id"])
        self.assertIn("jeans_blue",r["context"]["last"])
        rows = self.sdk.await_args.kwargs["config"].system_instruction.split("Кандидаты:\n")[1]
        self.assertIn("jeans_blue|",rows)
        self.assertIn("shoe_",rows)
        self.assertNotIn("jeans_dark|",rows)
        await self.turn("Покажи другой вариант","alternative")
        self.assertIn("jeans_blue",self.state["task"]["last_verified_ids"])
        await self.turn("Собери новый образ","create")
        self.assertFalse(self.state["task"]["constraints"]["slot_requirements"])
        self.assertEqual(self.sdk.await_count,4)

    async def test_resume_style_after_replacement(self):
        await self.turn("Собери образ для свидания до 40 000","create",
                        outfits=[["tee_white","jeans_blue","shoe_canvas"]])
        task = self.state["task"]
        await self.turn("Замени только обувь","create","new")
        replaced = self.state["task"]
        self.assertEqual(len(set(task["last_verified_ids"]) & set(replaced["last_verified_ids"])),2)
        await self.turn("Как сочетать цвета?","advice")
        self.assertEqual(self.state["task"],replaced)
        r = await self.turn("Вернёмся к образу, сделай его более строгим","resume","new")
        current = self.state["task"]
        self.assertEqual(current["task_id"],task["task_id"])
        self.assertIsNone(current["target_slot"])
        self.assertFalse(current["locked_ids"])
        self.assertEqual(current["constraints"]["occasion"],"свидание")
        self.assertEqual(current["constraints"]["style"],"деловой")
        self.assertEqual(r["kind"],"recommendation")
        self.assertLessEqual(r["outfits"][0]["total"],40000)
        self.assertEqual(set(current["required_slots"]),{"tops","bottoms","shoes"})
        self.assertGreaterEqual(len(set(replaced["last_verified_ids"]) - set(current["last_verified_ids"])),2)
        self.assertEqual(self.sdk.await_count,4)

    async def test_explicit_pin_and_legacy_state(self):
        await self.turn("Собери образ с синими джинсами","create")
        # A state written by the previous version.
        for field in ("slot_requirements","pinned_ids"):
            del self.state["task"]["constraints"][field]
        r = await self.turn("Оставь джинсы, сделай образ строже","resume")
        self.assertEqual(r["context"]["pinned_ids"],["jeans_blue"])
        self.assertIn("jeans_blue",r["context"]["last"])
        r = await self.turn("Покажи другой вариант","alternative")
        self.assertIn("jeans_blue",r["context"]["last"])
        a = self.state
        self.state = None
        await self.turn("Собери образ","create")
        self.assertFalse(self.state["task"]["constraints"]["pinned_ids"])
        self.state = a
        r = await self.turn("Собери новый образ","create")
        self.assertFalse(r["context"]["pinned_ids"])
        self.assertEqual(self.sdk.await_count,5)

    async def test_pins_and_exclusions_survive_semantic_restyle(self):
        await self.turn("Собери образ без джинсов","create")
        first = self.state["task"]["last_verified_ids"]
        bottom = next(i for i in first if PRODUCTS[i].category == "bottoms")
        await self.turn("Замени обувь, оставь " + bottom,"replace")
        current = self.state["task"]
        self.assertEqual(current["constraints"]["pinned_ids"],[bottom])
        self.assertEqual(len(current["locked_ids"]),2)
        r = await self.turn("Хочу иначе подать этот комплект","restyle","continue")
        self.assertIn(bottom,r["context"]["last"])
        self.assertTrue({"jeans_blue","jeans_dark"} <= set(r["context"]["excluded"]))
        self.assertFalse(self.state["task"]["locked_ids"])
        self.assertIsNone(self.state["task"]["target_slot"])
        r = await self.turn("Собери полностью фиолетовый образ","create")
        self.assertEqual(r["kind"],"no_match")
        self.assertIn("верх",r["reply"])
        self.assertIn("фиолетовый",r["reply"])
        self.assertFalse(r["context"]["excluded"])
        self.assertFalse(r["context"]["pinned_ids"])

    async def asyncSetUp(self):
        factory = self.enterContext(patch("app.gemini.genai.Client"))
        self.sdk = AsyncMock()
        factory.return_value.aio.__aenter__.return_value.models.generate_content = self.sdk
        self.http = client(create_app(Settings(api_key="mock", requests_per_minute=120)))
        self.addAsyncCleanup(self.http.aclose)
        self.state = None

    async def turn(self, message, action, relation=None, legacy=None, calls=1, **plan):
        args = {"message":message, "context_version":2}
        if legacy is not None:
            args["context"] = legacy
        elif self.state is not None:
            args["state"] = self.state
        result = dict(action=action,kind="consultation",explanation="Попробуйте подвернуть рукава.",
                      outfits=[],relation=relation)
        result.update(plan)
        self.sdk.return_value = SimpleNamespace(text=json.dumps(result))
        count = self.sdk.await_count
        response = await self.http.post("/api/ai/stylist", json=args)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.sdk.await_count-count,calls)
        data = response.json()
        self.state = data["state"]
        return data

    async def test_new_scope_before_and_after_model_decision(self):
        for initial in ("Подбери обувь до 15 000 ₸","Подбери образ до 15 000 ₸"):
            self.state = None
            await self.turn(initial,"create")
            old = self.state["task"]
            self.assertEqual(old["constraints"]["budget"],15000)
            r = await self.turn("Собери новый образ для офиса","create","new")
            self.assertEqual(r["kind"],"recommendation")
            self.assertIsNone(r["context"]["budget"])
            self.assertNotEqual(old["task_id"],self.state["task"]["task_id"])
            prompt = self.sdk.await_args.kwargs["config"].system_instruction
            rows = prompt.split("Кандидаты:\n")[1].splitlines()[1:]
            self.assertTrue(any(PRODUCTS[line.split("|")[0]].price > 15000 for line in rows))
            self.assertNotIn('"budget":15000',prompt)
        # Neutral ranking may put only inexpensive SKUs in its first four slots.
        # Use a binding cap here so the generated shortlist distinguishes both policies.
        await self.turn("Подбери обувь до 5 000 ₸","create")
        self.assertEqual(self.state["task"]["constraints"]["budget"],5000)
        await self.turn("давай прикид на сабеседование пж","create","new")
        self.assertEqual(self.state["task"]["goal"],"давай прикид на сабеседование пж")
        self.assertIsNone(self.state["task"]["constraints"]["budget"])
        prompt = self.sdk.await_args.kwargs["config"].system_instruction
        rows = prompt.split("Кандидаты:\n")[1].splitlines()[1:]
        self.assertTrue(any(PRODUCTS[line.split("|")[0]].price > 5000 for line in rows))

    async def test_continuations_side_question_and_ambiguity(self):
        await self.turn("Подбери образ до 40 000 ₸","create")
        task_id = self.state["task"]["task_id"]
        first = set(self.state["task"]["last_verified_ids"])
        await self.turn("Покажи другой вариант","alternative")
        second = set(self.state["task"]["last_verified_ids"])
        self.assertNotEqual(first,second)
        self.assertEqual(self.state["task"]["constraints"]["budget"],40000)
        await self.turn("Замени только обувь","create","new")
        replaced = self.state["task"]
        self.assertEqual(replaced["target_slot"],"shoes")
        self.assertEqual(set(replaced["locked_ids"]),{i for i in second if PRODUCTS[i].category != "shoes"})
        self.assertTrue(set(replaced["locked_ids"]) <= set(replaced["last_verified_ids"]))
        await self.turn("Тот же образ, но на осень","create","new")
        saved = self.state["task"]
        self.assertEqual(saved["task_id"],task_id)
        self.assertEqual(saved["constraints"]["season"],"осень")
        await self.turn("Как сочетать красный и синий?","advice")
        self.assertEqual(self.state["task"],saved)
        await self.turn("Не то","clarify",calls=0)
        self.assertEqual(self.state["task"],saved)
        await self.turn("ну шота эдакое","clarify","ambiguous")
        self.assertEqual(self.state["task"],saved)
        await self.turn("Собери совершенно другой образ","alternative")
        self.assertNotEqual(self.state["task"]["task_id"],task_id)
        self.assertIsNone(self.state["task"]["constraints"]["season"])

    async def test_migrate_photo_snapshot_and_isolate_dialogs(self):
        old = dict(budget=15000,excluded=["hoodie"],visual={"garments":["tops"],"colors":["белый"]})
        await self.turn("Как носить эту вещь?","advice",legacy=old, mode="assessment")
        other_dialog = self.state
        self.assertEqual(other_dialog["task"]["constraints"]["budget"],15000)
        self.assertEqual(other_dialog["preferences"]["excluded"],[])
        result = await self.turn("Собери образ для офиса","create")
        self.assertEqual(result["kind"],"recommendation")
        self.assertFalse(self.state["task"]["constraints"]["excluded"])
        self.assertIsNone(self.state["task"]["visual"])
        self.assertNotIn("Описание предыдущего фото",str(self.sdk.await_args.kwargs["contents"]))
        self.state = other_dialog
        await self.turn("Как носить эту вещь?","advice",mode="assessment")
        self.assertEqual(self.state["task"],other_dialog["task"])

    async def test_old_client_and_bad_state(self):
        self.sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="advice",kind="consultation",
            outfits=[],explanation="Сочетайте оттенки.")))
        old = await self.http.post("/api/ai/stylist",json={"message":"Как сочетать цвета?"})
        self.assertNotIn("state",old.json())
        await self.turn("Собери образ","create")
        self.state["task"]["locked_ids"] = ["not_a_product"]
        invalid = await self.http.post("/api/ai/stylist",json={"message":"Ещё","context_version":2,"state":self.state})
        self.assertEqual(invalid.status_code,422)
        self.assertEqual(self.sdk.await_count,2)

    async def test_photo_then_independent_text(self):
        ref = "00000000-0000-4000-8000-000000000023"
        meta = json.dumps({"context_version":2,"photo_ref":ref}).encode()
        self.sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="advice",scope="general",
            kind="consultation",outfits=[],mode="assessment",explanation="Сочетайте оттенки.",
            visual={"garments":["bottoms"],"colors":["белый"]})))
        response = await self.http.post("/api/ai/stylist/photo",
            content=len(meta).to_bytes(4,"big")+meta+picture(),headers={"Content-Type":"application/octet-stream"})
        self.assertEqual(response.status_code,200,response.text)
        self.state = response.json()["state"]
        self.assertEqual(self.state["task"]["photo_ref"],ref)
        await self.turn("Собери совершенно другой образ","create")
        self.assertIsNone(self.state["task"]["photo_ref"])
        self.assertIsNone(self.state["task"]["visual"])
        self.assertEqual(self.sdk.await_count,2)

    async def test_only_explicit_saves_enter_preferences(self):
        await self.turn("Запомни: предпочитаю спортивный стиль","update")
        self.assertEqual(self.state["preferences"]["preferred_style"],"спортивный")
        await self.turn("Собери образ для офиса без худи","create")
        self.assertIn("hoodie",self.state["task"]["constraints"]["excluded"])
        await self.turn("Собери новый образ","create")
        self.assertFalse(self.state["task"]["constraints"]["excluded"])
        self.assertEqual(self.state["preferences"]["preferred_style"],"спортивный")
        self.state = None
        await self.turn("Собери новый образ","create")
        self.assertIsNone(self.state["preferences"]["preferred_style"])

    async def test_interleaved_independent_dialog_snapshots(self):
        await self.turn("Собери образ до 40 000","create")
        chat_a = self.state
        self.state = None
        await self.turn("Собери образ до 30 000","create")
        chat_b = self.state
        self.assertNotEqual(chat_a["task"]["task_id"],chat_b["task"]["task_id"])
        for saved, limit in ((chat_a,40000),(chat_b,30000)):
            self.state = saved
            await self.turn("Покажи другой вариант","alternative")
            self.assertEqual(self.state["task"]["task_id"],saved["task"]["task_id"])
            self.assertEqual(self.state["task"]["constraints"]["budget"],limit)
