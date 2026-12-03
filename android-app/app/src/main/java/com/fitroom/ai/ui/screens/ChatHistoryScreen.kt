package com.fitroom.ai.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import com.fitroom.ai.ai.AiSession
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable
internal fun ChatHistoryScreen(session: AiSession, back: () -> Unit) {
    val chats = session.chats.dialogs
    var menu by remember { mutableStateOf<String?>(null) }
    var target by rememberSaveable { mutableStateOf<String?>(null) }
    var deleting by rememberSaveable { mutableStateOf(false) }
    var title by rememberSaveable { mutableStateOf("") }
    val repo = session.history
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding().padding(horizontal = 20.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            BackButton(back)
            ShopText("История чатов", 21, true)
        }
        Gap(12)
        ShopAction("Новый чат", { repo.newChat(); back() })
        Gap(16)
        if (chats.isEmpty()) ShopText("Здесь появятся ваши диалоги со стилистом.", 14, color = TextSecondary)
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val today = LocalDate.now()
            chats.groupBy { Instant.ofEpochMilli(it.updated).atZone(ZoneId.systemDefault()).toLocalDate() }
                .forEach { (day, group) ->
                    item { ShopText(when (day) {
                        today -> "Сегодня"
                        today.minusDays(1) -> "Вчера"
                        else -> day.format(DateTimeFormatter.ofPattern("dd.MM.yyyy"))
                    }, 13, color = TextSecondary) }
                    items(group, key = { it.id }) { d ->
                        Row(Modifier.fillMaxWidth().background(Secondary, RoundedCornerShape(14.dp))
                            .clickable { repo.select(d.id); back() }.padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                ShopText(d.title, 15, true)
                                ShopText((d.turns.lastOrNull()?.text ?: d.draft).replace('\n', ' ').take(90),
                                    13, color = TextSecondary)
                            }
                            Box {
                                IconButton({ menu = d.id }, Modifier.semantics { contentDescription = "Действия чата" }) {
                                    ShopText("⋮", 22)
                                }
                                DropdownMenu(menu == d.id, { menu = null }) {
                                    listOf("Переименовать", "Удалить").forEachIndexed { i, label ->
                                        DropdownMenuItem({ ShopText(label, 14) }, {
                                            menu = null; deleting = i == 1; target = d.id; title = d.title
                                        })
                                    }
                                }
                            }
                        }
                    }
                }
        }
    }
    target?.let { id ->
        AlertDialog(onDismissRequest = { target = null },
            title = { ShopText(if (deleting) "Удалить чат?" else "Переименовать чат", 18, true) },
            text = {
                if (deleting) ShopText("Переписка будет удалена с устройства.", 14)
                else OutlinedTextField(title, { title = it.take(100) }, singleLine = true, textStyle = shopStyle(14))
            },
            confirmButton = { TextButton({
                if (deleting) repo.remove(id) else repo.rename(id, title)
                target = null
            }, enabled = deleting || title.isNotBlank()) { ShopText(if (deleting) "Удалить" else "Сохранить", 14) } },
            dismissButton = { TextButton({ target = null }) { ShopText("Отмена", 14) } })
    }
}
