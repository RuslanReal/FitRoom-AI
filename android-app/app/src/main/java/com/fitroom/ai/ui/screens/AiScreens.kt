package com.fitroom.ai.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import android.os.Build
import android.content.pm.PackageManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.*
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.ai.*
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*
import kotlinx.coroutines.launch
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.compose.runtime.saveable.rememberSaveable

@Composable
internal fun AiPage(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding().imePadding()
        .verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp), content = content)
}

@Composable
private fun Heading(title: Int, back: () -> Unit, size: Int = 23) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        BackButton(back)
        ShopText(stringResource(title), size, true)
    }
}

@Composable
private fun pickPhoto(session: AiSession): () -> Unit {
    val launcher = rememberLauncherForActivityResult(PickVisualMedia(), session::picked)
    return { launcher.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) }
}

@Composable
private fun PhotoZone(session: TryOnWorkflow, pick: () -> Unit) {
    val photo = session.photo
    val shape = RoundedCornerShape(16.dp)
    Column(Modifier.fillMaxWidth().clip(shape).background(SurfaceSubtle)
        .border(1.dp, Color(0xFFE0E0E0), shape)
        .then(if (photo !is PhotoState.Selected) Modifier.clickable(role = Role.Button, onClick = pick) else Modifier)
        .heightIn(min = 235.dp).padding(12.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center) {
        when (photo) {
            is PhotoState.Selected -> {
                Image(photo.preview.asImageBitmap(), stringResource(R.string.ai_before), Modifier.fillMaxWidth().height(172.dp), contentScale = ContentScale.Fit)
                Row {
                    TextButton(pick) { ShopText(stringResource(R.string.ai_replace), 13, color = Primary) }
                    TextButton(session::clearPhoto) { ShopText(stringResource(R.string.ai_remove), 13, color = Primary) }
                }
            }
            PhotoState.Reading -> ShopText(stringResource(R.string.ai_reading), 14)
            else -> {
                Box(Modifier.size(72.dp).background(Color.White, RoundedCornerShape(18.dp)), contentAlignment = Alignment.Center) {
                    ShopText("＋", 34, color = Accent)
                }
                Gap(12)
                ShopText(stringResource(R.string.ai_add_photo), 15, true)
                Gap(12)
                ShopText(stringResource(if (photo == PhotoState.Error) R.string.ai_error else R.string.ai_photo_tips), 12, color = TextSecondary)
                Gap(9)
                ShopText(stringResource(R.string.ai_formats), 12, color = TextSecondary)
            }
        }
    }
}

@Composable
internal fun TryOnScreen(session: TryOnWorkflow, choose: () -> Unit, result: () -> Unit, back: () -> Unit, history: (() -> Unit)? = null) {
    val picker = rememberLauncherForActivityResult(PickVisualMedia(), session::picked)
    val pick = { picker.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) }
    var confirm by remember { mutableStateOf(false) }
    var denied by remember { mutableStateOf(false) }
    val permission = "android.permission.ACCESS_LOCAL_NETWORK"
    val context = LocalContext.current
    val permissionRequest = rememberLauncherForActivityResult(RequestPermission()) {
        denied = !it
        if (it) session.startConfirmed()
    }
    if (confirm) AlertDialog(onDismissRequest = { confirm = false }, title = { ShopText("Платная AI-примерка",18,true) },
        text = {
            Column {
                ShopText("Отправить фото и выбранный товар для одной платной генерации?",14)
                (session.photo as? PhotoState.Selected)?.preview?.let {
                    val format = FittingGeometry.nearest(it.width,it.height)
                    ShopText("Формат результата: ${format.ratio}",14)
                    if (format.needsWarning(it.width,it.height))
                        ShopText("Формат заметно отличается от снимка. Модель может изменить границы кадра. Можно вернуться и выбрать другое фото.",14)
                }
            }
        },
        confirmButton = { TextButton({ confirm = false
            if (Build.VERSION.SDK_INT >= 37 && context.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED)
                permissionRequest.launch(permission) else session.startConfirmed()
        }) { ShopText("Запустить один раз",14,true) } },
        dismissButton = { TextButton({ confirm = false }) { ShopText("Назад",14) } })
    AiPage {
        Heading(R.string.ai_try, back)
        history?.let { TextButton(it) { ShopText("Мои примерки",14) } }
        if (session.fit != null) {
            ActiveFitting(session, result)
            return@AiPage
        }
        Gap(8)
        ShopText(stringResource(R.string.ai_try_hint), 13, color = TextSecondary)
        Gap(30)
        ShopText(stringResource(R.string.ai_step_photo), 16, true)
        Gap(13)
        PhotoZone(session, pick)
        Gap(28)
        ShopText(stringResource(R.string.ai_step_product), 16, true)
        Gap(14)
        val product = session.product
        Row(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(14.dp))
            .border(1.dp, Color(0xFFE0E0E0), RoundedCornerShape(14.dp)).heightIn(min = 132.dp).padding(12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            if (product != null) {
                Image(painterResource(product.photo), null, Modifier.size(108.dp).clip(RoundedCornerShape(10.dp)), contentScale = ContentScale.Crop)
                Spacer(Modifier.width(12.dp))
            }
            Column(Modifier.weight(1f)) {
                if (product != null) {
                    ShopText(product.name, 15, true)
                    Gap(8)
                    Price(product, 16)
                    Gap(8)
                }
                FilledTonalButton(choose, Modifier.fillMaxWidth(), shape = RoundedCornerShape(9.dp),
                    colors = ButtonDefaults.filledTonalButtonColors(containerColor = Secondary)) {
                    ShopText(stringResource(if (product == null) R.string.ai_choose else R.string.ai_change), 12, true, Primary)
                }
            }
        }
        Gap(30)
        ShopText(stringResource(R.string.ai_step_start), 16, true)
        Gap(12)
        ShopText("После подтверждения фотография будет отправлена на сервер примерочной.", 12, color = TextSecondary)
        Gap(30)
        Button(onClick = { if (session.readyToConfirm()) confirm = true }, enabled = !session.busy && session.photo != PhotoState.Reading,
            modifier = Modifier.fillMaxWidth().heightIn(min = 58.dp), shape = RoundedCornerShape(12.dp),
            colors = ButtonDefaults.buttonColors(containerColor = Accent)) {
            ShopText(stringResource(R.string.ai_start), 16, true, Color.White)
        }
        if (session.busy) CircularProgressIndicator()
        if (session.message.isNotEmpty()) ShopText(session.message, 14, color = Primary)
        if (denied) ShopText(stringResource(R.string.ai_lan_denied),14)
        Gap(20)
        ShopText("Используйте свою фотографию или получите разрешение на её обработку.", 11, color = TextSecondary)
    }
}

