package com.fitroom.ai.ai

import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.Proxy
import java.util.UUID
import java.util.concurrent.TimeUnit
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.MediaType.Companion.toMediaType
import okio.BufferedSink
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal data class FittingReply(val status: Int, val bytes: ByteArray)
internal fun interface FittingTransport {
    suspend fun exchange(path: String, contentType: String?, body: ByteArray?, maxBytes: Int): FittingReply
}

internal class FittingLanTransport(private val host: String) : FittingTransport {
    private val client = OkHttpClient.Builder().proxy(Proxy.NO_PROXY)
        .retryOnConnectionFailure(false).followRedirects(false).followSslRedirects(false)
        .connectTimeout(5,TimeUnit.SECONDS).callTimeout(25,TimeUnit.SECONDS).build()

    override suspend fun exchange(path: String, contentType: String?, body: ByteArray?, maxBytes: Int) =
        withContext(Dispatchers.IO) {
            val request = Request.Builder().url("http://$host:8000$path")
            if (body != null) request.post(object : RequestBody() {
                override fun contentType() = requireNotNull(contentType).toMediaType()
                override fun contentLength() = body.size.toLong()
                override fun isOneShot() = true
                override fun writeTo(sink: BufferedSink) {
                    val start = android.os.SystemClock.elapsedRealtime()
                    sink.write(body)
                    sink.flush()
                    android.util.Log.i("FitRoomTryOn","upload_body_ms=${android.os.SystemClock.elapsedRealtime()-start}")
                }
            })
            client.newCall(request.build()).execute().use { response ->
                val status = response.code
                val limit = if (status in 200..299) maxBytes else 8192
                if ((response.body?.contentLength() ?: 0) > limit) throw IOException("response size")
                val stream = response.body?.byteStream()
                val bytes = ByteArrayOutputStream()
                stream?.use {
                    val buffer = ByteArray(8192)
                    while (true) {
                        val n = it.read(buffer)
                        if (n < 0) break
                        if (bytes.size() + n > limit) throw IOException("response size")
                        bytes.write(buffer, 0, n)
                    }
                }
                FittingReply(status, bytes.toByteArray())
            }
        }
}

internal class FitError(val code: String) : IOException(code)
internal data class RemoteFitting(val state: String, val error: String, val warning: Boolean)

internal class BackendTryOnRepository(private val transport: FittingTransport) {
    private val path = "/api/ai/tryon"

    suspend fun checkCompatibility() {
        val reply = transport.exchange("/health", null, null, 8192)
        val health = JSONObject(checked(reply).decodeToString())
        if (health.opt("api_contract") != 2 || health.optString("status") != "ok" ||
            health.optString("build") != "fitroom-backend-13.1" || health.optInt("tryon_geometry") != 1) throw FitError("incompatible")
    }

    suspend fun submit(id: UUID, product: String, photo: ByteArray, geometry: FittingGeometry): RemoteFitting {
        require(product.matches(Regex("[a-z][a-z0-9_]*")) && photo.size in 1..2097152)
        val boundary = "FitRoom-${UUID.randomUUID()}"
        val body = ByteArrayOutputStream().apply {
            fun line(text: String) = write("$text\r\n".toByteArray())
            for ((name, value) in listOf("request_id" to id.toString(), "product_id" to product,"aspect_ratio" to geometry.ratio)) {
                line("--$boundary"); line("Content-Disposition: form-data; name=\"$name\""); line(""); line(value)
            }
            line("--$boundary"); line("Content-Disposition: form-data; name=\"photo\"; filename=\"photo.jpg\"")
            line("Content-Type: image/jpeg"); line(""); write(photo); line(""); line("--$boundary--")
        }.toByteArray()
        return parse(id, transport.exchange(path, "multipart/form-data; boundary=$boundary", body, 8192))
    }

    suspend fun status(id: UUID) = parse(id, transport.exchange("$path/$id", null, null, 8192))
    suspend fun image(id: UUID) = checked(transport.exchange("$path/$id/image", null, null, 2097152))

    private fun checked(reply: FittingReply): ByteArray {
        if (reply.status in listOf(200, 202)) return reply.bytes
        val detail = runCatching { JSONObject(reply.bytes.decodeToString()).getString("detail") }.getOrNull()
        throw FitError(detail ?: "http_${reply.status}")
    }

    private fun parse(id: UUID, reply: FittingReply): RemoteFitting {
        val json = JSONObject(checked(reply).decodeToString())
        if (json.optString("request_id") != id.toString()) throw IOException("unverified job")
        return RemoteFitting(json.getString("state"), json.optString("error"), json.optBoolean("warning_80_percent"))
    }
}
