package com.fitroom.ai.ai

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal suspend fun readPreview(resolver: ContentResolver, uri: Uri, maxEdge: Int = 768): Bitmap? = withContext(Dispatchers.IO) {
    if (uri.scheme != ContentResolver.SCHEME_CONTENT) return@withContext null
    if (Build.VERSION.SDK_INT >= 28) {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(resolver, uri)) { decoder, info, _ ->
            require(info.mimeType in setOf("image/jpeg", "image/png", "image/webp") && !info.isAnimated)
            val (w, h) = info.size.let { it.width to it.height }
            require(w > 0 && h > 0 && w.toLong() * h <= 200_000_000)
            val edge = maxOf(w, h)
            if (edge > maxEdge) decoder.setTargetSize((w.toLong() * maxEdge / edge).toInt().coerceAtLeast(1),
                (h.toLong() * maxEdge / edge).toInt().coerceAtLeast(1))
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        }
    } else {
        val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
        if (opts.outMimeType !in setOf("image/jpeg", "image/png", "image/webp") || opts.outWidth <= 0 || opts.outHeight <= 0 ||
            opts.outWidth.toLong() * opts.outHeight > 200_000_000) return@withContext null
        var sample = 1
        while (maxOf(opts.outWidth, opts.outHeight).toLong() > maxEdge.toLong() * sample) sample *= 2
        opts.inJustDecodeBounds = false
        opts.inSampleSize = sample
        val orientation = resolver.openInputStream(uri)?.use {
            ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        }
        val image = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) } ?: return@withContext null
        val matrix = Matrix().apply {
            when (orientation) {
                ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> setScale(-1f, 1f)
                ExifInterface.ORIENTATION_FLIP_VERTICAL -> setScale(1f, -1f)
                ExifInterface.ORIENTATION_ROTATE_180 -> setRotate(180f)
                ExifInterface.ORIENTATION_ROTATE_90 -> setRotate(90f)
                ExifInterface.ORIENTATION_ROTATE_270 -> setRotate(270f)
                ExifInterface.ORIENTATION_TRANSPOSE -> { setRotate(90f); postScale(-1f, 1f) }
                ExifInterface.ORIENTATION_TRANSVERSE -> { setRotate(-90f); postScale(-1f, 1f) }
            }
        }
        if (matrix.isIdentity) image else Bitmap.createBitmap(image, 0, 0, image.width, image.height, matrix, true)
    }
}

internal suspend fun encodePhoto(bitmap: Bitmap): ByteArray = withContext(Dispatchers.Default) {
    for (quality in listOf(88, 75, 60)) {
        val out = java.io.ByteArrayOutputStream()
        require(bitmap.compress(Bitmap.CompressFormat.JPEG, quality, out))
        if (out.size() in 1..2097152) return@withContext out.toByteArray()
    }
    error("photo too large")
}