@Composable
private fun AiFeedback(status: AiStatus) {
    val text = when (status) {
        AiStatus.NeedPhoto -> R.string.ai_photo_required
        AiStatus.NeedProduct -> R.string.ai_product_required
        AiStatus.PhotoError -> R.string.ai_chat_photo_error
        AiStatus.PhotoModelUnavailable -> R.string.ai_photo_model_unavailable
        AiStatus.NeedPrompt -> R.string.ai_need_prompt
        AiStatus.Unavailable -> R.string.ai_offline
        AiStatus.Loading -> R.string.ai_chat_loading
        AiStatus.ConnectionError -> R.string.ai_connection_error
        AiStatus.Timeout -> R.string.ai_timeout
        AiStatus.Quota -> R.string.ai_quota
        AiStatus.RateLimit -> R.string.ai_rate_limit
        AiStatus.ServerError -> R.string.ai_server_error
        AiStatus.NotConfigured -> R.string.ai_not_configured
        AiStatus.Incompatible -> R.string.ai_incompatible
        AiStatus.Interrupted -> R.string.ai_interrupted
        AiStatus.Temporary -> R.string.ai_temporary
        AiStatus.PermissionDenied -> R.string.ai_lan_denied
        AiStatus.TooLong -> R.string.ai_too_long
        else -> return
    }
    Gap(8)
    ShopText(stringResource(text), 14, color = Primary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
}

@Composable
internal fun FittingPhoto(file: java.io.File?, label: String, height: Int, revision: Boolean = false, expected: String? = null) {
    val image by produceState<android.graphics.Bitmap?>(null, file, revision, expected) {
        value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            com.fitroom.ai.ai.history.decodeFittingImage(file, if (height <= 160) 250 else 1600, expected)
        }
    }
    image?.let { Image(it.asImageBitmap(), label, Modifier.fillMaxWidth().height(height.dp)
        .clip(RoundedCornerShape(14.dp)).background(SurfaceSubtle), contentScale = ContentScale.Fit) }
        ?: ShopText("Изображение недоступно", 13)
}

