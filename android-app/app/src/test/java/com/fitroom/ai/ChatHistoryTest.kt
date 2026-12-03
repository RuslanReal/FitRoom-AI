package com.fitroom.ai

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.room.Room
import com.fitroom.ai.ai.*
import com.fitroom.ai.ai.history.*
import com.fitroom.ai.ui.components.StylistAnswer
import com.fitroom.ai.ui.theme.FitRoomAITheme
import kotlinx.coroutines.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.util.UUID

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ChatHistoryTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()
    private val file = UUID.randomUUID().toString()
    private lateinit var db: ChatDatabase
    private lateinit var store: ChatHistory
    private val state get() = store.flow.value
    private fun until(predicate: () -> Boolean) = ui.waitUntil(10000) {
        org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
        predicate()
    }
    private fun open() {
        db = Room.databaseBuilder(ui.activity.applicationContext, ChatDatabase::class.java, file).build()
        ui.runOnIdle { store = ChatHistory(db, java.io.File(ui.activity.noBackupFilesDir, file)) }
        until { state.ready }
    }
    private fun close() {
        val flushed = CoroutineScope(Dispatchers.Default).async { store.flushed() }
        until { flushed.isCompleted }
        runBlocking { flushed.await() }
        ui.runOnIdle { store.close() }
        db.close()
    }
    @Test fun activeDraftTranscriptAndInterruptedRequestSurviveDatabaseReopen() {
        open()
        val pending = CompletableDeferred<HttpReply>()
        val outputs = ArrayDeque(listOf("**Образ**", ""))
        val requests = mutableListOf<JSONObject>()
        val taskState = JSONObject("""{"version":2,"preferences":{},"dialogue":{},"task":{"task_id":"00000000-0000-4000-8000-000000000001","type":"create","constraints":{"budget":40000,"budget_min":15000,"category_limits":{"shoes":10000}},"last_verified_ids":["hoodie"]}}""")
        val backend = BackendStylistRepository { bytes ->
            requests += JSONObject(bytes.decodeToString())
            if (outputs.removeFirst().isEmpty()) pending.await() else {
                val json = JSONObject("""{"kind":"recommendation","introduction":"Начните с мягкой фактуры.","reply":"Непроверенный текст","context":{"budget":40000,"last":["hoodie"],"recent":[["shirt"],["hoodie"]],"intent":"alternative"},"outfits":[{"items":[{"id":"hoodie","price":18990,"name":"Худи Oversize"}],"total":18990,"remaining":21010}]}""")
                HttpReply(200,json.put("state",taskState).toString())
            }
        }
        ui.runOnIdle {
            store.newChat(); store.newChat()
            assertEquals(1, state.dialogs.size)
            store.draft("Первый вопрос"); store.send("Первый вопрос", false, backend)
        }
        until { state.active!!.turns.size == 2 }
        val id = state.activeId!!
        ui.runOnIdle {
            assertEquals("Первый вопрос", state.active!!.title)
            store.rename(id, "Гардероб"); store.scroll(id, 128)
            store.draft("Увеличь бюджет на 10к"); store.send("Увеличь бюджет на 10к", false, backend)
            store.draft("Новый черновик")
        }
        until { requests.size == 2 }
        val pendingId = state.active!!.turns.last().id
        close(); open()
        val restored = state.active!!
        assertEquals(id, restored.id); assertEquals("Гардероб", restored.title)
        assertEquals(128, restored.scroll); assertEquals("Новый черновик", restored.draft)
        assertTrue(restored.turns[1].text.contains("**Итого: 18 990 ₸**"))
        assertFalse(restored.turns[1].text.contains("Непроверенный"))
        assertTrue(restored.turns[1].text.startsWith("Начните с мягкой фактуры."))
        assertEquals(2, JSONObject(restored.contextJson!!).getJSONArray("recent").length())
        assertNotNull(restored.turns[1].outfitsJson)
        val savedAnswer = restored.turns[1]
        ui.setContent { FitRoomAITheme { StylistAnswer(savedAnswer.text, savedAnswer.outfitsJson) {} } }
        ui.onNodeWithText("Худи Oversize").assertHasClickAction()
        ui.onNodeWithText("Остаток бюджета: 21 010 ₸").assertExists()
        assertEquals(40000, JSONObject(restored.contextJson!!).getInt("budget"))
        assertEquals(40000, requests.last().getJSONObject("context").getInt("budget"))
        assertEquals(taskState.toString(),JSONObject(restored.contextJson!!).getJSONObject("state").toString())
        val transport = LanStylistClient("127.0.0.1")
        val payload = requests.last().toString().toByteArray()
        val health = JSONObject().put("build","test")
        val oldPayload = JSONObject(transport.compatiblePayload(payload,health).decodeToString())
        assertFalse(oldPayload.has("state"))
        assertFalse(oldPayload.has("context_version"))
        val negotiated = JSONObject(transport.compatiblePayload(payload,health.put("stylist_context_version",2)).decodeToString())
        assertFalse(negotiated.has("context"))
        assertEquals(taskState.toString(),negotiated.getJSONObject("state").toString())
        assertEquals(AiStatus.Interrupted, restored.turns.last().status)
        ui.runOnIdle {
            store.send("Увеличь бюджет на 10к", true, BackendStylistRepository { bytes ->
                assertEquals(requests.last().toString(), JSONObject(bytes.decodeToString()).toString())
                HttpReply(200, """{"reply":"Готово","kind":"consultation","outfits":[],"context":{"last":[],"budget":null}}""")
            })
        }
        until { state.active!!.turns.size == 4 }
        assertEquals(pendingId, state.active!!.turns[2].id)
        assertEquals("Новый черновик", state.active!!.draft)
        ui.runOnIdle { store.remove(id) }
        close(); open()
        assertTrue(state.dialogs.isEmpty())
        assertTrue(withDatabase { messages().isEmpty() })
        close()
    }
    private fun <T> withDatabase(block: ChatDatabase.Queries.() -> T): T =
        runBlocking(Dispatchers.IO) { db.chats().block() }

    @Test fun lateRepliesStayInOriginatingChatAndCannotReviveDeletedChat() {
        open()
        val pending = CompletableDeferred<HttpReply>()
        val deleted = CompletableDeferred<HttpReply>()
        val started = CompletableDeferred<Unit>()
        val a = ui.runOnIdle {
            store.draft("A"); store.send("A", false, BackendStylistRepository { pending.await() })
            state.activeId!!
        }
        val b = ui.runOnIdle {
            store.newChat(); store.draft("Б"); store.send("Б", false, BackendStylistRepository {
                assertEquals(0, JSONObject(it.decodeToString()).getJSONArray("history").length())
                started.complete(Unit)
                deleted.await()
            })
            state.activeId!!
        }
        ui.runOnIdle { pending.complete(HttpReply(200, """{"reply":"Только A","context":{"budget":25000,"last":[]},"kind":"consultation","outfits":[]}""")) }
        until { state.dialogs.single { it.id == a }.turns.size == 2 }
        until { started.isCompleted }
        assertEquals(b, state.activeId); assertEquals(1, state.active!!.turns.size)
        ui.runOnIdle { store.remove(b); deleted.complete(HttpReply(200, """{"reply":"Поздно","kind":"consultation","outfits":[],"context":{"last":[],"budget":null}}""")) }
        close(); open()
        assertEquals(a, state.activeId)
        assertEquals(listOf("A", "Только A"), state.active!!.turns.map { it.text })
        assertEquals(1, state.dialogs.size)
        ui.runOnIdle {
            store.newChat(); store.draft("Отдельный вопрос")
            store.send("Отдельный вопрос", false, BackendStylistRepository {
                assertFalse(JSONObject(it.decodeToString()).has("context"))
                assertEquals(0, JSONObject(it.decodeToString()).getJSONArray("history").length())
                HttpReply(200, """{"reply":"Новый ответ","kind":"consultation","outfits":[],"context":{"last":[],"budget":null}}""")
            })
        }
        until { state.active!!.turns.size == 2 }
        ui.runOnIdle { store.select(a) }
        assertEquals(listOf("A", "Только A"), state.active!!.turns.map { it.text })
        close()
    }

    @Test fun versionOneMigratesWithDraftSelectionAndTranscript() = verifyMigration(1)
    @Test fun versionTwoKeepsCardsAndContextWhenPhotoColumnAdded() = verifyMigration(2)
    @Test fun versionThreeRetainsStylistDataWhenFittingsAdded() = verifyMigration(3)
    @Test fun versionFourKeepsSquareArchiveWhenGeometryAdded() = verifyMigration(4)

    private fun verifyMigration(version: Int) {
        val path = "schemas/com.fitroom.ai.ai.history.ChatDatabase/$version.json"
        val schema = listOf(java.io.File(path), java.io.File("app/$path")).first { it.exists() }
        val entities = JSONObject(schema.readText()).getJSONObject("database").getJSONArray("entities")
        ui.activity.openOrCreateDatabase(file, 0, null).use { old ->
            for (i in 0 until entities.length()) {
                val entity = entities.getJSONObject(i)
                fun sql(value: String) = value.replace("\${TABLE_NAME}", entity.getString("tableName"))
                old.execSQL(sql(entity.getString("createSql")))
                val indexes = entity.optJSONArray("indices") ?: continue
                for (j in 0 until indexes.length()) old.execSQL(sql(indexes.getJSONObject(j).getString("createSql")))
            }
            old.execSQL("INSERT INTO dialogs(id,title,draft,created,updated,scroll,named) VALUES('a','Название','Черновик',1,2,31,1)")
            old.execSQL("INSERT INTO messages(id,dialogId,role,text,state,sent,position) VALUES('m','a','assistant','**Ответ**','Success',2,0)")
            old.execSQL("INSERT INTO selection(singleton,active,retryAt) VALUES(0,'a',0)")
            if (version >= 2) {
                old.execSQL("""UPDATE dialogs SET contextJson='{"budget":30000,"last":["hoodie"]}'""")
                old.execSQL("""UPDATE messages SET outfitsJson='[{"items":[{"id":"hoodie","name":"Худи Oversize","price":18990}],"total":18990,"remaining":11010}]'""")
            }
            if (version == 4) old.execSQL("""INSERT INTO fittings
                (requestId,productId,name,currency,beforeFile,afterFile,price,created)
                VALUES('legacy','hoodie','Снимок','KZT','before.jpg','after.jpg',18990,10)""")
            old.version = version
        }
        open()
        assertEquals("Черновик", state.active!!.draft)
        if (version == 4) {
            val row = runBlocking(Dispatchers.IO) { db.fittings().find("legacy") }
            assertEquals("1:1",row.ratio)
            assertEquals("after.jpg",row.afterFile)
            assertEquals(18990,row.price)
        }
        assertEquals("**Ответ**", state.active!!.turns.single().text)
        assertNull(state.active!!.turns.single().photoName)
        assertEquals(31, state.active!!.scroll)
        assertEquals("a", state.activeId)
        if (version == 1) assertNull(state.active!!.contextJson) else {
            assertEquals(30000, JSONObject(state.active!!.contextJson!!).getInt("budget"))
            assertEquals("hoodie", readOutfits(org.json.JSONArray(state.active!!.turns.single().outfitsJson!!))
                .single().items.single().id)
        }
        close()
    }

    @Test fun savedPhotoSurvivesReopenManualRetryAndIsNotSentToAnotherChat() {
        open()
        val bytes = byteArrayOf(5, 6, 7)
        val images = mutableListOf<ByteArray?>()
        val repository = object : AiRepository by OfflineAiRepository {
            override suspend fun reply(request: AiRequest.Stylist): StylistReply {
                images += request.image
                return if (images.size == 1) StylistReply.Failure(AiStatus.Timeout)
                else StylistReply.Answer("Ответ")
            }
        }
        ui.runOnIdle { store.newChat(); store.send("Оцени", false, repository, bytes) }
        until { state.active!!.turns.lastOrNull()?.status == AiStatus.Timeout }
        val chat = state.activeId!!
        val original = state.active!!.turns.single()
        close(); open()
        val photo = store.photoFile(original.photoName!!)!!
        assertArrayEquals(bytes, photo.readBytes())
        ui.runOnIdle { store.send("Оцени", true, repository) }
        until { state.active!!.turns.size == 2 }
        assertEquals(original.id, state.active!!.turns.first().id)
        assertArrayEquals(bytes, images[1])
        ui.runOnIdle { store.send("А какой цвет лучше?", false, repository) }
        until { state.active!!.turns.size == 4 }
        assertNull(images.last())
        ui.runOnIdle { store.send("Пересмотри фото", false, repository) }
        until { state.active!!.turns.size == 6 }
        assertArrayEquals(bytes, images.last())
        ui.runOnIdle { store.newChat(); store.send("Пересмотри фото", false, repository) }
        until { state.active!!.turns.size == 2 }
        assertNull(images.last())
        ui.runOnIdle { store.remove(chat) }
        until { !photo.exists() }
        close()
    }
}
