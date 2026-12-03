package com.fitroom.ai.ui.components

import androidx.compose.foundation.*
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.material3.ripple
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.Alignment
import androidx.compose.ui.semantics.*
import com.fitroom.ai.ui.theme.Accent
import com.fitroom.ai.ui.theme.SurfaceSubtle
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.*
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.data.model.Product
import com.fitroom.ai.ui.theme.Primary

@Composable
internal fun ProductImage(product: Product, detail: Boolean) {
    val shape = RoundedCornerShape(if (detail) 14.dp else 12.dp)
    Image(painterResource(product.photo), product.name,
        Modifier.fillMaxWidth().aspectRatio(if (detail) 372f / 348 else 180f / 200)
            .clip(shape).then(if (detail) Modifier else Modifier.border(1.dp, Color(0xFFD2D2D2), shape)),
        contentScale = if (detail) ContentScale.Fit else ContentScale.Crop)
}

@Composable
internal fun Price(product: Product, size: Int) {
    ShopText(priceLabel(product.priceKzt.toLong()), size, true, Primary)
}

@Composable
internal fun priceLabel(value: Long): String = stringResource(R.string.price_kzt,
    value.toString().reversed().chunked(3).joinToString(" ").reversed())

@Composable
internal fun FavoriteButton(product: Product, saved: Boolean, onToggle: () -> Unit, modifier: Modifier = Modifier) {
    val label = stringResource(if (saved) R.string.favorite_remove else R.string.favorite_add, product.name)
    Box(modifier.size(34.dp).clip(RoundedCornerShape(10.dp)).background(SurfaceSubtle)
        .toggleable(saved, role = Role.Checkbox) { onToggle() }.semantics { contentDescription = label },
        contentAlignment = Alignment.Center) {
        if (saved) ShopText("♥", 20, true, Accent) else Image(painterResource(R.drawable.fr_heart), null)
    }
}

@Composable
internal fun ProductCard(product: Product, favorite: Boolean, onFavorite: () -> Unit, onClick: () -> Unit) {
    val interactions = remember { MutableInteractionSource() }
    val pressed by interactions.collectIsPressedAsState()
    val scale by animateFloatAsState(if (pressed) 0.98f else 1f,
        tween(if (pressed) 80 else 140), label = "productPress")
    Box(Modifier.fillMaxWidth().graphicsLayer { scaleX = scale; scaleY = scale }
        .clickable(interactionSource = interactions, indication = null, onClick = onClick)) {
        Column {
            ProductImage(product, false)
            Gap(8)
            ShopText(product.name, 14, color = Color.Black)
            Gap(14)
            Price(product, 14)
        }
        // Clip only the indication so the price at the lower edge stays fully visible.
        Spacer(Modifier.matchParentSize().clip(RoundedCornerShape(12.dp)).indication(interactions, ripple()))
        FavoriteButton(product, favorite, onFavorite, Modifier.align(Alignment.TopEnd).padding(6.dp))
    }
}