@Composable
private fun ActiveFitting(session: TryOnWorkflow, result: () -> Unit) {
    val fit = session.fit ?: return
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val scope = rememberCoroutineScope()
    var refresh by remember { mutableIntStateOf(0) }
    var forget by remember { mutableStateOf(false) }
    if (forget) AlertDialog(onDismissRequest = { forget = false },
        title = { ShopText("Начать другую примерку?",17,true) },
        text = { ShopText("Исход предыдущего запроса не подтверждён. Он может продолжаться на сервере. Приложение перестанет отслеживать его.",14) },
        confirmButton = { TextButton({ forget = false; session.newFitting() }) { ShopText("Перейти к выбору",14) } },
        dismissButton = { TextButton({ forget = false }) { ShopText("Оставить запрос",14) } })
    LaunchedEffect(fit.id, lifecycle, refresh) { lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { session.monitor() } }
    Gap(16)
    FittingPhoto(session.store.file(fit.id,false), "Исходная фотография", 180, false)
    Gap(12)
    session.product?.let { Row(verticalAlignment = Alignment.CenterVertically) {
        Image(painterResource(it.photo), null, Modifier.size(68.dp))
        Column { ShopText(it.name,16,true); Price(it,14) }
    } }
    val waiting = fit.stage in listOf(FitStage.Uploading,FitStage.Queued,FitStage.Processing)
    Gap(20)
    if (waiting || session.busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    ShopText(when (fit.stage) {
        FitStage.Uploading -> "Отправка запроса"
        FitStage.Queued -> "Примерка в очереди"
        FitStage.Processing -> "Создаём визуализацию"
        FitStage.Completed -> "Примерка готова"
        FitStage.Uncertain -> "Исход платного запроса неизвестен"
        FitStage.Disconnected -> "Связь с сервером потеряна"
        FitStage.LimitReached -> "Достигнут лимит генераций"
        else -> "Примерка не выполнена"
    },16,true)
    if (waiting) ShopText("Можно покинуть экран и вернуться позднее.",13)
    if (fit.warning) ShopText("Использовано не менее 80% одного из локальных лимитов.",13)
    if (fit.error.isNotEmpty()) ShopText(fitMessage(fit.error),14)
    if (fit.stage == FitStage.Completed) ShopAction("Посмотреть результат", result)
    if (fit.stage in listOf(FitStage.Disconnected,FitStage.Uncertain))
        TextButton({ scope.launch { session.check(); refresh++ } }, enabled = !session.busy) { ShopText("Проверить статус",14) }
    if (!waiting) TextButton({
        if (fit.stage in listOf(FitStage.Uncertain,FitStage.Disconnected)) forget = true else session.newFitting()
    }, enabled = !session.busy) { ShopText("Начать новую примерку",14) }
}

@Composable
internal fun TryOnResultScreen(session: TryOnWorkflow, openProduct: (String) -> Unit, back: () -> Unit, history: (() -> Unit)? = null) = AiPage {
    Heading(R.string.ai_result, back, 21)
    val fit = session.fit ?: return@AiPage
    val scope = rememberCoroutineScope()
    history?.let { TextButton(it) { ShopText("Мои примерки",14) } }
    FittingComparison(fit.id.toString(), { session.store.file(fit.id,it) },fit.geometry.ratio,session.busy)
    if (session.store.file(fit.id,true).isFile) ExportResult(session.store.file(fit.id,true),fit.id.toString(),fit.geometry.ratio)
    if (session.busy) CircularProgressIndicator()
    if (fit.error.isNotEmpty()) ShopText(fitMessage(fit.error),13)
    if (!session.store.file(fit.id,true).isFile && fit.error != "result_expired")
        TextButton({ scope.launch { session.download() } }, enabled = !session.busy) { ShopText("Загрузить результат повторно",14) }
    Gap(24)
    ShopText(stringResource(R.string.ai_selected), 12, color = TextSecondary)
    session.product?.let { Row { ShopText(it.name, 16, true, modifier = Modifier.weight(1f)); Price(it, 16) } }
    Gap(24)
    ShopAction("Открыть карточку товара", { openProduct(fit.product) })
    TextButton({ session.newFitting(); back() }, enabled = !session.busy) { ShopText("Начать новую примерку",14) }
}

@Composable
internal fun FittingComparison(id: String, file: (Boolean) -> java.io.File?, ratio: String, revision: Boolean = false) {
    var after by rememberSaveable(id) { mutableStateOf(true) }
    Gap(16)
    ShopText("AI-визуализация. Реальная посадка одежды может отличаться", 14, true, Primary)
    Gap(24)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf(R.string.ai_before, R.string.ai_after).forEach { label ->
            Box(Modifier.weight(1f).height(40.dp).background(if (after == (label == R.string.ai_after)) Secondary else SurfaceSubtle,
                RoundedCornerShape(10.dp)).clickable { after = label == R.string.ai_after }, contentAlignment = Alignment.Center) {
                ShopText(stringResource(label), 14, color = if (label == R.string.ai_before) Primary else TextSecondary)
            }
        }
    }
    Gap(16)
    FittingPhoto(file(after),stringResource(if (after) R.string.ai_after else R.string.ai_before),394, revision, if (after) ratio else null)
}

