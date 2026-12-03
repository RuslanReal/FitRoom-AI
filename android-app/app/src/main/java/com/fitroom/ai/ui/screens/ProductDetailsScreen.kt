package com.fitroom.ai.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalAccessibilityManager
import androidx.compose.ui.res.*
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.data.model.Product
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*
import kotlinx.coroutines.delay

@Composable
internal fun ProductDetailsScreen(product: Product?, cartSize: String?, favorite: Boolean,
                                  onFavorite: (String) -> Unit, onAdd: (String, String) -> Unit, onTryOn: (String) -> Unit, onBack: () -> Unit) {
    var selected by rememberSaveable(product?.id, cartSize) { mutableStateOf(cartSize?.takeIf { product?.sizes?.contains(it) == true } ?: product?.initialSize) }
    var addition by remember(product?.id) { mutableLongStateOf(0L) }
    val accessibility = LocalAccessibilityManager.current
    LaunchedEffect(addition) {
        if (addition != 0L) {
            delay(accessibility?.calculateRecommendedTimeoutMillis(1500L, containsText = true, containsIcons = true) ?: 1500L)
            addition = 0L
        }
    }
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding()) {
        DetailsContent(product, favorite, selected, { selected = it }, onFavorite, onBack,
            onTryOn = { product?.let { onTryOn(it.id) } },
            onAdd = {
                val size = selected
                if (product?.accepts(size) == true) {
                    onAdd(product.id, size.orEmpty())
                    addition++
                }
            }, modifier = Modifier.weight(1f))
        CartAddedNotice(addition != 0L, Modifier.align(Alignment.CenterHorizontally))
    }
}

@Composable
private fun DetailsContent(product: Product?, favorite: Boolean, selected: String?, select: (String) -> Unit,
                           onFavorite: (String) -> Unit, onBack: () -> Unit, onTryOn: () -> Unit,
                           onAdd: () -> Unit, modifier: Modifier) {
    Column(modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            BackButton(onBack)
            ShopText(stringResource(R.string.product), 20, modifier = Modifier.weight(1f))
            if (product != null) FavoriteButton(product, favorite, { onFavorite(product.id) })
        }
        Gap(12)
        if (product == null) {
            ShopText(stringResource(R.string.no_products), 16)
            return@Column
        }
        ProductImage(product, true)
        Gap(20)
        ShopText(product.name, 24, true)
        Gap(9)
        Price(product, 22)
        Gap(22)
        ShopText(if (product.sizeMode == "none") "Без размера" else stringResource(R.string.choose_size), 16, true)
        Gap(14)
        if (product.sizeMode == "unknown") ShopText(stringResource(R.string.no_sizes), 14, color = TextSecondary)
        else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            product.sizes.forEach { size ->
                val active = size == selected
                val shape = RoundedCornerShape(9.dp)
                Box(Modifier.weight(1f).heightIn(min = 40.dp).clip(shape).background(if (active) Primary else Color.White)
                    .then(if (active) Modifier else Modifier.border(1.dp, Color(0xFF30181A), shape))
                    .selectable(active, role = Role.RadioButton) { select(size) }, contentAlignment = Alignment.Center) {
                    ShopText(size, 15, active, if (active) Color.White else TextPrimary)
                }
            }
        }
        Gap(26)
        ShopText(stringResource(R.string.description), 16, true)
        Gap(10)
        ShopText(product.description, 14, color = TextSecondary)
        Gap(12)
        ShopText(listOf("Категория: ${product.category.label}", "Пол: ${product.gender}",
            "Цвет: ${product.colors.joinToString()}", "Материал: ${product.material}",
            "Стиль: ${product.styles.joinToString()}", "Сезон: ${product.seasons.joinToString()}",
            "Назначение: ${product.purpose.joinToString()}").joinToString("\n"), 14, color = TextSecondary)
        Gap(40)
        OutlinedButton(onTryOn, Modifier.fillMaxWidth().heightIn(min = 46.dp),
            shape = RoundedCornerShape(12.dp), border = BorderStroke(1.dp, Color(0xFF171717)),
            colors = ButtonDefaults.outlinedButtonColors(containerColor = Secondary)) {
            ShopText(stringResource(R.string.try_on), 16, true, Accent)
        }
        Gap(11)
        ShopAction(stringResource(R.string.add_to_cart), onAdd, enabled = product.accepts(selected))
        Gap(16)
    }
}
