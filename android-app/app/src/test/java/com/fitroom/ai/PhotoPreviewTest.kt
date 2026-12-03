package com.fitroom.ai

import android.graphics.Bitmap
import android.net.Uri
import com.fitroom.ai.ai.readPreview
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [27])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PhotoPreviewTest {
    @Test fun boundedPngDecodeAndInvalidInputs() = runBlocking {
        val resolver = RuntimeEnvironment.getApplication().contentResolver
        val uri = Uri.parse("content://photos/test")
        val bytes = ByteArrayOutputStream().apply {
            Bitmap.createBitmap(2048, 1024, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, this)
        }.toByteArray()
        shadowOf(resolver).registerInputStreamSupplier(uri) { bytes.inputStream() }
        val bitmap = readPreview(resolver, uri)!!
        assertTrue(bitmap.width <= 768)
        assertEquals(bitmap.width, bitmap.height * 2)
        shadowOf(resolver).registerInputStreamSupplier(uri) { byteArrayOf(1, 2, 3).inputStream() }
        assertNull(readPreview(resolver, uri))
        assertNull(readPreview(resolver, Uri.parse("https://invalid.example/photo")))
    }
}
