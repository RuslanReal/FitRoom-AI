package com.fitroom.ai.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.fitroom.ai.ai.readOutfits
import com.fitroom.ai.data.repository.LocalProductRepository
import com.fitroom.ai.ui.theme.*
import org.json.JSONArray
import org.json.JSONException

@Composable
internal fun StylistAnswer(text: String, outfitsJson: String?, openProduct: (String) -> Unit) {
    val snapshots = remember(outfitsJson) {
        try { outfitsJson?.let { readOutfits(JSONArray(it)) } } catch (_: JSONException) { null }
    }
    val bubble = Modifier.widthIn(max = 344.dp).background(Secondary, RoundedCornerShape(14.dp)).padding(14.dp)
    if (snapshots == null) {
        MarkdownText(text, bubble)
        return
    }
    val introduction = remember(text, snapshots) {
        text.removeSuffix(snapshots.joinToString("\n\n") { it.transcript() }).trimEnd()
    }
    Column(bubble, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (introduction.isNotBlank()) MarkdownText(introduction)
        snapshots.forEachIndexed { index, outfit ->
            if (snapshots.size > 1) ShopText("Вариант ${index + 1}", 14, true)
            val historical = outfit.items.any { LocalProductRepository.byId[it.id]?.priceKzt != it.price }
            outfit.items.forEach { item ->
                val product = LocalProductRepository.byId[item.id]
                if (product == null) {
                    ShopText("${item.name} — товар больше недоступен", 13, color = TextSecondary)
                } else {
                    val changed = product.priceKzt != item.price
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Color.White)
                        .clickable(role = Role.Button, onClickLabel = "Открыть товар") { openProduct(product.id) }
                        .padding(8.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Box(Modifier.width(62.dp)) { ProductImage(product, false) }
                        Column(Modifier.weight(1f)) {
                            ShopText(product.name, 14, true)
                            val colors = product.colors.filterNot { it == "не указан" }
                            if (colors.isNotEmpty()) ShopText(colors.joinToString(", "), 12, color = TextSecondary)
                            Price(product, 14)
                            if (changed) ShopText("Цена изменилась: было ${priceLabel(item.price.toLong())}", 12)
                        }
                        ShopText("›", 22, color = TextSecondary)
                    }
                }
            }
            if (historical) ShopText("Расчёт на момент рекомендации:", 12, color = TextSecondary)
            ShopText("Итого: ${priceLabel(outfit.total.toLong())}", 14, true)
            outfit.remaining?.let { ShopText("Остаток бюджета: ${priceLabel(it.toLong())}", 13) }
        }
    }
}
