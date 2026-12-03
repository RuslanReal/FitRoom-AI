package com.fitroom.ai

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.fitroom.ai.ai.*
import com.fitroom.ai.ui.screens.AiStylistScreen
import com.fitroom.ai.ui.components.StylistAnswer
import com.fitroom.ai.navigation.FitRoomNavHost
import com.fitroom.ai.ui.theme.FitRoomAITheme
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.IOException
import java.net.SocketTimeoutException

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w412dp-h917dp")
class StylistBackendTest {
    @Test fun incompatibleHealthNeverPostsAndInvalidContractsFailClosed() = runBlocking {
        var posts = 0
        for (health in listOf("""{"status":"ok"}""", """{"status":"ok","api_contract":1,"build":"old"}""")) {
            val repo = BackendStylistRepository {
                contractCheckedPost(HttpReply(200, health)) { posts++; HttpReply(200, "{}") }
            }
            assertEquals(StylistReply.Failure(AiStatus.Incompatible), repo.reply(AiRequest.Stylist("тест", emptyList())))
        }
        assertEquals(0, posts)
        for ((body, reason) in listOf("""{"reply":"31 960 KZT"}""" to AiStatus.Incompatible,
            """{"kind":"other","reply":"ok"}""" to AiStatus.Incompatible,
            """{"kind":"consultation","reply":"ok","context":{}}""" to AiStatus.ServerError,
            """{"kind":"recommendation","reply":"ok","context":{"last":[],"budget":null},"outfits":[]}""" to AiStatus.ServerError)) {
            val repo = BackendStylistRepository {
                contractCheckedPost(HttpReply(200, """{"status":"ok","api_contract":2,"build":"test"}""")) { HttpReply(200, body) }
            }
            assertEquals(StylistReply.Failure(reason), repo.reply(AiRequest.Stylist("тест", emptyList())))
        }
    }
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()

    @Test @org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
    fun attachmentCanBeRemovedAndSentWithoutTyping() {
        val history = (ui.activity.application as FitRoomApplication).chatHistory
        val questions = mutableListOf<String>()
        val repo = BackendStylistRepository(object : StylistHttpClient {
            override suspend fun post(payload: ByteArray): HttpReply = error("unexpected text-only call")
            override suspend fun postPhoto(payload: ByteArray, jpeg: ByteArray): HttpReply {
                assertTrue(jpeg.size in 1..2097152)
                assertEquals(0xff, jpeg[0].toInt() and 255)
                questions += JSONObject(payload.decodeToString()).getString("message")
                return HttpReply(200, """{"reply":"Мягкий контраст.","kind":"consultation","outfits":[],"context":{"last":[],"budget":null}}""")
            }
        })
        val session = AiSession(null, { android.graphics.Bitmap.createBitmap(48, 64, android.graphics.Bitmap.Config.ARGB_8888) },
            repo, history)
        ui.setContent { FitRoomAITheme { AiStylistScreen(session, {}, {}) } }
        ui.waitUntil(10000) {
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
            history.flow.value.ready
        }
        fun pick() {
            ui.runOnIdle { session.picked(android.net.Uri.parse("content://picker/test")) }
            ui.waitUntil(10000) {
                org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
                session.photo != PhotoState.Reading
            }
            assertTrue("Selection: ${session.photo}", session.photo is PhotoState.Selected)
        }
        pick()
        ui.onNodeWithText("Удалить фото").performClick()
        ui.onNodeWithContentDescription("Отправить запрос").assertIsNotEnabled()
        pick()
        ui.onNodeWithContentDescription("Отправить запрос").performClick()
        ui.waitUntil(10000) {
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
            session.chats.active?.turns?.size == 2
        }
        ui.onNodeWithText("Мягкий контраст.").assertExists()
        assertEquals(listOf("Оцени образ на фотографии."), questions)
        assertNotNull(session.chats.active!!.turns.first().photoName)
    }