@Composable
internal fun AiStylistScreen(session: AiSession, looks: () -> Unit, back: () -> Unit, history: () -> Unit = {},
                            openProduct: (String) -> Unit = {}) {
    if (!session.chats.ready) {
        AiPage {
            BackButton(back)
            if (session.chats.storageFailed) ShopText("Не удалось открыть или сохранить историю. Проверьте свободное место и перезапустите приложение.", 14)
            else CircularProgressIndicator()
        }
        return
    }
    val context = LocalContext.current
    val permission = "android.permission.ACCESS_LOCAL_NETWORK"
    val lanPermission = rememberLauncherForActivityResult(RequestPermission()) {
        if (it) session.ask() else session.permissionDenied()
    }
    val focus = LocalFocusManager.current
    val pick = pickPhoto(session)
    val active = session.chats.active
    val scroll = remember(active?.id) { ScrollState(active?.scroll ?: 0) }
    DisposableEffect(scroll) { onDispose { session.history.scroll(active?.id, scroll.value) } }
    LaunchedEffect(scroll) {
        snapshotFlow { if (scroll.isScrollInProgress) null else scroll.value }
            .collect { it?.let { offset -> session.history.scroll(active?.id, offset) } }
    }
    var submission by remember(active?.id) { mutableIntStateOf(0) }
    LaunchedEffect(submission, scroll.maxValue) {
        if (submission > 0 && scroll.maxValue != Int.MAX_VALUE) scroll.animateScrollTo(scroll.maxValue)
    }
    Scaffold(
        modifier = Modifier.fillMaxSize().background(Background)
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal)),
        containerColor = Background,
        contentWindowInsets = WindowInsets(0),
        topBar = {
            Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    BackButton(back)
                    Box(Modifier.size(42.dp).background(Accent, RoundedCornerShape(21.dp)), contentAlignment = Alignment.Center) {
                        ShopText("✦", 22, true, Color.White)
                    }
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        ShopText(stringResource(R.string.profile_stylist), 19, true)
                        ShopText(stringResource(R.string.ai_assistant), 12, color = TextSecondary)
                    }
                    IconButton(history, Modifier.semantics { contentDescription = "История чатов" }) { ShopText("☷", 23) }
                    IconButton(session.history::newChat, Modifier.semantics { contentDescription = "Новый чат" }) { ShopText("+", 23) }
                }
                Gap(12)
                HorizontalDivider(color = Secondary)
            }
        },
        bottomBar = {
            Column {
                when (val photo = session.photo) {
                    is PhotoState.Selected -> Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Image(photo.preview.asImageBitmap(), "Прикреплённая фотография", Modifier.size(64.dp))
                        Column(Modifier.weight(1f)) {
                            ShopText("При отправке фото будет передано Gemini.", 12, color = TextSecondary)
                            TextButton(session::clearPhoto) { ShopText("Удалить фото", 13) }
                        }
                    }
                    PhotoState.Reading -> ShopText("Подготовка изображения…", 13)
                    PhotoState.Error -> TextButton(session::clearPhoto) {
                        ShopText("Не удалось прочитать фото. Нужен JPEG, PNG или WebP. Убрать", 13)
                    }
                    PhotoState.Empty -> Unit
                }
                AiMessageBar(session, pick, focus) {
                if (!session.sending && session.canAsk) {
                    submission++
                    if (session.requiresLanPermission && Build.VERSION.SDK_INT >= 37 &&
                        context.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED)
                        lanPermission.launch(permission)
                    else session.ask()
                }
                }
            }
        }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(scroll)
            .padding(horizontal = 20.dp, vertical = 20.dp)) {
                Column(Modifier.widthIn(max = 335.dp).background(Secondary, RoundedCornerShape(14.dp)).padding(16.dp)) {
                    ShopText(stringResource(R.string.ai_hello), 15, true)
                    Gap(8)
                    ShopText(stringResource(R.string.ai_intro), 13)
                }
                Gap(20)
                ShopText(stringResource(R.string.ai_examples), 13, color = TextSecondary)
                Gap(16)
            listOf(R.string.ai_everyday, R.string.ai_interview, R.string.ai_by_photo).forEach { id ->
                val text = stringResource(id)
                Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(11.dp)).background(Color.White)
                    .border(1.dp, Color(0xFFE0E0E0), RoundedCornerShape(11.dp))
                    .clickable { session.prompt = text; if (id == R.string.ai_by_photo) pick() }
                    .heightIn(min = 38.dp).padding(horizontal = 14.dp), contentAlignment = Alignment.CenterStart) {
                    ShopText(text, 13)
                }
                Gap(7)
            }
            Gap(24)
            active?.turns?.forEach { turn ->
                if (turn.role == "user") {
                    turn.photoName?.let { name ->
                        val preview by produceState<android.graphics.Bitmap?>(null, name, turn.status) {
                            value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                                session.history.photoFile(name)?.let {
                                    android.graphics.BitmapFactory.decodeFile(it.path,
                                        android.graphics.BitmapFactory.Options().apply { inSampleSize = 4 })
                                }
                            }
                        }
                        preview?.let { Image(it.asImageBitmap(), "Фото в сообщении",
                            Modifier.align(Alignment.End).height(140.dp).widthIn(max = 260.dp)) }
                            ?: ShopText(if (turn.status == AiStatus.Loading) "Обработка изображения…" else "Фото недоступно", 13)
                    }
                    ShopText(turn.text, 13, color = Color.White, modifier = Modifier.align(Alignment.End)
                        .widthIn(max = 301.dp).background(Primary, RoundedCornerShape(13.dp)).padding(14.dp))
                    Gap(8)
                } else {
                    StylistAnswer(turn.text, turn.outfitsJson, openProduct)
                    Gap(12)
                }
            }
            AiFeedback(session.status)
            if (session.retryable) TextButton(onClick = session::retry, enabled = !session.coolingDown) {
                ShopText(stringResource(R.string.ai_chat_retry), 13, color = Primary)
            }
            if (session.status == AiStatus.Unavailable) TextButton(looks) {
                ShopText(stringResource(R.string.ai_view_looks), 13, true, Accent)
            }
            if (session.sending && active?.turns?.lastOrNull()?.photoName != null)
                ShopText("Стилист анализирует фотографию…", 13)
            Gap(16)
            ShopText(stringResource(R.string.ai_advice_note), 11, color = TextSecondary)
        }
    }
}

