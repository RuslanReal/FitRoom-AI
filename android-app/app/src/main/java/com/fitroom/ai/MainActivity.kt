package com.fitroom.ai

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.SystemBarStyle
import android.graphics.Color
import com.fitroom.ai.navigation.FitRoomNavHost
import com.fitroom.ai.ai.*
import com.fitroom.ai.ui.theme.FitRoomAITheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val lightBars = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
        enableEdgeToEdge(statusBarStyle = lightBars, navigationBarStyle = lightBars)
        val stylist = if (BuildConfig.DEBUG && BuildConfig.STYLIST_HOST.isNotBlank())
            BackendStylistRepository(LanStylistClient(BuildConfig.STYLIST_HOST)) else OfflineAiRepository
        val fitting = if (BuildConfig.DEBUG && BuildConfig.STYLIST_HOST.isNotBlank())
            BackendTryOnRepository(FittingLanTransport(BuildConfig.STYLIST_HOST)) else null
        setContent {
            FitRoomAITheme {
                FitRoomNavHost(stylist = stylist, fitting = fitting)
            }
        }
    }
}