    @Test fun recommendedProductOpensExistingDetailsAndReturnsToDraftWithoutAnotherRequest() {
        var calls = 0
        val repo = BackendStylistRepository {
            calls++
            HttpReply(200, """{"kind":"recommendation","reply":"ok","introduction":"Мягкая фактура.","context":{"last":["hoodie"],"budget":40000},"outfits":[{"items":[{"id":"hoodie","name":"Худи Oversize","price":18990}],"total":18990,"remaining":21010}]}""")
        }
        ui.setContent { FitRoomAITheme { FitRoomNavHost("stylist", stylist = repo) } }
        val input = ui.onNodeWithContentDescription("Спросите о стиле...")
        ui.waitUntil(10000) { ui.onAllNodesWithContentDescription("Спросите о стиле...").fetchSemanticsNodes().isNotEmpty() }
        input.performTextInput("Подбери вещь")
        ui.onNodeWithContentDescription("Отправить запрос").performClick()
        ui.waitUntil(10000) { ui.onAllNodesWithText("Мягкая фактура.").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("Итого: 18 990 ₸").assertExists()
        ui.onNodeWithText("Остаток бюджета: 21 010 ₸").assertExists()
        ui.onNodeWithText("Худи Oversize —", substring = true).assertDoesNotExist()
        input.performTextInput("Черновик")
        ui.onNodeWithText("Худи Oversize").performScrollTo().performClick()
        ui.onNodeWithText("Примерить с AI", substring = true).assertExists()
        ui.onNodeWithText("Худи Oversize").assertExists()
        ui.onNodeWithContentDescription("Назад").performScrollTo().performClick()
        input.assertTextContains("Черновик")
        ui.onNodeWithText("Мягкая фактура.").assertExists()
        assertEquals(1, calls)
    }

    @Test fun historicalAlternativesShowChangedPriceAndUnavailableProductWithoutBudget() {
        val snapshots = """[{"items":[{"id":"hoodie","name":"Старое имя","price":17500}],"total":17500,"remaining":null},{"items":[{"id":"retired","name":"Пальто","price":9000}],"total":9000,"remaining":null}]"""
        ui.setContent { FitRoomAITheme { StylistAnswer("Совет", snapshots) {} } }
        ui.onNodeWithText("Худи Oversize").assertHasClickAction()
        ui.onNodeWithText("Цена изменилась: было 17 500 ₸").assertExists()
        ui.onNodeWithText("Итого: 17 500 ₸").assertExists()
        ui.onNodeWithText("Пальто — товар больше недоступен").assertExists()
        ui.onNodeWithText("Вариант 2").assertExists()
        ui.onNodeWithText("Остаток бюджета", substring = true).assertDoesNotExist()
    }

    @Test fun legacyMarkdownWithProductIdRemainsText() {
        ui.setContent { FitRoomAITheme { StylistAnswer("**hoodie** — пример из старого чата", null) {} } }
        ui.onNodeWithText("hoodie — пример из старого чата").assertHasNoClickAction()
    }

    @Test fun chatShowsRepliesKeepsHistoryAndAllowsRetryWithoutDuplicateCalls() {
        val requests = mutableListOf<JSONObject>()
        val first = CompletableDeferred<HttpReply>()
        val session = AiSession(null, { null }, BackendStylistRepository { bytes ->
            requests.add(JSONObject(bytes.decodeToString()))
            when (requests.size) {
                1 -> first.await()
                2 -> HttpReply(429, """{"detail":"provider_quota_exceeded"}""")
                3 -> throw SocketTimeoutException()
                4 -> throw IOException()
                5 -> HttpReply(503, "")
                else -> HttpReply(200, """{"reply":"Второй ответ","kind":"consultation","outfits":[],"context":{"last":[],"budget":null}}""")
            }
        })
        ui.setContent { FitRoomAITheme { AiStylistScreen(session, {}, {}) } }
        val input = ui.onNodeWithContentDescription("Спросите о стиле...")
        val send = ui.onNodeWithContentDescription("Отправить запрос")
        send.assertIsNotEnabled()
        input.performTextInput("**Первый вопрос**")
        send.performClick()
        ui.onNodeWithText("Стилист готовит ответ…").assertExists()
        send.assertIsNotEnabled()
        ui.runOnIdle { session.ask(); assertEquals(1, requests.size); first.complete(HttpReply(200, """{"reply":"**Первый ответ**","kind":"consultation","outfits":[],"context":{"last":[],"budget":null}}""")) }
        ui.onNodeWithText("Первый ответ").assertExists()
        ui.onNodeWithText("**Первый вопрос**").assertExists()
        input.performTextInput("Второй вопрос")
        for (message in listOf("Квота AI-сервиса исчерпана.", "Сервер не успел ответить.", "Не удалось подключиться к стилисту.")) {
            send.performClick()
            ui.onNodeWithText(message, substring = true).assertExists()
            input.assertTextContains("Второй вопрос")
            ui.onNodeWithText("Первый ответ").assertExists()
        }
        send.performClick()
        ui.onNodeWithText("AI-стилист временно недоступен. Попробуйте позже").assertExists()
        ui.onNodeWithText("Повторить").performClick()
        ui.onNodeWithText("Второй ответ").assertExists()
        assertEquals(requests[4].toString(), requests[5].toString())
        assertEquals(4, session.chats.active!!.turns.size)
        val history = requests.last().getJSONArray("history")
        assertEquals(2, history.length())
        assertEquals("**Первый вопрос**", history.getJSONObject(0).getString("text"))
        assertEquals("assistant", history.getJSONObject(1).getString("role"))
        assertEquals("**Первый ответ**", history.getJSONObject(1).getString("text"))
    }

    @Test fun historyHonorsBackendLimitsAndNeverIncludesPhoto() = runBlocking {
        val repository = BackendStylistRepository { bytes ->
            assertTrue(bytes.size <= 32768)
            val payload = JSONObject(bytes.decodeToString())
            assertEquals(setOf("message", "history"), payload.keys().asSequence().toSet())
            val history = payload.getJSONArray("history")
            assertTrue(history.length() in 2..8 && history.length() % 2 == 0)
            for (i in 0 until history.length()) {
                val t = history.getJSONObject(i)
                assertEquals(if (i % 2 == 0) "user" else "assistant", t.getString("role"))
                val text = t.getString("text")
                assertTrue(text.codePointCount(0, text.length) <= 1500)
            }
            assertEquals("q9", history.getJSONObject(history.length() - 2).getString("text"))
            HttpReply(503, """{"detail":"stylist_not_configured"}""")
        }
        val history = (0..9).map { ChatExchange("q$it", "👕".repeat(1700)) }
        assertEquals(StylistReply.Failure(AiStatus.NotConfigured), repository.reply(AiRequest.Stylist("текст", history)))
    }

    @Test fun retryAfterBlocksRetryAndSend() {
        var calls = 0
        val session = AiSession(null, { null }, BackendStylistRepository {
            calls++; HttpReply(429, """{"detail":"rate_limited"}""", "60")
        })
        ui.setContent { FitRoomAITheme { AiStylistScreen(session, {}, {}) } }
        ui.runOnIdle { session.prompt = "вопрос"; session.ask() }
        ui.onNodeWithText("Повторить").assertIsNotEnabled()
        ui.onNodeWithContentDescription("Отправить запрос").assertIsNotEnabled()
        ui.runOnIdle { session.retry(); session.ask(); assertEquals(1, calls) }
        assertEquals(60000L, retryDelayMillis("Thu, 01 Jan 1970 00:01:00 GMT", 0))
    }
}
