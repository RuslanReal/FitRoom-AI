package com.fitroom.ai.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.*
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.data.model.Product
import com.fitroom.ai.data.repository.*
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*

@Composable
internal fun FavoritesScreen(products: List<Product>, toggle: (String) -> Unit, open: (String) -> Unit,
                             onTab: (Int) -> Unit) {
    ShoppingList(R.string.favorites, products.size.toLong(), R.string.empty_favorites, onTab) {
        items(products, key = { it.id }) { product ->
            ProductRow(product, true, { open(product.id) }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    ShopText(product.name, 15, true, modifier = Modifier.weight(1f))
                    FavoriteButton(product, true, { toggle(product.id) })
                }
                Price(product, 17)
                ShopText(if (product.sizeMode == "none") "Без размера" else if (product.sizes.isEmpty()) stringResource(R.string.no_sizes)
                    else stringResource(R.string.sizes_list, "${product.sizes.first()}–${product.sizes.last()}"),
                    12, color = TextSecondary)
                ShopAction(stringResource(R.string.details), { open(product.id) }, height = 38, size = 13)
            }
        }
    }
}

@Composable
internal fun CartScreen(state: ShoppingState, increment: (CartKey) -> Unit, decrement: (CartKey) -> Unit,
                        remove: (CartKey) -> Unit, open: (CartKey) -> Unit, onTab: (Int) -> Unit,
                        onCheckout: () -> Unit) {
    ShoppingList(R.string.basket, state.itemCount, R.string.empty_cart, onTab) {
        items(state.cart.entries.toList(), key = { "${it.key.productId}:${it.key.size}" }) { (key, quantity) ->
            val product = LocalProductRepository.byId.getValue(key.productId)
            ProductRow(product, false, { open(key) }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val name = product.name
                    ShopText(name, 15, true, modifier = Modifier.weight(1f))
                    SymbolButton("×", stringResource(R.string.remove_item, name, key.size)) { remove(key) }
                }
                if (key.size.isNotEmpty()) ShopText(stringResource(R.string.cart_size, key.size), 13, color = TextSecondary)
                Price(product, 17)
                Row(Modifier.widthIn(min = 126.dp).clip(RoundedCornerShape(10.dp)).background(SurfaceSubtle),
                    horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    SymbolButton("−", stringResource(R.string.minus_qty), quantity > 1) { decrement(key) }
                    ShopText(quantity.toString(), 15, true)
                    SymbolButton("+", stringResource(R.string.plus_qty)) { increment(key) }
                }
            }
        }
        if (state.cart.isNotEmpty()) item {
            Gap(40)
            ShopText(stringResource(R.string.subtotal_title), 18, true)
            Gap(16)
            Column(Modifier.fillMaxWidth().background(SurfaceSubtle, RoundedCornerShape(10.dp)).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)) {
                SummaryRow(stringResource(R.string.items_count, state.itemCount), priceLabel(state.subtotal))
                SummaryRow(stringResource(R.string.shipping), stringResource(R.string.later))
                HorizontalDivider(color = Secondary)
                SummaryRow(stringResource(R.string.order_total), priceLabel(state.subtotal), true)
            }
            Gap(28)
            ShopAction(stringResource(R.string.checkout), onCheckout, height = 56)
        }
    }
}

@Composable
private fun ShoppingList(title: Int, count: Long, emptyLabel: Int, onTab: (Int) -> Unit,
                         rows: LazyListScope.() -> Unit) {
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding()) {
        LazyColumn(Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp)) {
            item {
                Box(Modifier.heightIn(min = 48.dp), contentAlignment = Alignment.CenterStart) {
                    ShopText(stringResource(title), 23, true)
                }
                Gap(22)
                ShopText(pluralStringResource(R.plurals.product_count, count.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), count),
                    14, color = TextSecondary)
                Gap(8)
            }
            if (count == 0L) item { ShopText(stringResource(emptyLabel), 14, color = TextSecondary) }
            rows()
        }
        ShopBottomBar(title, onTab)
    }
}

@Composable
private fun ProductRow(product: Product, favoriteLayout: Boolean, open: () -> Unit,
                       details: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(14.dp)
    BoxWithConstraints(Modifier.fillMaxWidth().clip(shape).background(Color.White)
        .border(1.dp, if (favoriteLayout) Color(0xFFE3E3E3) else Color(0xFFE0E0E0), shape)
        .clickable(onClick = open).padding(12.dp)) {
        val photoWidth = minOf(maxWidth * .38f, if (favoriteLayout) 132.dp else 126.dp)
        val height = if (favoriteLayout) 153.dp else 148.dp
        Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            Image(painterResource(product.photo), null, Modifier.size(photoWidth, height).clip(RoundedCornerShape(10.dp)),
                contentScale = ContentScale.Crop)
            Column(Modifier.weight(1f).heightIn(min = height), verticalArrangement = Arrangement.SpaceBetween, content = details)
        }
    }
}

@Composable
private fun SummaryRow(label: String, value: String, total: Boolean = false) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        ShopText(label, 14, total, if (total) TextPrimary else TextSecondary, Modifier.weight(1f))
        ShopText(value, if (total) 17 else 14, total, if (total) Primary else TextPrimary)
    }
}

@Composable
private fun SymbolButton(symbol: String, description: String, enabled: Boolean = true, action: () -> Unit) {
    Box(Modifier.size(39.dp).clip(RoundedCornerShape(10.dp)).clickable(enabled = enabled, role = Role.Button, onClick = action)
        .semantics { contentDescription = description }, contentAlignment = Alignment.Center) {
        ShopText(symbol, 20, color = if (enabled) TextPrimary else TextSecondary)
    }
}
