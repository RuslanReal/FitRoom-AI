@file:OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)

package com.fitroom.ai.ui.components

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.*
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fitroom.ai.R
import com.fitroom.ai.ui.theme.TextPrimary

private val inter = FontFamily(Font(R.font.inter),
    Font(R.font.inter, FontWeight.SemiBold, variationSettings = FontVariation.Settings(FontVariation.weight(600))))
internal val brandFont = FontFamily(
    Font(R.font.yaldevi, FontWeight.SemiBold, variationSettings = FontVariation.Settings(FontVariation.weight(600))))

internal fun shopStyle(size: Int, bold: Boolean = false) = TextStyle(
    fontFamily = inter, fontSize = size.sp, fontWeight = if (bold) FontWeight.SemiBold else FontWeight.Normal
)

@Composable
internal fun ShopText(text: String, size: Int, bold: Boolean = false, color: Color = TextPrimary,
                      modifier: Modifier = Modifier) {
    Text(text, modifier, color = color, style = shopStyle(size, bold))
}

@Composable
internal fun Gap(height: Int) = Spacer(Modifier.height(height.dp))

@Composable
internal fun BackButton(onClick: () -> Unit) {
    val label = stringResource(R.string.back)
    IconButton(onClick, Modifier.semantics { contentDescription = label }) { ShopText("←", 27) }
}

@Composable
internal fun ShopAction(text: String, onClick: () -> Unit, height: Int = 48, size: Int = 16, enabled: Boolean = true) {
    Button(onClick, Modifier.fillMaxWidth().heightIn(min = height.dp), enabled = enabled, shape = RoundedCornerShape(12.dp)) {
        ShopText(text, size, true, Color.White)
    }
}

@Composable
internal fun Notice(message: String, dismiss: () -> Unit) {
    AlertDialog(onDismissRequest = dismiss, text = { Text(message) }, confirmButton = {
        TextButton(onClick = dismiss) { Text(stringResource(android.R.string.ok)) }
    })
}