@Composable
private fun AiMessageBar(session: AiSession, pick: () -> Unit, focus: androidx.compose.ui.focus.FocusManager,
                         send: () -> Unit) {
    Row(Modifier.fillMaxWidth().background(Background)
        .windowInsetsPadding(WindowInsets.safeDrawing.union(WindowInsets.ime).only(WindowInsetsSides.Bottom))
        .padding(horizontal = 20.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        val photoLabel = stringResource(R.string.ai_add_photo)
        Box(Modifier.size(49.dp).clip(RoundedCornerShape(12.dp)).background(SurfaceSubtle)
            .clickable(role = Role.Button, onClick = pick).semantics { contentDescription = photoLabel },
            contentAlignment = Alignment.Center) { ShopText("+", 25) }
        val hint = stringResource(R.string.ai_prompt)
        BasicTextField(session.prompt, { session.prompt = it }, Modifier.weight(1f)
            .semantics { contentDescription = hint }, maxLines = 3, textStyle = shopStyle(13),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { focus.clearFocus(); send() }),
            decorationBox = { input ->
                Box(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(12.dp))
                    .heightIn(min = 49.dp).padding(12.dp), contentAlignment = Alignment.CenterStart) {
                    if (session.prompt.isEmpty()) ShopText(hint, 13, color = TextSecondary)
                    input()
                }
            })
        val sendLabel = stringResource(R.string.ai_send)
        Box(Modifier.size(48.dp).clip(RoundedCornerShape(12.dp)).background(Primary)
            .clickable(enabled = !session.sending && !session.coolingDown && session.canAsk, role = Role.Button) { focus.clearFocus(); send() }
            .semantics { contentDescription = sendLabel }, contentAlignment = Alignment.Center) {
            ShopText("➤", 20, color = Color.White)
        }
    }
}

@Composable
internal fun RecommendationsScreen(back: () -> Unit) = AiPage {
    Heading(R.string.ai_looks, back, 21)
    Gap(32)
    ShopText(stringResource(R.string.ai_offline), 16, true, Accent, Modifier.fillMaxWidth()
        .background(Secondary, RoundedCornerShape(14.dp)).padding(16.dp))
    Gap(24)
    ShopText(stringResource(R.string.ai_outfits), 17, true)
    Gap(16)
    ShopText(stringResource(R.string.ai_no_looks), 13, color = TextSecondary)
}
