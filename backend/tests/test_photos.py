import json
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

from app.config import Settings
from app.limits import MAX_BODY, MAX_PHOTO, PHOTO_PATH
from app.main import create_app
from app.recommendations import PRODUCTS
from test_backend import client


def picture(fmt="JPEG", width=24):
    stream = BytesIO()
    Image.new("RGB", (width, 12), "#223344").save(stream, fmt)
    return stream.getvalue()


class PhotoTests(unittest.IsolatedAsyncioTestCase):
    async def test_photo_complement_followup_uses_saved_facts_without_new_upload(self):
        self.plan.update(action="create",mode="complement",purchases=["accessories"],
                         visual={"garments":["tops","bottoms"],"colors":["красный","чёрный"],
                                 "style":"повседневный"},outfits=[["acc_pack"]])
        r = (await self.photo(picture(),message="Собери образ с чёрным рюкзаком по фото",
                              context_version=2)).json()
        self.assertEqual(r["context"]["last"],["acc_pack"])
        self.assertEqual(r["outfits"][0]["total"],PRODUCTS["acc_pack"].price)
        follow = await self.http.post("/api/ai/stylist",json={"context_version":2,"state":r["state"],
            "message":"Объясни, почему эти вещи подходят к моей одежде"})
        result = follow.json()
        self.assertEqual(result["state"],r["state"])
        self.assertEqual(result["outfits"],[])
        for fact in ("красный","чёрный","акцент","повседневный",PRODUCTS["acc_pack"].name):
            self.assertIn(fact,result["reply"])
        self.generate.assert_awaited_once()
    async def test_complement_explains_observed_palette_without_charging_owned_layers(self):
        self.plan.update(action="create",mode="complement", purchases=["shirts","bottoms","shoes"],
                         visual={"garments":["sweatshirts","bottoms"],"colors":["красный","чёрный"],
                                 "style":"повседневный","occasion":"прогулка"})
        response = await self.photo(picture(),message="Подбери дополнение по фото",context_version=2)
        r = response.json()
        outfit, = r["outfits"]
        item, = outfit["items"]
        self.assertEqual(PRODUCTS[item["id"]].category,"shoes")
        self.assertEqual(outfit["total"],PRODUCTS[item["id"]].price)
        for fact in ("красный","чёрный",item["name"]):
            self.assertIn(fact,r["introduction"])
        self.assertFalse(r["state"]["preferences"]["preferred_colors"])
        self.assertEqual(self.generate.await_count,1)
    async def asyncSetUp(self):
        factory = self.enterContext(patch("app.gemini.genai.Client"))
        self.generate = AsyncMock()
        factory.return_value.aio.__aenter__.return_value.models.generate_content = self.generate
        self.http = client(create_app(Settings(api_key="mock", model="gemini-3.5-flash-lite", requests_per_minute=120)))
        self.addAsyncCleanup(self.http.aclose)
        self.plan = dict(action="advice", kind="consultation", explanation="Прямой силуэт можно подчеркнуть коротким верхом.",
                         visual=dict(garments=["bottoms"], colors=["серый"], silhouette="прямой"), mode="assessment", outfits=[])

    async def photo(self, data, **meta):
        self.generate.return_value = SimpleNamespace(text=json.dumps(self.plan))
        header = json.dumps(meta).encode()
        return await self.http.post(PHOTO_PATH, content=len(header).to_bytes(4, "big") + header + data,
                                    headers={"Content-Type":"application/octet-stream"})

    async def test_photo_only_decodes_supported_formats_and_uses_one_inline_part(self):
        for fmt in ("JPEG","PNG","WEBP"):
            with self.subTest(fmt=fmt):
                response = await self.photo(picture(fmt))
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.json()["outfits"])
                self.assertEqual(response.json()["context"]["visual"]["garments"], ["bottoms"])
                args = self.generate.await_args.kwargs
                self.assertEqual(args["model"], "gemini-3.5-flash-lite")
                image, text = args["contents"][-1].parts
                self.assertEqual(image.inline_data.mime_type, "image/jpeg")
                self.assertEqual(Image.open(BytesIO(image.inline_data.data)).size, (24,12))
                self.assertIn("Оцени", text.text)
        self.assertEqual(self.generate.await_count, 3)

    async def test_invalid_uploads_rejected_before_sdk(self):
        for data, status in ((b"bad",422), (picture()[:60],422), (picture("GIF"),422),
                             (picture(width=1601),422), (bytes(MAX_PHOTO+1),413)):
            self.assertEqual((await self.photo(data)).status_code, status)
        self.assertNotEqual((await self.photo(picture(), message="x" * MAX_BODY)).status_code, 200)
        self.generate.assert_not_awaited()

    async def test_orientation_is_applied_and_metadata_is_removed(self):
        stream = BytesIO()
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "private metadata"
        Image.new("RGB",(40,20)).save(stream,"JPEG",exif=exif)
        self.assertEqual((await self.photo(stream.getvalue())).status_code,200)
        forwarded = self.generate.await_args.kwargs["contents"][-1].parts[0].inline_data.data
        with Image.open(BytesIO(forwarded)) as result:
            self.assertEqual(result.size,(20,40))
            self.assertFalse(result.getexif())

    async def test_similar_item_is_an_alternative_not_an_identification(self):
        self.plan.update(mode="similar", action="find", purchases=["bottoms"])
        response = await self.photo(picture(), message="Найди похожую вещь в каталоге")
        answer = response.json()
        self.assertEqual(answer["kind"],"recommendation")
        self.assertIn("не точное совпадение", answer["introduction"])
        self.assertEqual(len(answer["outfits"][0]["items"]),1)

    async def test_own_clothes_not_charged_and_bad_skus_never_pass(self):
        self.plan.update(mode="complement", action="create", purchases=["bottoms","shoes"], outfits=[["fake"]])
        r = await self.photo(picture(), message="Подбери обувь к этим брюкам до 15000", context={"excluded":["shoe_canvas"]})
        self.assertEqual(r.status_code,200)
        outfit = r.json()["outfits"][0]
        item, = outfit["items"]
        self.assertEqual(PRODUCTS[item["id"]].category,"shoes")
        self.assertNotIn(item["id"], ("fake","shoe_canvas"))
        self.assertEqual(outfit["total"], PRODUCTS[item["id"]].price)
        self.assertEqual(outfit["remaining"],15000-outfit["total"])
        self.assertGreaterEqual(outfit["remaining"],0)

    async def test_visual_followup_without_image_and_new_chat_isolation(self):
        context = (await self.photo(picture(), message="Что можно улучшить?")).json()["context"]
        for state in (context, {}):
            plan = self.plan if state else {k:v for k,v in self.plan.items() if k not in ("visual","mode")}
            self.generate.return_value = SimpleNamespace(text=json.dumps(plan))
            r = await self.http.post("/api/ai/stylist", json={"message":"Как дополнить силуэт?", "context":state})
            self.assertEqual(r.status_code,200)
            self.assertEqual(bool(r.json()["context"]["visual"]), bool(state))
            parts = self.generate.await_args.kwargs["contents"][-1].parts
            self.assertTrue(all(p.inline_data is None for p in parts))
            self.assertEqual(any("bottoms" in p.text for p in parts), bool(state))

    async def test_unclear_picture_does_not_become_an_outfit(self):
        self.plan.update(visual=None, action="create", mode="complement", purchases=["shoes"])
        r = await self.photo(picture(), message="Как тебе?")
        self.assertEqual(r.json()["kind"],"clarification")
        self.assertFalse(r.json()["outfits"])
