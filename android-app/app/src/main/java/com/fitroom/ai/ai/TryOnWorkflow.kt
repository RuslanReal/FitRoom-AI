package com.fitroom.ai.ai

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.SystemClock
import android.util.Log
import android.util.AtomicFile
import androidx.compose.runtime.*
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.fitroom.ai.data.repository.LocalProductRepository
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.UUID

internal enum class FitStage { Empty, Ready, Preparing, Uploading, Queued, Processing, Completed, Failed, Uncertain, Disconnected, LimitReached }
internal data class Fitting(val id: UUID, val product: String, val stage: FitStage, val error: String = "", val warning: Boolean = false,
                            val name: String? = null, val price: Int? = null, val created: Long = 0,
                            val geometry: FittingGeometry = FittingGeometry.Square)

internal class FittingStore(private val dir: File) {
    private val manifest = AtomicFile(File(dir, "active.json"))
    fun file(id: UUID, after: Boolean) = File(dir, "$id-${if (after) "after" else "before"}.jpg")
    fun read(): Fitting? {
        val json = try { JSONObject(manifest.openRead().use { it.readBytes() }.decodeToString()) }
            catch (e: java.io.FileNotFoundException) { if (manifest.baseFile.exists()) throw e else return null }
        return Fitting(UUID.fromString(json.getString("id")), json.getString("product"),
            FitStage.valueOf(json.getString("state")), json.optString("error"), json.optBoolean("warning"),
            json.opt("name") as? String, if (json.isNull("price")) null else json.getInt("price"),
            json.optLong("created"), FittingGeometry.from(json.optString("aspect_ratio","1:1")))
    }
    fun save(fit: Fitting) {
        write(manifest, JSONObject().put("id", fit.id.toString()).put("product", fit.product)
            .put("state", fit.stage.name).put("error", fit.error).put("warning", fit.warning)
            .put("aspect_ratio",fit.geometry.ratio).put("name",fit.name).put("price",fit.price).put("created",fit.created).toString().toByteArray())
        if (read() != fit) throw IOException("active fitting not committed")
    }
    fun photo(id: UUID, after: Boolean, bytes: ByteArray) = write(AtomicFile(file(id, after)), bytes)
    private fun write(target: AtomicFile, bytes: ByteArray) {
        dir.mkdirs()
        val pending = File.createTempFile("fitting-", ".tmp", dir)
        try {
            pending.outputStream().use { it.write(bytes); it.fd.sync() }
            java.nio.file.Files.move(pending.toPath(),target.baseFile.toPath(),
                java.nio.file.StandardCopyOption.ATOMIC_MOVE,java.nio.file.StandardCopyOption.REPLACE_EXISTING)
        } finally { pending.delete() }
    }
    fun cleanup(keep: UUID?) {
        dir.listFiles()?.filter { it.name != "active.json" && !it.name.startsWith("active.json.") &&
            (keep == null || it.name !in listOf(file(keep,false).name,file(keep,true).name)) }?.forEach { it.delete() }
    }
    fun clear() { manifest.delete(); cleanup(null) }
}

