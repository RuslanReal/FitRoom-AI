package com.fitroom.ai.ai.history

import android.graphics.BitmapFactory
import com.fitroom.ai.ai.FitStage
import com.fitroom.ai.ai.Fitting
import com.fitroom.ai.ai.FittingStore
import com.fitroom.ai.ai.FittingGeometry
import com.fitroom.ai.data.repository.LocalProductRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.UUID

internal typealias SavedFitting = ChatDatabase.SavedFitting

internal class FittingHistory(db: ChatDatabase, private val dir: File) {
    private val dao = db.fittings()
    private val lock = Mutex()
    val entries = dao.observeAll()
    fun entry(id: String) = dao.observe(id)

    private fun name(id: UUID, after: Boolean) = "$id-${if (after) "after" else "before"}.jpg"
    fun file(row: SavedFitting, after: Boolean): File? {
        val id = runCatching { UUID.fromString(row.requestId) }.getOrNull() ?: return null
        val expected = name(id, after)
        return if ((if (after) row.afterFile else row.beforeFile) == expected) File(dir,expected) else null
    }
    private fun ignored(id: UUID) = File(dir,"$id.removed")

    suspend fun recover(store: FittingStore, active: Fitting?) = withContext(Dispatchers.IO) {
        lock.withLock {
            val used = dao.all().flatMap { listOf(it.beforeFile,it.afterFile) }.toSet()
            dir.listFiles()?.filter { ownedName.matches(it.name) && it.name !in used && it.name != active?.id?.let(::ignored)?.name }
                ?.forEach { it.delete() }
            if (active != null) archive(store, active)
        }
    }
    suspend fun save(store: FittingStore, fit: Fitting) = withContext(Dispatchers.IO) {
        lock.withLock { archive(store,fit) }
    }
    private fun archive(store: FittingStore, fit: Fitting) {
        if (fit.stage != FitStage.Completed || ignored(fit.id).exists() || dao.find(fit.id.toString()) != null) return
        val before = store.file(fit.id,false)
        val after = store.file(fit.id,true)
        if (!after.isFile) return // Result not yet downloaded.
        val catalog = LocalProductRepository.byId[fit.product]
        val row = SavedFitting().also {
            it.requestId = fit.id.toString(); it.productId = fit.product
            it.ratio = fit.geometry.ratio
            it.name = fit.name ?: catalog?.name ?: fit.product
            it.price = fit.price ?: catalog?.priceKzt ?: -1
            it.created = fit.created.takeIf { time -> time > 0 } ?: before.lastModified()
            it.beforeFile = name(fit.id,false); it.afterFile = name(fit.id,true)
        }
        dir.mkdirs()
        for ((source, destination) in listOf(before to row.beforeFile, after to row.afterFile)) {
            val expected = if (source == after) row.ratio else null
            decodeFittingImage(source, 1600, expected)?.recycle() ?: throw IOException("Unreadable fitting photo")
            val target = File(dir,destination)
            target.delete() // only an unpublished file from an interrupted insert
            try { Files.createLink(target.toPath(),source.toPath()) }
            catch (_: IOException) {
                val tmp = File.createTempFile("pending-", ".tmp",dir)
                try {
                    tmp.outputStream().use { out -> source.inputStream().use { it.copyTo(out) }; out.fd.sync() }
                    Files.move(tmp.toPath(),target.toPath(),StandardCopyOption.ATOMIC_MOVE)
                } finally { tmp.delete() }
            }
        }
        dao.insert(row) // publish only after both private paths exist
    }
    suspend fun remove(row: SavedFitting, activeId: UUID?) = withContext(Dispatchers.IO) {
        lock.withLock {
            // A completed active slot may still be viewed. Do not re-import it on restart.
            if (activeId?.toString() == row.requestId) ignored(activeId).createNewFile()
            dao.delete(row.requestId)
            file(row,false)?.delete(); file(row,true)?.delete()
        }
    }
}

private val ownedName = Regex("""(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?:-(?:before|after)\.jpg|\.removed)|pending-[0-9]+\.tmp)""")

internal fun decodeFittingImage(file: File?, edge: Int, expected: String? = null): android.graphics.Bitmap? {
    if (file == null || file.length() !in 4..2097152) return null
    try {
        java.io.RandomAccessFile(file,"r").use {
            it.seek(it.length() - 2)
            if (it.readUnsignedShort() != 0xffd9) return null
        }
    } catch (_: IOException) { return null }
    val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path,opts)
    if (opts.outMimeType != "image/jpeg" || opts.outWidth !in 1..1600 || opts.outHeight !in 1..1600) return null
    if (expected != null && FittingGeometry.entries.none {
        it.ratio == expected && it.width == opts.outWidth && it.height == opts.outHeight
    }) return null
    opts.inJustDecodeBounds = false
    opts.inSampleSize = 1
    while (maxOf(opts.outWidth,opts.outHeight) / opts.inSampleSize > edge * 2) opts.inSampleSize *= 2
    return BitmapFactory.decodeFile(file.path,opts)
}
