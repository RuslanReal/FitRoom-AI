package com.fitroom.ai.ai

import java.io.IOException
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.SocketTimeoutException
import java.net.URL
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

internal data class HttpReply(val status: Int, val body: String, val retryAfter: String? = null)
internal fun retryDelayMillis(header: String?, now: Long = System.currentTimeMillis()): Long {
    val value = header?.trim() ?: return 0
    if (value.matches(Regex("[0-9]+"))) return (value.toLongOrNull() ?: Long.MAX_VALUE)
        .coerceAtMost(Long.MAX_VALUE / 1000) * 1000
    return try {
        (java.time.ZonedDateTime.parse(value, java.time.format.DateTimeFormatter.RFC_1123_DATE_TIME)
            .toInstant().toEpochMilli() - now).coerceAtLeast(0)
    } catch (_: java.time.DateTimeException) { 0 }
}
internal fun interface StylistHttpClient {
    suspend fun post(payload: ByteArray): HttpReply
    suspend fun postPhoto(payload: ByteArray, jpeg: ByteArray): HttpReply = HttpReply(426, "")
}

internal suspend fun contractCheckedPost(health: HttpReply, send: suspend (JSONObject) -> HttpReply): HttpReply {
    if (health.status == 404) return HttpReply(426, "")
    if (health.status != 200) return health
    val info = try { JSONObject(health.body) } catch (_: JSONException) { return HttpReply(426, "") }
    if (info.opt("api_contract") != 2 || info.opt("status") != "ok" || (info.opt("build") as? String).isNullOrBlank())
        return HttpReply(426, "")
    return send(info)
}

internal class LanStylistClient(host: String) : StylistHttpClient {
    private val endpoint = URL("http://$host:8000/api/ai/stylist")
    internal fun compatiblePayload(payload: ByteArray, health: JSONObject): ByteArray {
        val json = JSONObject(payload.decodeToString())
        val build = health.getString("build")
        if (health.optInt("stylist_context_version") == 2) {
            json.put("context_version",2)
            if (json.has("state")) json.remove("context")
        } else {
            json.remove("state")
            json.remove("photo_ref")
        }
        if (build.startsWith("fitroom-backend-12.7")) {
            json.optJSONObject("context")?.apply {
                remove("visual")
                if (build in setOf("fitroom-backend-12.7.1", "fitroom-backend-12.7.2"))
                    for (key in listOf("preferred_style", "preferred_colors", "categories", "pending", "question")) remove(key)
                if (build == "fitroom-backend-12.7.1") { remove("recent"); remove("intent") }
            }
        }
        return boundedPayload(json)
    }
    override suspend fun post(payload: ByteArray): HttpReply = contractCheckedPost(request(URL(endpoint, "/health"), null)) {
        request(endpoint, compatiblePayload(payload,it))
    }
    override suspend fun postPhoto(payload: ByteArray, jpeg: ByteArray): HttpReply =
        contractCheckedPost(request(URL(endpoint, "/health"), null)) { health ->
            if (health.getString("build").startsWith("fitroom-backend-12.7")) HttpReply(426, "")
            else {
                val compatible = compatiblePayload(payload,health)
                val body = java.nio.ByteBuffer.allocate(4 + compatible.size + jpeg.size)
                    .putInt(compatible.size).put(compatible).put(jpeg).array()
                request(URL("$endpoint/photo"), body, "application/octet-stream")
            }
        }
    private suspend fun request(url: URL, payload: ByteArray?, mediaType: String = "application/json; charset=utf-8"): HttpReply = withContext(Dispatchers.IO) {
        val connection = url.openConnection(Proxy.NO_PROXY) as HttpURLConnection
        try {
            connection.apply {
                requestMethod = if (payload == null) "GET" else "POST"
                connectTimeout = 5000
                readTimeout = 65000 // backend timeout can be configured up to 60 seconds
                instanceFollowRedirects = false
                useCaches = false
                if (payload != null) {
                    doOutput = true
                    setRequestProperty("Content-Type", mediaType)
                    setFixedLengthStreamingMode(payload.size)
                }
            }
            if (payload != null) connection.outputStream.use { it.write(payload) }
            val code = connection.responseCode
            val stream = if (code == 200) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { reader ->
                buildString {
                    val buf = CharArray(2048)
                    while (true) {
                        val n = reader.read(buf)
                        if (n < 0) break
                        if (length + n > 32768) throw JSONException("response too large")
                        append(buf, 0, n)
                    }
                }
            }.orEmpty()
            HttpReply(code, body, connection.getHeaderField("Retry-After"))
        } finally {
            connection.disconnect()
        }
    }
}

private fun boundedPayload(json: JSONObject): ByteArray {
    val turns = json.getJSONArray("history")
    var bytes = json.toString().toByteArray()
    while (bytes.size > 32 * 1024 && turns.length() >= 2) {
        turns.remove(0); turns.remove(0)
        bytes = json.toString().toByteArray()
    }
    return bytes
}