internal class TryOnWorkflow(
    val store: FittingStore, private val backend: BackendTryOnRepository?,
    private val archive: com.fitroom.ai.ai.history.FittingHistory? = null,
    private val decode: suspend (Uri) -> Bitmap?
) : ViewModel() {
    var fit by mutableStateOf<Fitting?>(null); private set
    var photo by mutableStateOf<PhotoState>(PhotoState.Empty); private set
    var productId by mutableStateOf<String?>(null); private set
    val product get() = LocalProductRepository.byId[fit?.product ?: productId]
    var busy by mutableStateOf(false); private set
    var message by mutableStateOf(""); private set
    private var readJob: Job? = null
    private var nextProduct: String? = null
    private var confirmedAt: Long? = null
    private var storageBroken = false
    init {
        try { fit = store.read(); store.cleanup(fit?.id) }
        catch (_: Exception) { storageBroken = true; message = "Не удалось восстановить примерку. Новая отправка заблокирована." }
        if (archive != null && !storageBroken) {
            busy = fit != null
            viewModelScope.launch {
                val restoring = fit
                try { archive.recover(store,restoring) }
                catch (e: CancellationException) { throw e }
                catch (_: Exception) { message = "Не удалось восстановить историю. Файлы текущей примерки сохранены." }
                finally { if (restoring != null) busy = false }
            }
        }
    }
    val stage get() = fit?.stage ?: when {
        busy || photo == PhotoState.Reading -> FitStage.Preparing
        product != null && photo is PhotoState.Selected -> FitStage.Ready
        else -> FitStage.Empty
    }
    fun select(id: String) {
        if (fit != null) { nextProduct = id; return }
        if (!busy && fit == null) { productId = id; message = if (LocalProductRepository.supportsFitting(id)) "" else "Нет фотографии товара для примерки." }
    }
    fun clearPhoto() { if (!busy && fit == null) { readJob?.cancel(); photo = PhotoState.Empty } }
    fun picked(uri: Uri?) {
        if (uri == null || fit != null || busy) return
        clearPhoto()
        photo = PhotoState.Reading
        readJob = viewModelScope.launch {
            val start = SystemClock.elapsedRealtime()
            photo = try { decode(uri)?.let { PhotoState.Selected(uri, it, encodePhoto(it)) } ?: PhotoState.Error }
                catch (e: CancellationException) { throw e } catch (e: Exception) {
                    message = if (e.message == "photo too large") "Фото не помещается в 2 МиБ. Выберите другой снимок."
                        else "Не удалось открыть фото. Выберите доступный JPEG, PNG или WebP."
                    PhotoState.Error
                }
            Log.i("FitRoomTryOn","prepare_ms=${SystemClock.elapsedRealtime()-start}")
        }
    }
    fun readyToConfirm(): Boolean {
        message = when {
            storageBroken -> "Ошибка локального хранилища. Отправка заблокирована."
            busy || fit != null -> return false
            photo == PhotoState.Error -> "Не удалось подготовить фото. Выберите другое изображение."
            photo !is PhotoState.Selected -> "Сначала выберите свою фотографию"
            product == null -> "Сначала выберите товар"
            !LocalProductRepository.supportsFitting(product!!.id) -> "Нет фотографии товара для примерки."
            backend == null -> "Примерочная недоступна в этой сборке."
            else -> ""
        }
        return message.isEmpty()
    }
    private suspend fun rememberFit(next: Fitting): Boolean {
        try {
            withContext(NonCancellable + Dispatchers.IO) { store.save(next) }
            fit = next
            return true
        } catch (_: IOException) {
            storageBroken = true
            fit = next.copy(stage = FitStage.Uncertain, error = "storage_error")
            return false
        }
    }
    fun startConfirmed() {
        if (!readyToConfirm()) return
        val selected = product!!.id
        val selection = photo as PhotoState.Selected
        val bytes = selection.jpeg ?: return
        val geometry = FittingGeometry.nearest(selection.preview.width, selection.preview.height)
        confirmedAt = SystemClock.elapsedRealtime()
        busy = true
        viewModelScope.launch {
            try {
                backend!!.checkCompatibility()
                val new = Fitting(UUID.randomUUID(), selected, FitStage.Uploading, name = product?.name,
                    price = product?.priceKzt, created = System.currentTimeMillis(), geometry = geometry)
                withContext(Dispatchers.IO) { store.photo(new.id, false, bytes) }
                if (!rememberFit(new)) return@launch
                photo = PhotoState.Empty
                applyRemote(new, withContext(Dispatchers.IO) { backend.submit(new.id, selected, bytes, geometry) })
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                val current = fit
                if (current == null) message = fitMessage((e as? FitError)?.code ?: "preflight")
                else failure(current, e)
            } finally { busy = false }
        }
    }
    private suspend fun failure(current: Fitting, cause: Exception, submitting: Boolean = true) {
        val code = when (cause) {
            is FitError -> cause.code
            is java.io.InterruptedIOException -> "timeout"
            else -> "network"
        }
        val stage = if (!submitting && code !in listOf("http_404","request_not_found","request_content_conflict"))
            FitStage.Disconnected else when (code) {
            "total_limit","budget_limit","daily_limit" -> FitStage.LimitReached
            "request_not_found","request_content_conflict","http_404" -> FitStage.Uncertain
            "invalid_photo","unknown_product","product_image_unavailable","generation_disabled","generation_not_configured",
            "local_access_only","generation_busy","rate_limited","tryon_upload_busy","photo_too_large","result_expired" -> FitStage.Failed
            else -> FitStage.Disconnected
        }
        rememberFit(current.copy(stage = stage, error = code))
    }
    private suspend fun applyRemote(current: Fitting, remote: RemoteFitting) {
        val stage = when (remote.state) {
            "queued" -> FitStage.Queued
            "processing" -> FitStage.Processing
            "completed" -> FitStage.Completed
            "failed" -> FitStage.Failed
            "uncertain" -> FitStage.Uncertain
            else -> throw IOException("unknown job state")
        }
        val next = current.copy(stage = stage, error = remote.error.takeUnless { it == "null" }.orEmpty(), warning = remote.warning)
        if (next == current) return
        if (stage == FitStage.Completed) {
            // Once completion is known, leaving the monitoring screen must not split
            // the durable status, the one image GET and the archive commit.
            withContext(NonCancellable) {
                if (rememberFit(next)) saveCompletedResult(next)
            }
        } else rememberFit(next)
    }
    suspend fun check() {
        val current = fit ?: return
        if (busy || backend == null) return
        busy = true
        try { applyRemote(current, backend.status(current.id)) }
        catch (e: CancellationException) { throw e }
        catch (e: Exception) { failure(current, e, submitting = false) }
        finally { busy = false }
    }
    suspend fun download() {
        val current = fit ?: return
        if (busy || current.stage != FitStage.Completed || backend == null) return
        busy = true
        try { withContext(NonCancellable) { saveCompletedResult(current) } }
        finally { busy = false }
    }

    private suspend fun saveCompletedResult(current: Fitting) {
        val repository = backend ?: return
        try {
            val getStart = SystemClock.elapsedRealtime()
            val bytes = repository.image(current.id)
            val saveStart = SystemClock.elapsedRealtime()
            withContext(Dispatchers.IO) {
                val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes,0,bytes.size,options)
                if (bytes.size !in 4..2097152 || bytes.takeLast(2) != listOf(0xff.toByte(),0xd9.toByte()) ||
                    options.outMimeType != "image/jpeg" || options.outWidth != current.geometry.width || options.outHeight != current.geometry.height)
                    throw FitError("invalid_result_image")
                (BitmapFactory.decodeByteArray(bytes,0,bytes.size) ?: throw FitError("invalid_result_image")).recycle()
                store.photo(current.id,true,bytes)
            }
            archive?.save(store,current)
            rememberFit(current.copy(error = ""))
            val end = SystemClock.elapsedRealtime()
            Log.i("FitRoomTryOn","ratio=${current.geometry.ratio} resolution=${current.geometry.width}x${current.geometry.height} " +
                "bytes=${bytes.size} get_ms=${saveStart-getStart} save_ms=${end-saveStart} total_ms=${confirmedAt?.let { end-it }}")
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { rememberFit(current.copy(error = (e as? FitError)?.code ?: "download_failed")) }
    }
    // Called only by a visible, STARTED destination. Never submits a request.
    suspend fun monitor() {
        var failures = 0
        while (true) {
            val current = fit ?: return
            if (busy) { delay(200); continue }
            when (current.stage) {
                FitStage.Uploading, FitStage.Queued, FitStage.Processing, FitStage.Disconnected -> check()
                FitStage.Completed -> {
                    if (!store.file(current.id,true).isFile && current.error.isEmpty()) download()
                    return
                }
                else -> return
            }
            if (fit?.stage == FitStage.Completed) continue
            if (fit?.stage == FitStage.Disconnected) {
                failures++
                if (failures >= 3) return
                delay(2500L shl failures)
            } else { failures = 0; delay(2500) }
        }
    }
    fun newFitting() {
        if (busy || storageBroken) return
        val current = fit
        if (archive != null && current?.stage == FitStage.Completed) {
            busy = true
            viewModelScope.launch {
                try { archive.save(store,current); clearSlot() }
                catch (e: CancellationException) { throw e }
                catch (_: Exception) { message = "Не удалось сохранить историю. Текущая примерка оставлена на устройстве." }
                finally { busy = false }
            }
        } else clearSlot()
    }
    private fun clearSlot() {
        store.clear(); fit = null; productId = null; photo = PhotoState.Empty; message = ""
        productId = nextProduct
        nextProduct = null
    }
}

