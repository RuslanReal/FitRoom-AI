package com.fitroom.ai.ui.screens

import androidx.compose.foundation.*
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.*
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.tooling.preview.Preview
import com.fitroom.ai.R
import com.fitroom.ai.ShoppingViewModel
import com.fitroom.ai.data.repository.ShoppingRepository
import com.fitroom.ai.data.model.*
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*
import com.fitroom.ai.navigation.CATALOG
import com.fitroom.ai.navigation.FitRoomNavHost

@Preview(widthDp = 412, heightDp = 917, showSystemUi = true)
@Composable
private fun CatalogFlowPreview() {
    val context = LocalContext.current
    val previewShop = remember(context) {
        ShoppingViewModel(ShoppingRepository(context.getSharedPreferences("preview_shop", 0)))
    }
    FitRoomAITheme { FitRoomNavHost(CATALOG, previewShop) }
}

@Composable
internal fun CatalogScreen(products: List<Product>, favorites: Set<String>, onFavorite: (String) -> Unit,
                           onTab: (Int) -> Unit, onProduct: (String) -> Unit, selectionBack: (() -> Unit)? = null) {
    var query by rememberSaveable { mutableStateOf("") }
    var category by rememberSaveable { mutableStateOf<Category?>(null) }
    val visible = remember(products, category, query) { products.filter { (category == null || category == it.category) &&
        it.name.contains(query.trim(), ignoreCase = true) } }
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding()) {
        LazyVerticalGrid(GridCells.Fixed(2), Modifier.weight(1f),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column {
                    if (selectionBack != null) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            BackButton(selectionBack)
                            ShopText(stringResource(R.string.ai_choose), 21, true)
                        }
                    } else {
                    Text(stringResource(R.string.app_name), color = Color.Black,
                        style = shopStyle(24, true).copy(fontFamily = brandFont, fontWeight = FontWeight.SemiBold))
                    Gap(4)
                    ShopText(stringResource(R.string.style_tagline), 12, true, TextSecondary)
                    }
                    Gap(28)
                    val search = stringResource(R.string.search_clothing)
                    BasicTextField(query, { query = it }, Modifier.fillMaxWidth().semantics { contentDescription = search },
                        singleLine = true, textStyle = shopStyle(16).copy(color = TextPrimary), decorationBox = { input ->
                            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp)
                                .background(Color(0xFFD9D9D9), RoundedCornerShape(12.dp)).padding(horizontal = 16.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Image(painterResource(R.drawable.fr_search), null)
                                Spacer(Modifier.width(14.dp))
                                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
                                    if (query.isEmpty()) ShopText(search, 16, color = TextSecondary)
                                    input()
                                }
                            }
                        })
                    Gap(16)
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        (listOf(null) + Category.entries).forEach { item ->
                            val selected = category == item
                            Box(Modifier.clip(RoundedCornerShape(18.dp)).background(if (selected) Color.Black else SurfaceSubtle)
                                .selectable(selected) { category = item }.heightIn(min = 36.dp).padding(horizontal = 18.dp),
                                contentAlignment = Alignment.Center) {
                                ShopText(item?.label ?: stringResource(R.string.cat_all), 12, color = if (selected) Color.White else Color.Black)
                            }
                        }
                    }
                    Gap(16)
                    ShopText(stringResource(R.string.recommended), 22, color = Color.Black)
                }
            }
            items(visible, key = { it.id }) { product ->
                ProductCard(product, product.id in favorites, { onFavorite(product.id) }) { onProduct(product.id) }
            }
            if (visible.isEmpty()) item(span = { GridItemSpan(maxLineSpan) }) { ShopText(stringResource(R.string.no_products), 14) }
        }
        if (selectionBack == null) ShopBottomBar(R.string.home, onTab)
    }
}

@Composable
internal fun ShopBottomBar(activeTab: Int, onClick: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 80.dp), verticalAlignment = Alignment.CenterVertically) {
        listOf(R.string.home to R.drawable.fr_home, R.string.favorites to R.drawable.fr_heart,
            R.string.basket to R.drawable.fr_cart, R.string.profile to R.drawable.fr_profile).forEach { (label, icon) ->
            val interactions = remember { MutableInteractionSource() }
            val pressed by interactions.collectIsPressedAsState()
            val selected = label == activeTab
            val tint by animateColorAsState(if (selected || pressed) Primary else TextSecondary,
                tween(140), label = "tabTint")
            Column(Modifier.weight(1f).clip(RoundedCornerShape(24.dp))
                .selectable(selected, interactionSource = interactions, indication = ripple(),
                    role = Role.Tab) { onClick(label) }
                .padding(vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
                    Image(painterResource(icon), null, colorFilter = ColorFilter.tint(tint))
                }
                Gap(4)
                ShopText(stringResource(label), 12, color = tint)
            }
        }
    }
}