internal class BackendStylistRepository(private val http: StylistHttpClient) : AiRepository by OfflineAiRepository {
    override suspend fun reply(request: AiRequest.Stylist): StylistReply = try {
        val turns = JSONArray()
        for (exchange in request.history.takeLast(4)) {
            fun turn(role: String, text: String) {
                val end = text.offsetByCodePoints(0, minOf(1500, text.codePointCount(0, text.length)))
                turns.put(JSONObject().put("role", role).put("text", text.substring(0, end)))
            }
            turn("user", exchange.question)
            turn("assistant", exchange.answer)
        }
        val json = JSONObject().put("message", request.prompt).put("history", turns)
        request.contextJson?.let {
            val flat = JSONObject(it)
            json.put("state",flat.remove("state"))
            json.put("context",flat)
        }
        request.photoRef?.let { json.put("photo_ref",it) }
        val payload = boundedPayload(json)
        val response = request.image?.let { http.postPhoto(payload, it) } ?: http.post(payload)
        if (response.status == 200) {
            parseAnswer(JSONObject(response.body))
        } else {
            val detail = try { JSONObject(response.body).optString("detail") } catch (_: JSONException) { "" }
            StylistReply.Failure(when (response.status) {
            408, 504 -> AiStatus.Timeout
            429 -> if (detail == "provider_quota_exceeded") AiStatus.Quota else AiStatus.RateLimit
            403 -> AiStatus.PermissionDenied
            413, 415, 422 -> if (request.image != null) AiStatus.PhotoError else AiStatus.ServerError
            426 -> AiStatus.Incompatible
            503 -> when (detail) {
                "stylist_not_configured" -> AiStatus.NotConfigured
                "photo_model_unavailable" -> AiStatus.PhotoModelUnavailable
                else -> AiStatus.Temporary
            }
            502 -> if (detail == "provider_unavailable") AiStatus.Temporary else AiStatus.ServerError
            else -> AiStatus.ServerError
            }, retryDelayMillis(response.retryAfter))
        }
    } catch (_: SocketTimeoutException) { StylistReply.Failure(AiStatus.Timeout) }
      catch (_: IOException) { StylistReply.Failure(AiStatus.ConnectionError) }
      catch (_: SecurityException) { StylistReply.Failure(AiStatus.PermissionDenied) }
      catch (_: JSONException) { StylistReply.Failure(AiStatus.ServerError) }

    private fun parseAnswer(json: JSONObject): StylistReply {
        val kind = json.opt("kind")
        if (kind !in setOf("recommendation", "consultation", "clarification", "no_match"))
            return StylistReply.Failure(AiStatus.Incompatible)
        val text = json.opt("reply") as? String
        if (text.isNullOrBlank()) return StylistReply.Failure(AiStatus.ServerError)
        val context = json.getJSONObject("context")
        json.optJSONObject("state")?.let {
            if (it.optInt("version") != 2) throw JSONException("unknown state version")
            context.put("state",it)
        }
        val last = context.getJSONArray("last")
        if (!context.has("budget") || (!context.isNull("budget") &&
                (context.opt("budget") !is Int || context.getInt("budget") < 0))) throw JSONException("invalid budget")
        val outfits = json.getJSONArray("outfits")
        if (kind != "recommendation") {
            if (outfits.length() != 0) throw JSONException("unexpected outfits")
            return StylistReply.Answer(text.trim().replace(Regex("\\bKZT\\b", RegexOption.IGNORE_CASE), "₸"), context.toString())
        }
        val snapshots = readOutfits(outfits)
        val limits = context.optJSONObject("category_limits")
        snapshots.forEachIndexed { index, snapshot ->
            if (!context.isNull("budget_min") && snapshot.total < context.getInt("budget_min"))
                throw JSONException("below budget range")
            snapshot.items.forEachIndexed { position, item ->
                val product = com.fitroom.ai.data.repository.LocalProductRepository.byId[item.id]
                    ?: throw JSONException("unknown product")
                if (item.price != product.priceKzt || item.name != product.name) throw JSONException("invalid item")
                val category = product.category.name
                val keys = if (category in setOf("shirts", "sweatshirts")) listOf(category, "tops") else listOf(category)
                if (limits != null && keys.any { limits.has(it) && item.price > limits.getInt(it) })
                    throw JSONException("over category budget")
                if (index == 0 && (last.length() != snapshot.items.size || last.opt(position) != item.id))
                    throw JSONException("invalid last outfit")
            }
            val expected = if (context.isNull("budget")) null else context.getInt("budget") - snapshot.total
            if (snapshot.remaining != expected || expected != null && expected < 0) throw JSONException("invalid budget")
        }
        val blocks = snapshots.map { it.transcript() }
        val introduction = json.optString("introduction").trim()
        val paragraphs = listOf(introduction).filter { it.isNotEmpty() } + blocks
        return StylistReply.Answer(paragraphs.joinToString("\n\n"), context.toString(), outfits.toString())
    }
}