internal fun fitMessage(code: String) = when (code) {
    "incompatible" -> "Обновите backend примерочной: требуется поддержка форматов 1K."
    "generation_disabled","generation_not_configured" -> "Генерация отключена или не настроена на сервере."
    "generation_busy","tryon_upload_busy","rate_limited" -> "Сервер занят или достигнут лимит частоты."
    "daily_limit" -> "Достигнут дневной лимит примерок."
    "total_limit" -> "Исчерпан общий лимит примерок."
    "budget_limit" -> "Исчерпан локальный бюджет примерочной."
    "product_image_unavailable","unknown_product" -> "Товар или его фотография недоступны."
    "invalid_photo","photo_too_large" -> "Фотографию нельзя обработать. Выберите другое изображение."
    "local_access_only" -> "Сервер не разрешает доступ с этого устройства."
    "invalid_result_image","missing_result_image" -> "Не удалось получить корректное изображение результата."
    "result_expired","result_unavailable" -> "Результат больше недоступен на сервере (хранение до 24 часов)."
    "preflight" -> "Не удалось проверить backend. Платный запрос не отправлен."
    "storage_error" -> "Ошибка сохранения состояния. Новая платная отправка заблокирована."
    "download_failed" -> "Ошибка загрузки результата. Можно загрузить его снова без генерации."
    "network" -> "Нет ответа сервера. Проверьте Wi-Fi и статус существующего запроса."
    "timeout" -> "Время ожидания истекло. Проверяем статус по прежнему номеру без новой отправки."
    "request_not_found","http_404","request_content_conflict","provider_outcome_unknown","worker_interrupted","generation_interrupted" ->
        "Исход неизвестен. Отсутствие результата не исключает списание."
    "provider_quota","billing_error","billing_or_access_denied","model_unavailable","invalid_api_key" ->
        "Провайдер не выполнил запрос. Проверьте доступ, квоту и биллинг на сервере."
    else -> "Сервер не подтвердил результат примерки."
}
