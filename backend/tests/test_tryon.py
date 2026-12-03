import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from google.genai import errors, types
from PIL import Image

from app.config import Settings, TryOnConfig
from app.generation_guard import GenerationGuard, RESERVE, TryOnError
from app.main import create_app
from app.tryon import SIZES, TryOnService, instruction, instruction_v1, nearest_ratio, validated_result
from test_backend import client


def jpeg(size):
    stream = BytesIO()
    Image.new("RGB",size if isinstance(size,tuple) else (size,size),"blue").save(stream,"JPEG")
    return stream.getvalue()


def answer(part):
    return types.GenerateContentResponse(candidates=[types.Candidate(finish_reason="STOP",
        content=types.Content(parts=[part]))], usage_metadata=types.GenerateContentResponseUsageMetadata(
        prompt_token_count=700,candidates_token_count=1120,thoughts_token_count=80,total_token_count=1900))


class GenerationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.config = TryOnConfig(enabled=True)
        self.settings = Settings(api_key="mock-only", tryon=self.config, requests_per_minute=120)
        self.service = TryOnService(self.settings, Path(self.temp))
        app = create_app(self.settings, tryon=self.service)
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.http = await self.enterAsyncContext(client(app))
        self.factory = self.enterContext(patch("app.tryon.genai.Client"))
        self.generate = AsyncMock(return_value=answer(types.Part.from_bytes(data=jpeg(1024),mime_type="image/jpeg")))
        self.factory.return_value.aio.__aenter__.return_value.models.generate_content = self.generate
        self.photo = jpeg(48)

    async def post(self, key, product="hoodie", data=None, ratio=None):
        fields = {"request_id":key,"product_id":product}
        if ratio is not None:
            fields["aspect_ratio"] = ratio
        return await self.http.post("/api/ai/tryon",data=fields,
                    files={"photo":("ignored.jpg", self.photo if data is None else data,"image/jpeg")})

    async def done(self):
        await asyncio.gather(*self.service.tasks)

    async def test_geometry_table_roundtrip(self):
        for ratio, size in SIZES.items():
            with self.subTest(ratio=ratio):
                self.generate.return_value = answer(types.Part.from_bytes(data=jpeg(size),mime_type="image/jpeg"))
                key = str(uuid4())
                self.assertEqual((await self.post(key,data=jpeg(size),ratio=ratio)).status_code,202)
                await self.done()
                job = "/api/ai/tryon/"+key
                self.assertEqual((await self.http.get(job)).json()["aspect_ratio"],ratio)
                args = self.generate.await_args.kwargs
                self.assertEqual(args["config"].image_config.aspect_ratio,ratio)
                self.assertEqual(Image.open(BytesIO((await self.http.get(job+"/image")).content)).size,size)
        self.assertEqual(self.generate.await_count,10)

    async def test_normalized_person_controls_format_not_reference(self):
        # EXIF 6 rotates the red left edge to the top without trimming it.
        raw = Image.new("RGB",(500,300),"blue")
        raw.paste("red",(0,0,30,300))
        stream = BytesIO()
        exif = raw.getexif()
        exif[274] = 6
        raw.save(stream,"JPEG",exif=exif)
        data = stream.getvalue()
        key = str(uuid4())
        ratio = nearest_ratio(300,500)
        self.assertEqual(ratio,"9:16")
        self.assertEqual((await self.post(key,data=data,ratio="16:9")).status_code,422)
        self.generate.assert_not_awaited()
        self.assertEqual((await self.post(key,data=data,ratio=ratio)).status_code,202)
        await self.done()
        args = self.generate.await_args.kwargs
        with Image.open(BytesIO(args["contents"][0].parts[0].inline_data.data)) as person:
            self.assertEqual(person.size,(300,500))
            for x in (1,298):
                self.assertGreater(person.getpixel((x,2))[0],230)
                self.assertGreater(person.getpixel((x,498))[2],230)
        # Square mock output must fail even though it is itself a supported format.
        result = (await self.post(key,data=data,ratio=ratio)).json()
        self.assertEqual((result["error"],result["aspect_ratio"]),("invalid_result_image",ratio))
        self.assertEqual((await self.post(key,data=data)).status_code,409)
        self.generate.assert_awaited_once()

    async def test_legacy_portrait_and_prompt_versions(self):
        product,_ = self.service.catalog.resolve("hoodie")
        self.assertIn("natural body proportions",instruction_v1(product))
        self.assertIn("all visible edges",instruction(product))
        key = str(uuid4())
        await self.post(key,data=jpeg((300,500)))
        await self.done()
        result = (await self.http.get("/api/ai/tryon/"+key)).json()
        self.assertEqual((result["state"],result["aspect_ratio"]),("completed","1:1"))
        self.assertEqual(self.generate.await_args.kwargs["config"].image_config.aspect_ratio,"1:1")

    async def test_sdk_request_result_replay_and_expiry(self):
        key = str(uuid4())
        job = "/api/ai/tryon/"+key
        self.assertEqual((await self.post(key)).status_code,202)
        await self.done()
        self.assertEqual((await self.http.get(job)).json()["state"],"completed")
        image = await self.http.get(job+"/image")
        self.assertEqual(Image.open(BytesIO(image.content)).size,(1024,1024))
        args = self.generate.await_args.kwargs
        person, garment, prompt = args["contents"][0].parts
        self.assertTrue(person.inline_data.data and garment.inline_data.data)
        self.assertNotEqual(person.inline_data.data,garment.inline_data.data)
        self.assertIn("only",prompt.text)
        self.assertEqual(args["model"],"gemini-nano-banana-2.1")
        config = args["config"]
        self.assertEqual((config.image_config.image_size,config.candidate_count,config.tools),("1K",1,None))
        self.assertEqual(self.factory.call_args.kwargs["http_options"].retry_options.attempts,1)
        self.assertEqual((await self.post(key)).status_code,200)
        for opts in ({"product":"shirt"},{"data":jpeg(100)}):
            self.assertEqual((await self.post(key,**opts)).status_code,409)
        self.assertEqual(self.generate.await_count,1)
        stats = self.service.guard.stats()
        self.assertEqual((stats["input_tokens"],stats["output_tokens"],stats["with_usage"]),(700,1200,1))
        self.assertAlmostEqual(stats["reserved_or_estimated_usd"],0.03525)
        with closing(sqlite3.connect(self.service.guard.path)) as db, db:
            db.execute("UPDATE jobs SET expires=1")
        self.assertEqual((await self.http.get(job+"/image")).status_code,410)
        self.service.storage.sweep()
        self.assertFalse(list(self.service.storage.directory.iterdir()))
        self.assertEqual((await self.post(key)).json()["state"],"completed")
        self.generate.assert_awaited_once()

    async def test_rejections_before_provider(self):
        for product, data, detail in (("../hoodie",None,"unknown_product"),("coat_wool",None,"product_image_unavailable"),
                                      ("hoodie",b"bad","invalid_photo"),("hoodie",jpeg(1601),"invalid_photo")):
            self.assertEqual((await self.post(str(uuid4()),product,data)).json()["detail"],detail)
        self.service.settings = replace(self.settings,tryon=TryOnConfig())
        self.assertEqual((await self.post(str(uuid4()))).json()["detail"],"generation_disabled")
        self.generate.assert_not_awaited()
        self.assertEqual(self.service.guard.stats()["requests"],0)

    async def test_concurrent_and_duplicate_submissions(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def pending(**kwargs):
            started.set()
            await release.wait()
            return answer(types.Part(text="no image"))
        self.generate.side_effect = pending
        key = str(uuid4())
        a,b = await asyncio.gather(self.post(key),self.post(key))
        self.assertEqual((a.status_code,b.status_code),(202,202))
        await started.wait()
        self.assertEqual((await self.post(str(uuid4()))).json()["detail"],"generation_busy")
        release.set()
        await self.done()
        row = (await self.post(key)).json()
        self.assertEqual((row["state"],row["error"]),("failed","missing_result_image"))
        self.generate.assert_awaited_once()

    async def test_timeout_preserves_reservation_and_owner_binding(self):
        self.generate.side_effect = TimeoutError()
        key = str(uuid4())
        await self.post(key)
        await self.done()
        self.assertEqual((await self.post(key)).json()["state"],"uncertain")
        self.assertEqual(self.service.guard.stats()["reserved_or_estimated_usd"],RESERVE/1e6)
        async with client(create_app(self.settings,tryon=self.service),peer="127.0.0.2") as other:
            for suffix in ("","/image"):
                self.assertEqual((await other.get("/api/ai/tryon/"+key+suffix)).status_code,404)
        async with client(create_app(self.settings,tryon=self.service),peer="10.0.0.10") as remote:
            self.assertEqual((await remote.get("/api/ai/tryon/"+key)).status_code,403)
        self.generate.assert_awaited_once()

    async def test_provider_errors_are_sanitized_and_never_retried(self):
        for status,reason,state,code in (
                (400,"API_KEY_INVALID","failed","invalid_api_key"),
                (403,"BILLING_DISABLED","failed","billing_error"),
                (404,"","failed","model_unavailable"),(429,"","failed","provider_quota"),
                (503,"","uncertain","provider_outcome_unknown")):
            key = str(uuid4())
            self.generate.side_effect = errors.APIError(status, {"error":{"message":"do not expose",
                                                                          "details":[{"reason":reason}]}})
            await self.post(key)
            await self.done()
            result = (await self.post(key)).json()
            self.assertEqual((result["state"],result["error"]),(state,code))
            self.assertNotIn("do not expose",str(result))
        self.assertEqual(self.generate.await_count,5)

    async def test_ingress_size_browser_and_fields_do_not_reserve(self):
        response = await self.http.post("/api/ai/tryon", content=b"0"*(2200000),
                                        headers={"Content-Type":"multipart/form-data; boundary=x"})
        self.assertEqual(response.status_code,413)
        self.assertEqual((await self.http.post("/api/ai/tryon",headers={"Origin":"https://example.test"})).status_code,403)
        self.assertEqual((await self.http.post("/api/ai/tryon",json={"url":"file:///tmp"})).status_code,415)
        self.assertEqual((await self.post("not-a-uuid")).status_code,422)
        self.assertEqual(self.service.guard.stats()["requests"],0)
        self.generate.assert_not_awaited()

    async def test_guard_caps_and_crash_recovery(self):
        root = Path(self.temp)/"separate"
        guard = GenerationGuard(root,self.config)
        guard.start()
        try:
            guard.reserve("k","owner","digest")
            guard.processing("k")
            with self.assertRaises(sqlite3.OperationalError):
                GenerationGuard(root,self.config).start()
        finally:
            guard.close()
        guard.start()
        try:
            self.assertEqual(guard.lookup("k","owner")["state"],"uncertain")
            for changes, code in (({"budget_micro":RESERVE},"budget_limit"),({"daily":1},"daily_limit"),
                                  ({"total":1},"total_limit")):
                guard.config = replace(self.config,**changes)
                with self.assertRaises(TryOnError) as raised:
                    guard.reserve("new","owner","next")
                self.assertEqual(raised.exception.code,code)
                self.assertTrue(guard.stats()["warning_80_percent"])
            self.assertEqual(guard.stats()["requests"],1)
        finally:
            guard.close()

    def test_existing_job_geometry_migration_and_reopen(self):
        root = Path(self.temp)/"migration"
        root.mkdir()
        guard = GenerationGuard(root,self.config)
        with closing(sqlite3.connect(guard.path)) as db, db:
            db.execute("""CREATE TABLE jobs(id TEXT PRIMARY KEY, owner TEXT, digest TEXT, created INTEGER,
                state TEXT, held INTEGER, error TEXT, usage TEXT, file TEXT, expires INTEGER)""")
            db.execute("INSERT INTO jobs VALUES('old','owner','hash',1,'completed',35000,NULL,NULL,'old.jpg',1)")
        guard.start()
        try:
            old = guard.lookup("old","owner")
            self.assertEqual((old["ratio"],old["held"],old["file"]),("1:1",35000,"old.jpg"))
            guard.reserve("new","owner","hash2","4:3")
            guard.processing("new")
        finally:
            guard.close()
        guard.start()
        try:
            new = guard.lookup("new","owner")
            self.assertEqual((new["ratio"],new["state"],new["held"]),("4:3","uncertain",RESERVE))
        finally:
            guard.close()

    async def test_deadline_cancels_outbound_call_without_second_attempt(self):
        async def stalled(**kwargs):
            await asyncio.Future()
        self.generate.side_effect = stalled
        self.service.settings = replace(self.settings,tryon=replace(self.config,timeout=0.02))
        key = str(uuid4())
        await self.post(key)
        await self.done()
        self.assertEqual((await self.http.get("/api/ai/tryon/"+key)).json()["state"],"uncertain")
        self.assertEqual(self.service.guard.stats()["reserved_usd"],RESERVE/1e6)
        self.generate.assert_awaited_once()

    def test_validator_rejects_bad_or_wrong_resolution_image(self):
        for data in (b"bad",jpeg(256)):
            with self.assertRaises(TryOnError):
                validated_result(answer(types.Part.from_bytes(data=data,mime_type="image/jpeg")))
