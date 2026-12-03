package com.fitroom.ai.ui.screens

import android.content.ContentResolver
import android.content.ContentValues
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.CreateDocument
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.fitroom.ai.ai.history.*
import com.fitroom.ai.data.repository.LocalProductRepository
import com.fitroom.ai.ui.components.*
import kotlinx.coroutines.*
import java.io.File
import java.io.IOException
import java.text.DateFormat
import java.util.Date
import java.util.UUID

@Composable
private fun Snapshot(row: SavedFitting) {
    ShopText(row.name,16,true)
    val price = when {
        row.price < 0 -> "Цена неизвестна"
        row.currency == "KZT" -> priceLabel(row.price.toLong())
        else -> "${row.price} ${row.currency}"
    }
    ShopText(price,14)
    ShopText(DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(row.created)),12)
}

@Composable
internal fun FittingHistoryScreen(history: FittingHistory, active: () -> UUID?, back: () -> Unit,
                                  create: () -> Unit, open: (String) -> Unit, saving: Boolean = false) {
    val rows by history.entries.collectAsState(initial = null)
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var removing by remember { mutableStateOf<SavedFitting?>(null) }
    Column(Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) { BackButton(back); ShopText("Мои примерки",23,true) }
        val empty = rows?.isEmpty() == true && !saving
        if (saving) ShopText("Сохраняем результат примерки…",15)
        if (empty) ShopText("Здесь появятся сохранённые примерки",15)
        TextButton(create, enabled = !saving) { ShopText(if (empty) "Создать первую примерку" else "В примерочную",15) }
        if (rows == null) CircularProgressIndicator()
        LazyVerticalGrid(GridCells.Adaptive(150.dp),horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            items(rows.orEmpty(),key = { it.id }) { row ->
                var menu by remember { mutableStateOf(false) }
                Card(Modifier.fillMaxWidth().clickable { open(row.requestId) }) {
                    Column(Modifier.padding(10.dp)) {
                        FittingPhoto(history.file(row,true),"Результат: ${row.name}",150,expected = row.ratio)
                        Snapshot(row)
                        Box {
                            TextButton({ menu = true }) { ShopText("Действия",13) }
                            DropdownMenu(menu,{ menu = false }) {
                                DropdownMenuItem({ Text("Открыть") },{ menu = false; open(row.requestId) })
                                DropdownMenuItem({ Text("Удалить") },{ menu = false; removing = row })
                            }
                        }
                    }
                }
            }
        }
    }
    removing?.let { row ->
        AlertDialog({ removing = null }, title = { Text("Удалить примерку?") },
            text = { Text("«${row.name}» исчезнет из истории. Копия в галерее сохранится.") },
            confirmButton = { TextButton({
                removing = null
                scope.launch {
                    try { history.remove(row,active()) }
                    catch (e: CancellationException) { throw e }
                    catch (_: Exception) { Toast.makeText(context,"Не удалось удалить примерку",Toast.LENGTH_LONG).show() }
                }
            }) { Text("Удалить") } }, dismissButton = { TextButton({ removing = null }) { Text("Отмена") } })
    }
}

@Composable
internal fun SavedFittingScreen(history: FittingHistory, id: String?, back: () -> Unit, product: (String) -> Unit) = AiPage {
    BackButton(back)
    val selected = remember(id,history) { history.entry(id.orEmpty()) }
    val row = selected.collectAsState(initial = null).value
    if (row == null) {
        ShopText("Примерка недоступна",16)
        return@AiPage
    }
    Snapshot(row)
    FittingComparison(row.requestId,{ history.file(row,it) },row.ratio)
    ExportResult(history.file(row,true),row.requestId,row.ratio)
    if (LocalProductRepository.byId.containsKey(row.productId))
        ShopAction("Открыть карточку товара",{ product(row.productId) })
    else ShopText("Товар больше недоступен в каталоге",14)
}

@Composable
internal fun ExportResult(file: File?, id: String, ratio: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var writing by remember { mutableStateOf(false) }
    fun save(uri: Uri?) {
        writing = true
        scope.launch {
            val message = try {
                withContext(Dispatchers.IO) { exportImage(context.contentResolver,file,"FitRoom-$id.jpg",uri,ratio) }
                "Результат сохранён"
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { "Не удалось сохранить фото. Проверьте изображение и свободное место." }
            finally { writing = false }
            Toast.makeText(context,message,Toast.LENGTH_LONG).show()
        }
    }
    val choose = rememberLauncherForActivityResult(CreateDocument("image/jpeg")) { uri -> if (uri != null) save(uri) }
    TextButton({ if (Build.VERSION.SDK_INT >= 29) save(null) else choose.launch("FitRoom-$id.jpg") },enabled = !writing) {
        ShopText("Сохранить в галерею",15)
    }
}

internal fun exportImage(resolver: ContentResolver, file: File?, name: String, document: Uri?, ratio: String) {
    val uri = document ?: resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI,ContentValues().apply {
        put(MediaStore.MediaColumns.DISPLAY_NAME,name)
        put(MediaStore.MediaColumns.MIME_TYPE,"image/jpeg")
        put(MediaStore.MediaColumns.RELATIVE_PATH,"Pictures/FitRoom")
        put(MediaStore.MediaColumns.IS_PENDING,1)
    }) ?: throw IOException("Cannot create image")
    try {
        decodeFittingImage(file,200,ratio)?.recycle() ?: throw IOException("Invalid source")
        file!!.inputStream().use { input ->
            resolver.openOutputStream(uri,"w")?.use { input.copyTo(it) } ?: throw IOException("Cannot write image")
        }
        if (document == null && resolver.update(uri,ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING,0) },null,null) != 1)
            throw IOException("Cannot publish image")
    } catch (e: Exception) {
        runCatching { resolver.delete(uri,null,null) }
        throw e
    }
}
