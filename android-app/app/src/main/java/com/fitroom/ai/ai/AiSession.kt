package com.fitroom.ai.ai

import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.*
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.fitroom.ai.data.model.Product
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.distinctUntilChanged
import com.fitroom.ai.ai.history.ChatHistory

internal sealed interface PhotoState {
    data object Empty : PhotoState
    data object Reading : PhotoState
    data object Error : PhotoState
    class Selected(val uri: Uri, val preview: Bitmap, val jpeg: ByteArray? = null) : PhotoState
}

internal sealed interface AiRequest {
    class TryOn(val photo: Uri, val productId: String) : AiRequest
    class Stylist(val prompt: String, val history: List<ChatExchange>, val contextJson: String? = null,
                  val image: ByteArray? = null, val photoRef: String? = null) : AiRequest
}

internal data class ChatExchange(val question: String, val answer: String)
internal sealed interface StylistReply {
    data class Answer(val text: String, val contextJson: String? = null, val outfitsJson: String? = null) : StylistReply
    data class Failure(val reason: AiStatus, val retryDelayMs: Long = 0) : StylistReply
}
internal enum class AiStatus { Idle, NeedPhoto, NeedProduct, NeedPrompt, PhotoError, Ready, Unavailable,
    Loading, Success, ConnectionError, Timeout, Quota, RateLimit, ServerError, PermissionDenied, TooLong,
    NotConfigured, Temporary, Interrupted, Incompatible, PhotoModelUnavailable }

internal interface AiRepository {
    fun supports(product: Product): Boolean
    suspend fun submit(request: AiRequest.TryOn): AiStatus
    suspend fun reply(request: AiRequest.Stylist): StylistReply
}

internal object OfflineAiRepository : AiRepository {
    override fun supports(product: Product) = true
    override suspend fun submit(request: AiRequest.TryOn) = AiStatus.Unavailable
    override suspend fun reply(request: AiRequest.Stylist) = StylistReply.Failure(AiStatus.Unavailable)
}

/** Stylist uses application history; try-on keeps only an in-memory photo preview. */
internal class AiSession(
    initialProduct: Product?,
    private val readPhoto: suspend (Uri) -> Bitmap?,
    private val repository: AiRepository = OfflineAiRepository,
    val history: ChatHistory = ChatHistory()
) : ViewModel() {
    var product by mutableStateOf(initialProduct?.takeIf(repository::supports))
        private set
    var photo by mutableStateOf<PhotoState>(PhotoState.Empty)
        private set
    var chats by mutableStateOf(history.flow.value)
        private set
    var coolingDown by mutableStateOf(false)
        private set
    init {
        viewModelScope.launch { history.flow.collect { next ->
            if (chats.activeId != null && chats.activeId != next.activeId) clearPhoto()
            chats = next
        } }
        viewModelScope.launch {
            history.flow.map { it.retryAt }.distinctUntilChanged()
                .collectLatest { deadline ->
                    val left = deadline - System.currentTimeMillis()
                    coolingDown = left > 0
                    if (left > 0) { kotlinx.coroutines.delay(left); coolingDown = false }
                }
        }
    }
    var prompt: String
        get() = chats.active?.draft.orEmpty()
        set(value) { history.draft(value) }
    val lastPrompt get() = chats.active?.turns?.lastOrNull()?.takeIf { it.role == "user" }?.text.orEmpty()
    val sending get() = chats.active?.turns?.lastOrNull()?.status == AiStatus.Loading
    val requiresLanPermission get() = repository is BackendStylistRepository
    fun permissionDenied() { status = AiStatus.PermissionDenied }
    private var localStatus by mutableStateOf(AiStatus.Idle)
    var status: AiStatus
        get() = if (localStatus != AiStatus.Idle) localStatus else chats.active?.turns?.lastOrNull()?.status ?: AiStatus.Idle
        private set(value) { localStatus = value }
    private var reading: Job? = null
    fun supports(item: Product) = repository.supports(item)
    fun select(item: Product) {
        product = item.takeIf(::supports)
        status = AiStatus.Idle
    }
    fun clearPhoto() {
        reading?.cancel()
        photo = PhotoState.Empty
        status = AiStatus.Idle
    }
    fun picked(uri: Uri?) {
        if (uri == null) return // Picker cancellation preserves the existing selection.
        clearPhoto()
        photo = PhotoState.Reading
        reading = viewModelScope.launch {
            photo = try { readPhoto(uri)?.let {
                PhotoState.Selected(uri, it, if (history.photoDir != null) encodePhoto(it) else null)
            } ?: PhotoState.Error } catch (e: CancellationException) { throw e }
                catch (_: Exception) { PhotoState.Error }
        }
    }
    val readiness get() = when {
        photo == PhotoState.Error -> AiStatus.PhotoError
        photo !is PhotoState.Selected -> AiStatus.NeedPhoto
        product == null -> AiStatus.NeedProduct
        else -> AiStatus.Ready
    }
    suspend fun tryOn(): Boolean {
        status = readiness
        if (status != AiStatus.Ready) return false
        status = repository.submit(AiRequest.TryOn((photo as PhotoState.Selected).uri, product!!.id))
        return true
    }
    val retryable get() = status in setOf(AiStatus.PhotoModelUnavailable, AiStatus.Temporary, AiStatus.Timeout, AiStatus.ConnectionError,
        AiStatus.RateLimit, AiStatus.Quota, AiStatus.ServerError, AiStatus.Interrupted) && lastPrompt.isNotEmpty()
    fun retry() { if (retryable) history.send(lastPrompt, true, repository) }
    val canAsk get() = photo !in listOf(PhotoState.Reading, PhotoState.Error) &&
        (prompt.isNotBlank() || (photo as? PhotoState.Selected)?.jpeg != null)
    fun ask() = send(prompt.trim().ifEmpty { if ((photo as? PhotoState.Selected)?.jpeg != null) "Оцени образ на фотографии." else "" })
    private fun send(text: String) {
        if (sending || coolingDown) return
        if (text.isEmpty()) { status = AiStatus.NeedPrompt; return }
        if (text.codePointCount(0, text.length) > 1500) { status = AiStatus.TooLong; return }
        status = AiStatus.Idle
        val image = (photo as? PhotoState.Selected)?.jpeg
        if (history.flow.value.active == null) history.newChat()
        history.send(text, false, repository, image)
        if (image != null) clearPhoto()
    }
}
