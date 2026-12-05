import json
import statistics
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.config import Settings
from app.context_manager import PRODUCTS
from app.gemini import GeminiService, ServiceError
from app.local_shadow import requirements
from app.recommendations import eligible, money, verified
from app.schemas import Context, StylistRequest, TaskReply

PANEL = json.loads(Path(__file__).with_name("local_ai_panel.json").read_bytes())
ADVICE = json.dumps(dict(kind="consultation",action="advice",explanation="Можно обсудить силуэт.",
                         outfits=[],scope="general"))


def request(message,state=None,**kw):
    return StylistRequest(message=message,context_version=2,state=state,**kw)


def setup_sdk(factory):
    generate = AsyncMock(return_value=SimpleNamespace(text=ADVICE))
    factory.return_value.aio.__aenter__.return_value.models.generate_content = generate
    return generate


class LocalTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = GeminiService(Settings(api_key="mock",local_ai_mode="active"))

    async def test_panel(self):
        routes,latency = Counter(),[]
        correct_route = local_success = local_errors = 0
        before = self.service.routing.counts.copy()
        with patch("app.gemini.genai.Client") as factory:
            sdk = setup_sdk(factory)
            self.service.client_factory = factory
            self.addCleanup(setattr,self.service,"client_factory",None)
            for message,expected,kind,fragment in PANEL:
                prev = self.service.routing.counts.copy()
                calls = sdk.await_count
                answer = await self.service.reply(request(message))
                stats = self.service.routing.counts-prev
                route, = (k for k in ("LOCAL","HYBRID","CLOUD") if stats[k])
                self.assertEqual(sdk.await_count-calls,int(route!="LOCAL"),message)
                TaskReply.model_validate(answer.model_dump())
                routes[route]+=1
                correct_route+=route==expected
                if route=="LOCAL":
                    latency.append(stats["local_us"]/1000)
                    if expected=="LOCAL" and answer.kind==kind and fragment in answer.reply:
                        local_success+=1
                    elif answer.kind!="clarification" or not stats["reason_intent_conflict"]:
                        local_errors+=1
                        self.fail(f"Incorrect local result: {message}: {answer.reply}")
                else:
                    # Provider is a fixed consultation stub; check the grounded result, not its style.
                    for outfit in answer.outfits:
                        self.assertEqual(outfit.total,sum(PRODUCTS[i.id].price for i in outfit.items))
            print("LOCAL_PANEL",dict(routes),f"routes={correct_route}/{len(PANEL)}",
                  f"local_success={local_success}/{sum(r[1]=='LOCAL' for r in PANEL)} errors={local_errors}",
                  f"mock={sdk.await_count} mean_ms={statistics.mean(latency):.3f}",
                  f"p95_ms={statistics.quantiles(latency,n=100,method='inclusive')[94]:.3f}",
                  dict(self.service.routing.counts-before))
        self.assertEqual(correct_route,len(PANEL))

    async def test_multiturn(self):
        with patch("app.gemini.genai.Client") as sdk:
            service = self.service
            async def turn(message,state=None):
                result = await service.reply(request(message,state))
                self.assertIsInstance(result,TaskReply)
                return result
            r = await turn("собери осенний комплект для офиса до 90000")
            ids = r.context.last
            self.assertEqual(len(ids),3)
            task = r.state.task.task_id
            for query,expected in (("стоимость комплекта",money(r.outfits[0].total)),
                                   ("остаток бюджета",money(r.outfits[0].remaining)),
                                   ("вписывается ли shirt в бюджет","Да:"),
                                   ("почему выбран этот образ","")):
                side = await turn(query,r.state)
                self.assertIn(expected,side.reply)
                self.assertEqual(side.state,r.state)
            pin,old = ids[0],ids[-1]
            r = await turn("закрепи "+pin,r.state)
            self.assertIn(pin,r.context.pinned_ids)
            r = await turn("замени "+old,r.state)
            self.assertEqual(set(ids)-set(r.context.last),{old})
            self.assertEqual(r.state.task.task_id,task)
            saved = r.state
            r = await turn("добавь аксессуар",saved)
            self.assertTrue(set(saved.task.last_verified_ids)<set(r.context.last))
            self.assertIn(pin,r.context.last)
            r = await turn("исключи shoe_boot",r.state)
            self.assertIn("shoe_boot",r.context.excluded)
            for cmd,cap in (("увеличь бюджет на 5000",95000),("уменьши бюджет на 10000",85000),("отмени бюджет",None)):
                r = await turn(cmd,r.state)
                self.assertEqual(r.context.budget,cap)
                self.assertIn("shoe_boot",r.context.excluded)
            r = await turn("только зимний сезон",r.state)
            self.assertEqual(r.context.season,"зима")
            fresh = await turn("собери летний комплект на прогулку до 40000",r.state)
            self.assertNotEqual(fresh.state.task.task_id,task)
            self.assertFalse(fresh.context.pinned_ids)
            back = await turn("стоимость комплекта",saved)
            self.assertEqual(back.state,saved)
            self.assertFalse((await turn("остаток бюджета")).context.last)
            sdk.assert_not_called()

    async def test_modes_and_unavailable(self):
        with patch("app.gemini.genai.Client") as factory:
            sdk = setup_sdk(factory)
            shadow = GeminiService(Settings(api_key="mock",local_ai_mode="shadow"),client_factory=factory)
            inquiry = request("цена tee_white")
            observed = await shadow.reply(inquiry)
            self.assertEqual(shadow.routing.counts["shadow_would_local"],1)
            legacy = await GeminiService(Settings(api_key="mock"),client_factory=factory).reply(inquiry)
            self.assertEqual(observed,legacy)
            self.assertEqual(sdk.await_count,2)
            for key in ("","mock"):
                offline = GeminiService(Settings(api_key=key,local_ai_mode="active"),client_factory=factory)
                sdk.side_effect = ConnectionError()
                with patch("socket.socket.connect",side_effect=AssertionError):
                    answer = await offline.reply(request("цена tee_white"))
                    self.assertIn("3 490",answer.reply)
                    with self.assertRaises(ServiceError) as err:
                        await offline.reply(request("Как сочетать асимметрию и объём?"))
                    self.assertEqual(err.exception.code,"provider_unavailable" if key else "stylist_not_configured")
            self.assertEqual(sdk.await_count,3)
            from google.genai import errors
            sdk.side_effect = errors.ClientError(429,{"error":{"message":"quota"}})
            with self.assertRaises(ServiceError) as err:
                await offline.reply(request("Поговорим про барокко?"))
            self.assertEqual(err.exception.status,429)
            self.assertIn("3 490",(await offline.reply(request("цена tee_white"))).reply)
            self.assertEqual(sdk.await_count,4)

    async def test_ml_conflict_and_damage(self):
        with patch("app.gemini.genai.Client") as sdk:
            intent = self.service.routing.intent
            with patch.object(intent,"predict",return_value=dict(reason=None,predicted="CREATE_OUTFIT",fallback=False)):
                r = await self.service.reply(request("цена tee_white"))
                self.assertEqual(r.kind,"clarification")
                self.assertIsNone(r.state.task)
            with patch.object(intent,"model",None):
                self.assertIn("3 490",(await self.service.reply(request("цена tee_white"))).reply)
            with patch.object(intent,"predict",return_value=dict(reason="close_scores",predicted="PHOTO_ANALYSIS",fallback=True)):
                self.assertIn("3 490",(await self.service.reply(request("цена tee_white"))).reply)
            with TemporaryDirectory() as d, patch("app.compatibility_model.ROOT",Path(d)):
                for damaged in (False,True):
                    if damaged:
                        for name in ("network.json","metadata.json"):
                            (Path(d)/name).write_text("{bad")
                    service = GeminiService(Settings(local_ai_mode="active"))
                    r = await service.reply(request("собери летний комплект на прогулку до 45000"))
                    self.assertLessEqual(r.outfits[0].total,45000)
                    self.assertEqual(service.routing.mlp.status,"model_invalid" if damaged else "model_missing")
            sdk.assert_not_called()

    async def test_corrupt_classifier_and_cheaper_replacement(self):
        from app import intent_classifier
        with TemporaryDirectory() as folder, patch("app.gemini.genai.Client") as sdk:
            models = Path(folder)
            directory = models/"intent_v2"
            directory.mkdir()
            (directory/"model.json").write_text("{bad")
            (directory/"model.joblib").write_bytes(b"invalid")
            with patch.object(intent_classifier,"ROOT",models/"intent"):
                svc = GeminiService(Settings(local_ai_mode="active"))
            self.assertEqual(svc.routing.intent.reason,"invalid_model")
            c = Context(last=["shirt","pants_wool","shoe_boot"],pinned_ids=["shirt"],excluded=["shoe_canvas"])
            r = await svc.reply(request("замени обувь на более дешевую",context=c))
            self.assertEqual(set(c.last)-set(r.context.last),{"shoe_boot"})
            self.assertNotIn("shoe_canvas",r.context.last)
            self.assertLess(next(i.price for i in r.outfits[0].items if PRODUCTS[i.id].category=="shoes"),PRODUCTS["shoe_boot"].price)
            sdk.assert_not_called()

    async def test_shadow_selected_outfits(self):
        with patch("app.gemini.genai.Client") as factory:
            sdk = setup_sdk(factory)
            sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="create",kind="recommendation",
                                                                    explanation="",outfits=[])))
            shadow = GeminiService(Settings(api_key="mock",local_ai_mode="shadow"),client_factory=factory)
            legacy = GeminiService(Settings(api_key="mock"),client_factory=factory)
            for season in ("летний","осенний","весенний","зимний"):
                for occasion in ("на прогулку","для офиса","для активного отдыха"):
                    q = request(f"собери {season} комплект {occasion} до 60000")
                    a,b = await shadow.reply(q),await legacy.reply(q)
                    self.assertTrue(a.outfits)
                    self.assertEqual(a.outfits,b.outfits)
                    self.assertEqual(a.context,b.context)
                    self.assertEqual(a.reply,b.reply)
            self.assertEqual(sdk.await_count,24)
            counts = shadow.routing.counts
            self.assertEqual(counts["inference_admissible"],12)
            self.assertEqual(counts["mlp_scored"],12)
            print("OUTFIT_SHADOW",dict(counts))

    async def test_active_http_photo_and_limits(self):
        from app.main import create_app
        from app.limits import PHOTO_PATH
        from test_backend import client
        from test_photos import picture
        with patch("app.gemini.genai.Client") as factory:
            sdk = setup_sdk(factory)
            sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="advice",scope="general",
                kind="consultation",outfits=[],mode="assessment",explanation="Обратите внимание на силуэт.",
                visual={"garments":["bottoms"],"colors":["серый"]})))
            settings = Settings(api_key="mock",local_ai_mode="active",requests_per_minute=4)
            svc = GeminiService(settings,client_factory=factory)
            async with client(create_app(settings,svc)) as http:
                path = "/api/ai/stylist"
                previous = (await http.post(path,json={"message":"собери летний комплект на прогулку до 40000",
                                                     "context_version":2})).json()
                tag = "00000000-0000-4000-8000-000000000001"
                header = json.dumps({"context_version":2,"state":previous["state"],"photo_ref":tag}).encode()
                photo = (await http.post(PHOTO_PATH,content=len(header).to_bytes(4,"big")+header+picture(),
                                         headers={"Content-Type":"application/octet-stream"})).json()
                self.assertEqual(photo["state"]["task"]["photo_ref"],tag)
                self.assertEqual(svc.routing.counts["CLOUD"],1)
                self.assertIsNone(photo["context"]["budget"])
                independent = (await http.post(path,json={"message":"собери осенний комплект для офиса до 49000",
                                                        "context_version":2,"state":photo["state"]})).json()
                self.assertIsNone(independent["state"]["task"]["photo_ref"])
                self.assertEqual(independent["context"]["budget"],49000)
                self.assertEqual((await http.post(path,json={"message":"привет"},headers={"Origin":"null"})).status_code,403)
                self.assertEqual((await http.post(path,json={"message":"привет"})).status_code,200)
                self.assertEqual((await http.post(path,json={"message":"привет"})).status_code,429)
                sdk.assert_awaited_once()

    async def test_hybrid_cannot_bypass_budget(self):
        with patch("app.gemini.genai.Client") as factory:
            sdk = setup_sdk(factory)
            sdk.return_value = SimpleNamespace(text=json.dumps(dict(action="create",kind="recommendation",
                outfits=[["not_in_catalog","shoe_boot"]],explanation="")))
            svc = GeminiService(Settings(api_key="mock",local_ai_mode="active",compatibility_shadow=False),
                                client_factory=factory)
            r = await svc.reply(request("Собери образ для поездки до 25000"))
            self.assertTrue(r.outfits)
            for o in r.outfits:
                self.assertLessEqual(o.total,25000)
                self.assertEqual(o.total,sum(PRODUCTS[item.id].price for item in o.items))
            self.assertEqual(svc.routing.counts["HYBRID"],1)
            self.assertEqual(svc.routing.counts["sdk_injected_attempts"],1)
            self.assertIsNone(svc.routing.mlp)
            sdk.assert_awaited_once()

    def test_shadow_constraint_table(self):
        engine = self.service.routing.knowledge
        ids = ["tee_white","pants_linen","shoe_sandal"]
        slots = ["tops","bottoms","shoes"]
        for c,old,new in (
            (Context(budget=30000),True,True),(Context(budget=5000),False,False),
            (Context(budget=40000,budget_min=39000),False,False),
            (Context(season="зима",strict=["season"]),False,False),
            (Context(excluded=["pants_linen"]),False,False),
            (Context(excluded=[p.id for p in PRODUCTS.values() if p.category=="shoes"]),False,False),
            (Context(pinned_ids=["shoe_run"]),False,True),
            (Context(colors=["красный"],strict=["colors"]),False,True),
            (Context(category_limits={"shoes":5}),False,True),
        ):
            pools = [[p for p in PRODUCTS.values() if p.category==s and eligible(p,c)] for s in slots]
            self.assertEqual(verified(ids,pools,c),old)
            self.assertEqual(engine.outfit(ids,requirements(c,slots)).result()["status"]=="admissible",new)
        self.assertEqual(engine.outfit(ids[:2],requirements(Context(),slots)).result()["status"],"rejected")
