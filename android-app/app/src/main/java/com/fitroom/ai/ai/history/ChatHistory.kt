package com.fitroom.ai.ai.history

import com.fitroom.ai.ai.*
import java.util.UUID
import java.io.File
import java.io.IOException
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.*

private fun id() = UUID.randomUUID().toString()
internal data class Turn(val text: String, val role: String, val status: AiStatus,
    val id: String = id(), val time: Long = System.currentTimeMillis(), val outfitsJson: String? = null,
    val photoName: String? = null)
internal data class Dialog(val id: String = id(), val title: String = "Новый чат", val named: Boolean = false,
    val created: Long = System.currentTimeMillis(), val updated: Long = created, val draft: String = "",
    val scroll: Int = 0, val turns: List<Turn> = emptyList(), val contextJson: String? = null)
internal data class History(val dialogs: List<Dialog> = emptyList(), val activeId: String? = null,
    val ready: Boolean = true, val retryAt: Long = 0, val storageFailed: Boolean = false) {
    val active get() = dialogs.find { it.id == activeId }
}

/** Main-thread commands publish immutable snapshots. A single IO writer commits deltas in order.
 * Application lifetime: navigation never owns a pending request or its destination. */
internal class ChatHistory(private val db: ChatDatabase? = null, val photoDir: File? = null) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val writes = Channel<suspend () -> Unit>(Channel.UNLIMITED)
    private val state = MutableStateFlow(History(ready = db == null))
    val flow = state.asStateFlow()
    private val current get() = state.value
    init {
        if (db != null) scope.launch {
            try { state.value = withContext(Dispatchers.IO) {
                val dao = db.chats()
                dao.interrupt()
                val messages = dao.messages().groupBy({ it.dialogId }, {
                    Turn(it.text, it.role, AiStatus.valueOf(it.state), it.id, it.sent, it.outfitsJson, it.photoName)
                })
                val dialogs = dao.dialogs().map { Dialog(it.id, it.title, it.named, it.created, it.updated,
                    it.draft, it.scroll, messages[it.id].orEmpty(), it.contextJson) }
                val selection = dao.selection()
                val used = messages.values.flatten().mapNotNull { it.photoName }.toSet()
                photoDir?.listFiles()?.filter { it.name !in used }?.forEach { it.delete() }
                History(dialogs, selection?.active, retryAt = selection?.retryAt ?: 0)
            } } catch (_: android.database.sqlite.SQLiteException) {
                state.value = History(ready = false, storageFailed = true)
                return@launch
            }
            for (write in writes) write()
        }
    }
    private fun persist(block: ChatDatabase.Queries.() -> Unit): Deferred<Boolean> {
        val done = CompletableDeferred<Boolean>()
        if (db == null) done.complete(true) else writes.trySend {
            if (current.storageFailed) { done.complete(false); return@trySend }
            try {
                withContext(Dispatchers.IO) { db.runInTransaction { db.chats().block() } }
                done.complete(true)
            } catch (_: android.database.sqlite.SQLiteException) {
                state.value = current.copy(storageFailed = true, ready = false)
                done.complete(false)
            } catch (_: IOException) {
                state.value = current.copy(storageFailed = true, ready = false)
                done.complete(false)
            }
        }.getOrThrow()
        return done
    }
    private fun Dialog.row() = ChatDatabase.Dialog().also {
        it.id = id; it.title = title; it.named = named; it.created = created; it.updated = updated
        it.draft = draft; it.scroll = scroll
        it.contextJson = contextJson
    }
    private fun Turn.row(chat: String, index: Int) = ChatDatabase.Message().also {
        it.id = id; it.dialogId = chat; it.role = role; it.text = text; it.state = status.name
        it.position = index; it.sent = time
        it.outfitsJson = outfitsJson
        it.photoName = photoName
    }
    private fun History.selection() = ChatDatabase.Selection().also { it.active = activeId; it.retryAt = retryAt }
    private fun save(d: Dialog, changed: List<Int> = emptyList(), activate: Boolean = false,
                     retryAt: Long = current.retryAt, writePhoto: () -> Unit = {}): Deferred<Boolean> {
        val next = current.copy(dialogs = (current.dialogs.filterNot { it.id == d.id } + d)
            .sortedByDescending { it.updated }, activeId = if (activate) d.id else current.activeId, retryAt = retryAt)
        state.value = next
        return persist {
            writePhoto()
            saveDialog(d.row())
            changed.forEach { saveMessage(d.turns[it].row(d.id, it)) }
            saveSelection(next.selection())
        }
    }
    fun select(id: String) {
        if (current.dialogs.none { it.id == id }) return
        val next = current.copy(activeId = id)
        state.value = next
        persist { saveSelection(next.selection()) }
    }
    fun newChat() {
        if (!current.ready) return
        current.dialogs.firstOrNull { it.turns.isEmpty() && it.draft.isBlank() && !it.named }
            ?.let { select(it.id); return }
        save(Dialog(), activate = true)
    }
    fun rename(id: String, title: String) {
        val d = current.dialogs.find { it.id == id } ?: return
        if (title.isNotBlank()) save(d.copy(title = title.trim().take(100), named = true, updated = System.currentTimeMillis()))
    }
    fun remove(id: String) {
        val files = current.dialogs.find { it.id == id }?.turns.orEmpty().mapNotNull { it.photoName }.toSet()
        val rest = current.dialogs.filterNot { it.id == id }
        val next = current.copy(dialogs = rest, activeId = if (current.activeId == id) rest.firstOrNull()?.id else current.activeId)
        state.value = next
        val done = persist { delete(id); saveSelection(next.selection()) }
        scope.launch {
            if (done.await()) withContext(Dispatchers.IO) {
                files.forEach { photoFile(it)?.delete() }
            }
        }
    }
    fun draft(value: String) {
        if (!current.ready || value == current.active?.draft.orEmpty()) return
        val d = current.active ?: Dialog()
        save(d.copy(draft = value, updated = System.currentTimeMillis()), activate = true)
    }
    fun scroll(chat: String?, value: Int) {
        val d = current.dialogs.find { it.id == chat } ?: return
        if (value != d.scroll) save(d.copy(scroll = value))
    }
    fun photoFile(name: String): File? = photoDir?.takeIf {
        name.matches(Regex("[0-9a-f-]{36}\\.jpg"))
    }?.let { File(it, name) }

    fun send(text: String, retry: Boolean, backend: AiRepository, image: ByteArray? = null) {
        val d = current.active ?: return
        if (!current.ready || current.retryAt > System.currentTimeMillis() || d.turns.lastOrNull()?.status == AiStatus.Loading) return
        val old = d.turns.lastOrNull()
        val reuse = image == null && old?.role == "user" && old.status != AiStatus.Success && old.text == text
        if (retry && !reuse) return
        val revisit = Regex("(посмотри|рассмотри|проверь).*(снова|ещё раз|еще раз).*(фото|снимок)|(?:пересмотри|увеличь).*фото", RegexOption.IGNORE_CASE)
        val name = when {
            image != null -> "${id()}.jpg"
            revisit.containsMatchIn(text) -> d.turns.lastOrNull { it.photoName != null && it.status == AiStatus.Success }?.photoName
            else -> null
        }
        val pending = if (reuse) old!!.copy(status = AiStatus.Loading) else Turn(text, "user", AiStatus.Loading, photoName = name)
        val before = if (reuse) d.turns.dropLast(1) else d.turns
        val context = before.zipWithNext().filter { (q,a) -> q.role == "user" && q.status == AiStatus.Success && a.role == "assistant" }
            .takeLast(4).map { (q,a) -> ChatExchange(q.text, a.text) }
        val index = before.size
        val committed = save(d.copy(turns = before + pending, title = if (index == 0 && !d.named)
            text.lineSequence().first().take(50) else d.title, updated = System.currentTimeMillis()), listOf(index),
            writePhoto = {
                if (image != null) {
                    val file = photoFile(pending.photoName!!) ?: throw IOException("no photo storage")
                    file.parentFile?.mkdirs()
                    file.writeBytes(image)
                }
            })
        scope.launch {
            if (!committed.await() || current.dialogs.none { it.id == d.id }) return@launch
            val bytes = pending.photoName?.let { key -> withContext(Dispatchers.IO) {
                try { photoFile(key)?.takeIf { it.length() in 1..2097152 }?.readBytes() }
                catch (_: IOException) { null }
            } }
            val reply = if (pending.photoName != null && bytes == null) StylistReply.Failure(AiStatus.PhotoError)
                else backend.reply(AiRequest.Stylist(text, context, d.contextJson, bytes, pending.photoName?.removeSuffix(".jpg")))
            val target = current.dialogs.find { it.id == d.id } ?: return@launch
            if (target.turns.lastOrNull()?.id != pending.id) return@launch
            val now = System.currentTimeMillis()
            when (reply) {
                is StylistReply.Answer -> save(target.copy(turns = before + pending.copy(status = AiStatus.Success) +
                    Turn(reply.text, "assistant", AiStatus.Success, outfitsJson = reply.outfitsJson), updated = now,
                    contextJson = reply.contextJson ?: target.contextJson,
                    draft = if (target.draft.trim() == text) "" else target.draft), listOf(index, index + 1))
                is StylistReply.Failure -> save(target.copy(turns = before + pending.copy(status = reply.reason),
                    updated = now), listOf(index), retryAt = maxOf(current.retryAt,
                    now + reply.retryDelayMs.coerceAtMost(Long.MAX_VALUE - now)))
            }
        }
    }
    suspend fun flushed() { persist {}.await() }
    fun close() { scope.cancel(); writes.close() }
}
