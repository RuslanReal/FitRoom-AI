package com.fitroom.ai

import android.graphics.Bitmap
import android.net.Uri
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.fitroom.ai.ai.*
import com.fitroom.ai.ui.screens.TryOnResultScreen
import com.fitroom.ai.ui.screens.TryOnScreen
import com.fitroom.ai.ui.screens.FittingHistoryScreen
import com.fitroom.ai.ui.theme.FitRoomAITheme
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.first
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.SocketTimeoutException
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w412dp-h917dp")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class TryOnWorkflowTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()
    private val store by lazy { FittingStore(File(ui.activity.noBackupFilesDir,UUID.randomUUID().toString())) }
    private val posts = AtomicInteger()
    private val reads = AtomicInteger()
    private var state = "queued"
    private var timeout = false
    private var rejected = ""
    private var imageError = ""
    private var imageGate: CompletableDeferred<Unit>? = null
    private var build = "fitroom-backend-13.1"
    private fun jpeg(width: Int,height: Int) =
        ByteArrayOutputStream().apply {
            Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG,85,this)
        }.toByteArray()
    private val image by lazy { jpeg(768,1376) }
    private val square by lazy { jpeg(1024,1024) }
    private fun workflow(history: com.fitroom.ai.ai.history.FittingHistory? = null): TryOnWorkflow {
        val repo = BackendTryOnRepository(FittingTransport { path, media, body, _ ->
            if (path == "/health") return@FittingTransport FittingReply(200,
                """{"build":"$build","status":"ok","api_contract":2,"tryon_geometry":1}""".toByteArray())
            val saved = requireNotNull(store.read())
            if (body != null) {
                posts.incrementAndGet()
                assertEquals("/api/ai/tryon",path)
                val boundary = media!!.substringAfter("multipart/form-data; boundary=")
                val header = body.toString(Charsets.ISO_8859_1)
                assertTrue(header.startsWith("--$boundary\r\n"))
                assertTrue(header.endsWith("\r\n--$boundary--\r\n"))
                assertTrue(header.contains("name=\"request_id\"\r\n\r\n${saved.id}"))
                assertTrue(header.contains("name=\"product_id\"\r\n\r\nhoodie"))
                assertTrue(header.contains("name=\"aspect_ratio\"\r\n\r\n9:16"))
                val start = header.indexOf("Content-Type: image/jpeg\r\n\r\n") + "Content-Type: image/jpeg\r\n\r\n".length
                assertArrayEquals(store.file(saved.id,false).readBytes(),body.copyOfRange(start,header.lastIndexOf("\r\n--$boundary--")))
                if (timeout) throw SocketTimeoutException()
                if (rejected.isNotEmpty()) return@FittingTransport FittingReply(429,"""{"detail":"$rejected"}""".toByteArray())
            } else {
                assertTrue(path.startsWith("/api/ai/tryon/${saved.id}"))
                reads.incrementAndGet()
                if (path.endsWith("/image")) imageGate?.await()
                if (path.endsWith("/image")) return@FittingTransport when (imageError) {
                    "expired" -> FittingReply(410,"""{"detail":"result_expired"}""".toByteArray())
                    "bad" -> FittingReply(200,byteArrayOf(1,2,3))
                    else -> FittingReply(200,image)
                }
                if (state == "missing") return@FittingTransport FittingReply(404,"""{"detail":"request_not_found"}""".toByteArray())
            }
            FittingReply(if (body == null) 200 else 202, JSONObject().put("request_id", saved.id.toString())
                .put("state",state).toString().toByteArray())
        })
        return TryOnWorkflow(store,repo,history) { Bitmap.createBitmap(900,1500,Bitmap.Config.ARGB_8888) }
    }
    private fun until(test: () -> Boolean) = ui.waitUntil(10000) {
        org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
        test()
    }
    private fun ready(flow: TryOnWorkflow) {
        ui.runOnIdle { flow.select("hoodie"); flow.picked(Uri.parse("content://picker/person")) }
        until { flow.stage == FitStage.Ready }
    }
    private fun send(flow: TryOnWorkflow) {
        ui.runOnIdle { flow.startConfirmed(); flow.startConfirmed() }
        until { !flow.busy }
    }
    @Test fun leavingMonitorForResultThenHistoryPublishesWithoutReopening() {
        val history = (ui.activity.applicationContext as FitRoomApplication).fittingHistory
        val flow = workflow(history)
        ready(flow); send(flow)
        val page = androidx.compose.runtime.mutableStateOf("monitor")
        imageGate = CompletableDeferred()
        state = "completed"
        ui.setContent { FitRoomAITheme {
            when (page.value) {
                "monitor" -> TryOnScreen(flow,{}, { page.value = "result" },{})
                "result" -> TryOnResultScreen(flow,{},{},{ page.value = "history" })
                else -> FittingHistoryScreen(history,{ flow.fit?.id },{},{},{},saving = flow.busy && flow.stage == FitStage.Completed)
            }
        } }
        until { flow.stage == FitStage.Completed }
        ui.onNodeWithText("Посмотреть результат").performScrollTo().performClick()
        ui.onNodeWithText("Мои примерки").performScrollTo().performClick()
        ui.onNodeWithText("Сохраняем результат примерки…").assertExists()
        ui.onNodeWithText("Создать первую примерку").assertDoesNotExist()
        val title = flow.fit!!.name!!
        fun visible(count: Int) = until { ui.onAllNodesWithText(title).fetchSemanticsNodes().size == count }
        imageGate!!.complete(Unit)
        visible(1)
        until { !flow.busy }
        val first = runBlocking { history.entries.first().single() }
        ui.runOnIdle { flow.newFitting() }
        until { !flow.busy }
        ready(flow); send(flow)
        visible(2)
        val second = flow.fit!!
        runBlocking { history.save(store,second) }
        assertEquals(2,runBlocking { history.entries.first().size })
        runBlocking { history.remove(first,second.id) }
        visible(1)
        val restored = workflow(history)
        until { !restored.busy }
        assertEquals(second,restored.fit)
        assertArrayEquals(image,history.file(runBlocking { history.entries.first().single() },true)!!.readBytes())
        assertEquals(2,posts.get())
    }
    @Test fun legacyImportAndNewArchiveSurviveClearingCurrentAndOfflineViewing() {
        val app = ui.activity.applicationContext as FitRoomApplication
        val history = app.fittingHistory
        fun rows() = runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            history.entries.first()
        } }
        val legacy = Fitting(UUID.randomUUID(),"hoodie",FitStage.Completed)
        store.photo(legacy.id,false,image)
        store.photo(legacy.id,true,square)
        File(store.file(legacy.id,false).parentFile,"active.json").writeText(
            """{"id":"${legacy.id}","product":"hoodie","state":"Completed","error":"","warning":false}""")
        val archiveDir = File(app.noBackupFilesDir,"saved-fittings").apply { mkdirs() }
        val unpublished = File(archiveDir,"${legacy.id}-before.jpg").apply { writeBytes(image) }
        val abandoned = File(archiveDir,"${UUID.randomUUID()}-after.jpg").apply { writeBytes(image) }
        val flow = workflow(history)
        until { !flow.busy }
        runBlocking { history.recover(store,legacy) }
        val old = rows().single()
        assertEquals(legacy.id.toString(),old.requestId)
        assertArrayEquals(image,unpublished.readBytes())
        assertFalse(abandoned.exists())
        ui.runOnIdle { flow.newFitting() }
        until { !flow.busy }
        assertTrue(history.file(old,true)!!.isFile)
        ready(flow)
        state = "completed"
        send(flow)
        runBlocking { flow.monitor() }
        val current = flow.fit!!
        val newest = rows().first()
        assertEquals(current.id.toString(),newest.requestId)
        assertEquals(current.price,newest.price)
        runBlocking { history.save(store,current.copy(price = 1)) }
        assertEquals(newest.price,rows().first().price)
        ui.setContent { FitRoomAITheme {
            com.fitroom.ai.ui.screens.SavedFittingScreen(history,newest.requestId,{},{})
        } }
        until { ui.onAllNodesWithContentDescription("После AI").fetchSemanticsNodes().isNotEmpty() }
        history.file(newest,false)!!.delete()
        ui.onNodeWithText("До").performScrollTo().performClick()
        until { ui.onAllNodesWithText("Изображение недоступно").fetchSemanticsNodes().isNotEmpty() }
        val exported = File.createTempFile("gallery-", ".jpg",ui.activity.cacheDir)
        com.fitroom.ai.ui.screens.exportImage(app.contentResolver,history.file(newest,true),exported.name,Uri.fromFile(exported),newest.ratio)
        runBlocking {
            history.remove(old,current.id)
            history.remove(newest,current.id)
            history.recover(store,current)
        }
        assertTrue(rows().isEmpty())
        assertTrue(store.file(current.id,true).exists())
        assertFalse(history.file(old,true)!!.exists())
        assertArrayEquals(image,exported.readBytes())
        assertEquals(current,store.read())
        assertEquals(1,posts.get())
    }
    @Test fun onePostRestoredPollingAndLocalComparison() {
        val initial = workflow()
        ready(initial); send(initial)
        assertEquals(initial.fit,store.read())
        assertEquals(FitStage.Queued, initial.stage)
        val restored = workflow()
        assertEquals(initial.fit!!.id,restored.fit!!.id)
        state = "processing"
        runBlocking { restored.check() }
        assertEquals(FitStage.Processing, restored.stage)
        state = "completed"
        runBlocking { restored.monitor() }
        val saved = requireNotNull(restored.fit)
        assertArrayEquals(image,store.file(saved.id,true).readBytes())
        val cached = workflow()
        val previousReads = reads.get()
        runBlocking { cached.monitor() }
        assertEquals(previousReads,reads.get())
        var opened = ""
        ui.setContent { FitRoomAITheme { TryOnResultScreen(cached,{ opened = it },{}) } }
        until { ui.onAllNodesWithContentDescription("После AI").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("До").performScrollTo().performClick()
        until { ui.onAllNodesWithContentDescription("До").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("Открыть карточку товара").performScrollTo().performClick()
        assertEquals("hoodie",opened)
        assertEquals(previousReads,reads.get())
        store.file(saved.id,true).delete()
        imageError = "bad"; runBlocking { cached.download() }
        assertEquals("invalid_result_image",cached.fit!!.error)
        imageError = "expired"; runBlocking { cached.download() }
        assertEquals("result_expired",cached.fit!!.error)
        imageError = ""; runBlocking { cached.download() }
        assertArrayEquals(image,store.file(saved.id,true).readBytes())
        assertEquals(1,posts.get())
    }
    @Test fun timeoutThenMissingOrUncertainNeverReplaysPost() {
        val flow = workflow()
        timeout = true
        ready(flow); send(flow)
        assertEquals(FitStage.Disconnected,flow.stage)
        val restored = workflow()
        state = "missing"; runBlocking { restored.check() }
        assertEquals(FitStage.Uncertain,restored.stage)
        state = "uncertain"; runBlocking { restored.check(); restored.monitor() }
        restored.startConfirmed()
        assertEquals(1,posts.get())
        assertEquals(flow.fit!!.id,store.read()!!.id)
    }

    @Test fun leavingWaitingScreenThenReturningResumesOnlyReads() {
        val flow = workflow()
        ready(flow); send(flow)
        state = "processing"
        val visible = androidx.compose.runtime.mutableStateOf(true)
        ui.setContent { FitRoomAITheme { if (visible.value) TryOnScreen(flow, {}, {}, {}) } }
        until { flow.stage == FitStage.Processing }
        ui.runOnIdle { visible.value = false }
        ui.waitForIdle()
        val key = store.read()!!.id
        state = "completed"
        assertEquals(FitStage.Processing, flow.stage)
        ui.runOnIdle { visible.value = true }
        until { store.file(key,true).isFile && !flow.busy }
        assertEquals(FitStage.Completed,flow.stage)
        assertEquals(key,flow.fit!!.id)
        assertEquals(1,posts.get())
    }
    @Test fun capsIncompatibleServerAndMissingCatalogPhoto() {
        val flow = workflow()
        ready(flow)
        flow.select("coat_wool")
        assertFalse(flow.readyToConfirm())
        flow.select("hoodie")
        build = "fitroom-backend-12.9"
        send(flow)
        assertEquals(0,posts.get())
        build = "fitroom-backend-13.1"
        for (limit in listOf("budget_limit","daily_limit","total_limit")) {
            rejected = limit
            send(flow)
            assertEquals(FitStage.LimitReached,flow.stage)
            assertEquals(limit,flow.fit!!.error)
            flow.newFitting(); ready(flow)
        }
        assertEquals(3,posts.get())
    }
}
