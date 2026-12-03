package com.fitroom.ai.ui.components

import androidx.compose.animation.*
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.border
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.ui.theme.Primary
import com.fitroom.ai.ui.theme.Surface

@Composable
internal fun CartAddedNotice(visible: Boolean, modifier: Modifier = Modifier) {
    AnimatedVisibility(
        visible, modifier,
        enter = fadeIn(tween(180)) + expandVertically(tween(180)),
        exit = fadeOut(tween(150)) + shrinkVertically(tween(150))
    ) {
        val shape = RoundedCornerShape(14.dp)
        Row(
            Modifier.padding(horizontal = 20.dp, vertical = 8.dp)
                .background(Surface, shape).border(1.dp, Color(0xFFE2E5F0), shape)
                .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }
                .padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Canvas(Modifier.size(20.dp)) {
                drawCircle(Primary)
                val corner = Offset(size.width * .43f, size.height * .65f)
                drawLine(Surface, Offset(size.width * .25f, size.height * .48f), corner, 2.dp.toPx(), StrokeCap.Round)
                drawLine(Surface, corner, Offset(size.width * .75f, size.height * .34f), 2.dp.toPx(), StrokeCap.Round)
            }
            ShopText(stringResource(R.string.added_to_cart), 14, true)
        }
    }
}
