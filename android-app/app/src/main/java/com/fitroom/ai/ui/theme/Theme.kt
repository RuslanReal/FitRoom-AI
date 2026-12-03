package com.fitroom.ai.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable

private val LightColorScheme = lightColorScheme(
    primary = Primary, onPrimary = Surface,
    secondary = Secondary, onSecondary = TextPrimary,
    tertiary = Accent, onTertiary = Surface,
    background = Background, onBackground = TextPrimary,
    surface = Surface, onSurface = TextPrimary,
    surfaceVariant = SurfaceSubtle, onSurfaceVariant = TextSecondary,
    outline = TextSecondary
)

@Composable
fun FitRoomAITheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = LightColorScheme,
        typography = Typography,
        content = content
    )
}
