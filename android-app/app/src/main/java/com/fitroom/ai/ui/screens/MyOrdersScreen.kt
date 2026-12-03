package com.fitroom.ai.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.*
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.data.model.*
import com.fitroom.ai.data.repository.LocalProductRepository
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val dateFormat = DateTimeFormatter.ofPattern("d MMMM uuuu", Locale.forLanguageTag("ru"))
private val outline = Color(0xFFE0E0E0)

@Composable
internal fun MyOrdersScreen(orders: List<DemoOrder>?, back: () -> Unit) {
    var filter by rememberSaveable { mutableIntStateOf(R.string.cat_all) }
    var expanded by rememberSaveable { mutableStateOf<String?>(null) }
    LazyColumn(Modifier.fillMaxSize().background(Background).safeDrawingPadding(),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(20.dp)) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                BackButton(back)
                ShopText(stringResource(R.string.my_orders), 23, true)
            }
            Gap(12)
            ShopText(stringResource(R.string.local_order_history), 13, color = TextSecondary)
            Gap(22)
            Row(Modifier.horizontalScroll(rememberScrollState()).selectableGroup(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(R.string.cat_all to 70, R.string.in_transit to 90, R.string.delivered to 112,
                    R.string.cancelled to 76).forEach { (id, width) ->
                    val active = id == filter
                    val shape = RoundedCornerShape(10.dp)
                    Box(Modifier.clip(shape).background(if (active) Primary else SurfaceSubtle)
                        .border(1.dp, if (active) Primary else outline, shape)
                        .selectable(active, role = Role.Tab) { filter = id }.widthIn(min = width.dp)
                        .heightIn(min = 39.dp).padding(horizontal = 4.dp), contentAlignment = Alignment.Center) {
                        ShopText(stringResource(id), 12, active, if (active) Color.White else TextPrimary)
                    }
                }
            }
        }
        when {
            orders == null -> item { ShopText(stringResource(R.string.orders_loading), 14, color = TextSecondary) }
            orders.isEmpty() -> item { ShopText(stringResource(R.string.orders_empty), 14, color = TextSecondary) }
            filter != R.string.cat_all -> item { ShopText(stringResource(R.string.no_delivery_status), 14, color = TextSecondary) }
            else -> {
                items(orders, key = { it.id }) { order ->
                    OrderCard(order, expanded == order.id) { expanded = if (expanded == order.id) null else order.id }
                }
                item { ShopText(stringResource(R.string.order_help), 12, color = TextSecondary) }
            }
        }
    }
}

@Composable
private fun OrderCard(order: DemoOrder, expanded: Boolean, toggle: () -> Unit) {
    val shape = RoundedCornerShape(14.dp)
    val product = LocalProductRepository.byId[order.items.firstOrNull()?.productId]
    Column(Modifier.fillMaxWidth().background(Color.White, shape).border(1.dp, outline, shape).padding(14.dp)) {
        Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(Modifier.weight(1f)) {
                ShopText("#FR-${order.id.take(8).uppercase(Locale.ROOT)}", 16, true)
                Gap(4)
                ShopText(order.createdAt?.let { dateFormat.format(Instant.ofEpochMilli(it).atZone(ZoneId.systemDefault())) }
                    ?: stringResource(R.string.date_missing), 12, color = TextSecondary)
            }
            Box(Modifier.background(Secondary, RoundedCornerShape(9.dp)).widthIn(min = 110.dp)
                .heightIn(min = 31.dp).padding(horizontal = 12.dp), contentAlignment = Alignment.CenterStart) {
                ShopText(stringResource(R.string.demo_badge), 12, true, Primary)
            }
        }
        Gap(5)
        HorizontalDivider(color = Secondary)
        Gap(13)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(13.dp)) {
            Box(Modifier.size(70.dp).clip(RoundedCornerShape(10.dp)).background(SurfaceSubtle), contentAlignment = Alignment.Center) {
                if (product != null) Image(painterResource(product.photo), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                else ShopText(stringResource(R.string.photo_placeholder), 12, color = TextSecondary)
            }
            Column {
                ShopText(product?.name ?: stringResource(if (order.items.isEmpty()) R.string.order_items_missing else R.string.unknown_item), 14, true)
                Gap(4)
                ShopText(order.count?.let { pluralStringResource(R.plurals.product_count, it.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), it) }
                    ?: stringResource(R.string.qty_missing), 12, color = TextSecondary)
                ShopText(order.subtotalKzt?.let { priceLabel(it) } ?: stringResource(R.string.sum_missing), 15, true, Primary)
            }
        }
        TextButton(toggle, Modifier.align(Alignment.End)) {
            ShopText(stringResource(if (expanded) R.string.order_collapse else R.string.order_details), 12, true, Primary)
        }
        if (expanded) {
            HorizontalDivider(color = Secondary)
            order.items.forEach { line ->
                Gap(8)
                val known = LocalProductRepository.byId[line.productId]
                ShopText(known?.name ?: "${stringResource(R.string.unknown_item)} ${line.productId}", 14, true)
                val details = listOfNotNull(line.size, line.quantity?.let { stringResource(R.string.order_qty, it) },
                    line.unitPriceKzt?.let { priceLabel(it) }).joinToString(" · ")
                ShopText(details, 13, color = TextSecondary)
            }
            Gap(12)
            order.payment?.let {
                ShopText(stringResource(R.string.payment_choice_label, stringResource(
                    if (it == PaymentMethod.CARD) R.string.bank_card else R.string.pay_on_receipt)), 13)
            }
            ShopText(stringResource(R.string.demo_not_sent), 12, color = TextSecondary)
        }
    }
}
