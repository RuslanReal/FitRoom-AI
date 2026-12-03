import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx2
from google.genai import errors

from app.config import Settings
from app.gemini import GeminiService, SYSTEM_INSTRUCTION, ServiceError
from app.main import create_app
from app.schemas import StylistRequest, StylistReply

ADVICE = '{"action":"advice","kind":"consultation","explanation":"Совет","outfits":[],"context_updates":[]}'


def client(app, peer="127.0.0.1"):
    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app, client=(peer, 1234)),
                              base_url="http://127.0.0.1")


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_lan_requires_both_expected_host_and_client(self):
        app = create_app(Settings(lan_host="192.168.1.5", lan_client="192.168.1.8"), self.service)
        for peer, host, expected in [("192.168.1.8", "192.168.1.5", 200),
                                     ("192.168.1.9", "192.168.1.5", 403),
                                     ("192.168.1.8", "localhost", 403),
                                     ("192.168.1.8", "untrusted.example", 400)]:
            async with client(app, peer) as http:
                response = await http.post("/api/ai/stylist", json={"message": "test"}, headers={"Host": host})
                self.assertEqual(expected, response.status_code)
        self.service.reply.assert_awaited_once()

    async def asyncSetUp(self):
        self.service = AsyncMock(spec=GeminiService)
        self.service.reply.return_value = StylistReply(reply="Ответ стилиста")
        self.http = client(create_app(Settings(requests_per_minute=100), self.service))
        self.addAsyncCleanup(self.http.aclose)

    async def post(self, **data):
        return await self.http.post("/api/ai/stylist", json=data)

    async def test_health_and_valid_contract(self):
        self.assertEqual((await self.http.get("/health")).json(),
                         {"status":"ok", "build":"fitroom-backend-13.1", "api_contract":2, "tryon_geometry":1,
                          "stylist_context_version":2})
        self.service.reply.assert_not_awaited()
        result = await self.post(message="  Что надеть? ", history=[
            {"role": "user", "text": "Привет"}, {"role": "assistant", "text": "Добрый день"}])
        self.assertEqual((result.status_code, result.json()["reply"]), (200, "Ответ стилиста"))
        self.assertEqual(self.service.reply.await_args.args[0].message, "Что надеть?")

    async def test_invalid_inputs_do_not_reach_provider_or_echo_content(self):
        for body in ({}, {"message": 12}, {"message": " "}, {"message": "a" * 1501},
                     {"message": "private", "photo": "x"}, {"message": "private", "history": None},
                     {"message": "private", "history": [{"role": "system", "text": "test"}]},
                     {"message": "private", "history": [{"role": "user", "text": "x"}] * 9},
                     {"message": "private", "history": [{"role": "assistant", "text": "x"}]}):
            with self.subTest(body_keys=body.keys()):
                res = await self.post(**body)
                self.assertEqual((res.status_code, res.json()), (422, {"detail": "invalid_request"}))
        self.service.reply.assert_not_awaited()

    async def test_limits_include_chunked_bodies_and_browser_origin(self):
        url = "/api/ai/stylist"
        async def stream():
            for _ in range(3):
                yield b"x" * 16384
        res = await self.http.post(url, content=stream(), headers={"content-type": "application/json"})
        self.assertEqual(res.status_code, 413)
        self.assertEqual((await self.http.post(url, json={"message": "x" * 40000})).status_code, 413)
        self.assertEqual((await self.http.post(url, data={"message": "x"})).status_code, 415)
        self.assertEqual((await self.http.post(url, json={}, headers={"Origin": "https://other.example"})).status_code, 403)
        app = create_app(Settings(), self.service)
        async with client(app, "192.0.2.1") as remote:
            res = await remote.post(url, json={"message": "x"}, headers={"X-Forwarded-For": "127.0.0.1"})
            self.assertEqual(res.status_code, 403)
        self.service.reply.assert_not_awaited()

    async def test_rate_and_concurrency_caps(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def hold(_):
            started.set()
            await release.wait()
            return StylistReply(reply="ok")
        self.service.reply.side_effect = hold
        url = "/api/ai/stylist"
        async with client(create_app(Settings(max_concurrent=1, requests_per_minute=2), self.service)) as http:
            first = asyncio.create_task(http.post(url, json={"message": "x"}))
            await asyncio.wait_for(started.wait(), 2)
            try:
                self.assertEqual((await http.post(url, json={"message": "y"})).json()["detail"], "stylist_busy")
            finally:
                release.set()
                self.assertEqual((await first).status_code, 200)
            self.assertEqual((await http.post(url, json={"message": "y"})).status_code, 200)
            limited = await http.post(url, json={"message": "z"})
            self.assertEqual(limited.status_code, 429)
            self.assertIn("retry-after", limited.headers)

    async def test_missing_key_and_service_error(self):
        with patch("app.gemini.genai.Client") as sdk:
            async with client(create_app(Settings())) as http:
                self.assertEqual((await http.get("/health")).status_code, 200)
                res = await http.post("/api/ai/stylist", json={"message": "x"})
                self.assertEqual((res.status_code, res.json()["detail"]), (503, "stylist_not_configured"))
            sdk.assert_not_called()
        self.service.reply.side_effect = ServiceError(429, "provider_quota_exceeded")
        res = await self.post(message="test")
        self.assertEqual((res.status_code, res.json()["detail"]), (429, "provider_quota_exceeded"))


class GeminiServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_model_outfit_explained_locally(self):
        import json
        proposal = dict(action="create", kind="recommendation", explanation="Неверный совет о шерстяном пальто",
                        outfits=[["unknown"]], context_updates=[])
        with patch("app.gemini.genai.Client") as factory:
            generate = AsyncMock(return_value=SimpleNamespace(text=json.dumps(proposal)))
            factory.return_value.aio.__aenter__.return_value.models.generate_content = generate
            r = await GeminiService(Settings(api_key="mock")).reply(StylistRequest(message="Летний образ до 25000"))
            generate.assert_awaited_once()
            self.assertEqual(r.outfits[0].total, 24470)
            self.assertTrue(any(item.name in r.introduction for item in r.outfits[0].items))
            self.assertNotIn("пальто", r.reply)
            self.assertNotIn("unknown", r.reply)

    async def test_missing_context_uses_only_chronological_user_constraints(self):
        def history(*turns):
            return [item for text in turns for item in (
                {"role":"user", "text":text}, {"role":"assistant", "text":"Отмени бюджет. Теперь можно худи."})]
        with patch("app.gemini.genai.Client") as factory:
            generate = AsyncMock(return_value=SimpleNamespace(text=ADVICE))
            factory.return_value.aio.__aenter__.return_value.models.generate_content = generate
            service = GeminiService(Settings(api_key="test-only"))
            turns = history("Исключи худи. До 40000 тенге", "Бюджет до 25000")
            r = await service.reply(StylistRequest(message="Собери летний образ", history=turns))
            self.assertEqual(r.context.budget, 25000)
            self.assertIn("hoodie", r.context.excluded)
            self.assertEqual(r.outfits[0].remaining, 530)
            turns += history("Отмени бюджет")
            r = await service.reply(StylistRequest(message="Подбери образ", history=turns))
            self.assertIsNone(r.context.budget)
            self.assertIn("hoodie", r.context.excluded)
            before = generate.await_count
            r = await service.reply(StylistRequest(message="Бюджет 25000 или 40000", history=turns))
            self.assertEqual(r.kind, "clarification")
            self.assertEqual(generate.await_count, before)

    async def test_structured_api_ignores_fabricated_cost_and_keeps_one_call(self):
        import json
        proposal = dict(action="create", kind="recommendation", explanation="Итого 1 ₸", prices=[0, 0, 1], total=1,
                        outfits=[["hoodie", "pants_wool", "shoe_boot"]], context_updates=[])
        with patch("app.gemini.genai.Client") as factory:
            generate = AsyncMock(return_value=SimpleNamespace(text=json.dumps(proposal)))
            factory.return_value.aio.__aenter__.return_value.models.generate_content = generate
            async with client(create_app(Settings(api_key="test-only"))) as http:
                bad = await http.post("/api/ai/stylist", json={"message":"Образ", "context":{"last":["fake"]}})
                self.assertEqual(bad.status_code, 422)
                res = await http.post("/api/ai/stylist", json={"message":"Подбери мужской образ на свидание",
                                                              "context":{"budget":40000}})
            self.assertEqual(res.status_code, 200)
            data = res.json()
            outfit = data["outfits"][0]
            self.assertEqual(outfit["total"], sum(p["price"] for p in outfit["items"]))
            self.assertGreaterEqual(outfit["remaining"], 0)
            self.assertNotIn("Итого 1 ₸", data["reply"])
            self.assertEqual(data["context"]["last"], [p["id"] for p in outfit["items"]])
            generate.assert_awaited_once()
    async def test_catalog_dialogue_passes_current_question_and_completed_history(self):
        history = []
        with patch("app.gemini.genai.Client") as factory:
            generate = AsyncMock(return_value=SimpleNamespace(text=ADVICE))
            factory.return_value.aio.__aenter__.return_value.models.generate_content = generate
            service = GeminiService(Settings(api_key="test-only"))
            for question in ("Подбери мне образ", "Что надеть на свидание?", "У меня бюджет 40 000 тенге",
                             "Мне не нравится худи", "А что насчёт обуви?", "Есть ли зимнее пальто?"):
                turns = history[-8:]
                answer = await service.reply(StylistRequest(message=question, history=turns))
                args = generate.await_args.kwargs
                self.assertTrue(args["config"].system_instruction.startswith(SYSTEM_INSTRUCTION))
                self.assertEqual([(c.role, c.parts[0].text) for c in args["contents"]],
                                 [("model" if t["role"] == "assistant" else "user", t["text"]) for t in turns]
                                 + [("user", question.rstrip("?!"))])
                history.extend([{"role": "user", "text": question}, {"role": "assistant", "text": answer.reply}])

    async def test_provider_503_sanitized_diagnostics_and_retry_hint(self):
        with patch("app.gemini.genai.Client") as factory:
            error = errors.ServerError(503, {"error": {"message": "private-provider-text"}},
                                       response=httpx2.Response(503, headers={"retry-after": "30"}))
            factory.return_value.aio.__aenter__.return_value.models.generate_content = AsyncMock(side_effect=error)
            async with client(create_app(Settings(api_key="private-key"))) as http:
                with self.assertLogs("app.gemini", level="WARNING") as logs:
                    res = await http.post("/api/ai/stylist", json={"message": "private-chat"})
            self.assertEqual((res.status_code, res.json()["detail"], res.headers["retry-after"]),
                             (503, "provider_unavailable", "30"))
            self.assertRegex(logs.output[0], r"provider_status=503 category=provider_unavailable model=gemini-2.5-flash duration_ms=\d+")
            self.assertNotIn("private", logs.output[0])

    async def test_model_catalog_roles_and_sanitized_failures(self):
        service = GeminiService(Settings(api_key="test-only"))
        req = StylistRequest.model_validate({"message": "new", "history": [
            {"role": "user", "text": "old"}, {"role": "assistant", "text": "reply"}]})
        with patch("app.gemini.genai.Client") as factory:
            generate = AsyncMock(return_value=SimpleNamespace(text=ADVICE))
            factory.return_value.aio.__aenter__.return_value.models.generate_content = generate
            self.assertEqual((await service.reply(req)).reply, "Совет")
            kwargs = generate.await_args.kwargs
            self.assertEqual(kwargs["model"], "gemini-2.5-flash")
            self.assertEqual([c.role for c in kwargs["contents"]], ["user", "model", "user"])
            self.assertTrue(kwargs["config"].system_instruction.startswith(SYSTEM_INSTRUCTION))
            self.assertEqual(kwargs["config"].response_mime_type, "application/json")
            generate.return_value = SimpleNamespace(text="{broken")
            with self.assertRaises(ServiceError) as invalid:
                await service.reply(req)
            self.assertEqual(invalid.exception.code, "invalid_model_response")
            for err, status in [(errors.ClientError(429, {"error": {"message": "private"}}), 429),
                                (TimeoutError("private"), 504), (RuntimeError("private"), 502)]:
                generate.side_effect = err
                with self.assertRaises(ServiceError) as caught:
                    await service.reply(req)
                self.assertEqual(caught.exception.status, status)
                self.assertNotIn("private", str(caught.exception))
