package com.fitroom.ai.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.ui.components.Gap
import com.fitroom.ai.ui.components.ShopText
import com.fitroom.ai.ui.theme.*
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

@Composable
internal fun ProfileScreen(onTab: (Int) -> Unit, openStylist: () -> Unit, openTryOn: () -> Unit, openOrders: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val host = remember { SnackbarHostState() }
    var notification by remember { mutableStateOf<Job?>(null) }
    fun unavailable(label: Int) {
        notification?.cancel()
        notification = scope.launch {
            host.showSnackbar(context.getString(R.string.profile_unavailable, context.getString(label)),
                duration = SnackbarDuration.Short)
        }
    }
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding()) {
        Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 8.dp)) {
            ShopText(stringResource(R.string.profile), 24, true)
            Gap(36)
            ProfileHeader(stringResource(R.string.profile_heading), stringResource(R.string.profile_guest))
            Gap(38)
            val promo = RoundedCornerShape(14.dp)
            Row(Modifier.fillMaxWidth().clip(promo).background(Secondary)
                .clickable(role = Role.Button, onClick = openStylist)
                .heightIn(min = 100.dp).padding(horizontal = 18.dp, vertical = 16.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    ShopText("✦  ${stringResource(R.string.profile_stylist)}", 18, true, Accent)
                    Gap(9)
                    ShopText(stringResource(R.string.stylist_hint), 12, color = TextSecondary)
                }
                Spacer(Modifier.width(8.dp))
                ShopText("→", 22, true, Accent)
            }
            Gap(30)
            ShopText(stringResource(R.string.account_section), 17, true)
            Gap(18)
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                ProfileMenuItem(R.string.my_orders, R.string.order_menu_hint, openOrders)
                ProfileMenuItem(R.string.favorites, R.string.favorites_hint) { onTab(R.string.favorites) }
                ProfileMenuItem(R.string.profile_fittings, R.string.fittings_hint, openTryOn)
                ProfileMenuItem(R.string.profile_contacts, R.string.contacts_hint) { unavailable(R.string.profile_contacts) }
                ProfileMenuItem(R.string.profile_settings, R.string.settings_hint) { unavailable(R.string.profile_settings) }
            }
        }
        SnackbarHost(host) { data ->
            val shape = RoundedCornerShape(14.dp)
            Snackbar(modifier = Modifier.padding(horizontal = 20.dp, vertical = 6.dp)
                .border(1.dp, Color(0xFFE2E5F0), shape), shape = shape, containerColor = Surface) {
                ShopText(data.visuals.message, 14)
            }
        }
        ShopBottomBar(R.string.profile, onTab)
    }
}

@Composable
private fun ProfileHeader(title: String, subtitle: String) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(18.dp)) {
        Box(Modifier.size(72.dp).background(Secondary, CircleShape), contentAlignment = Alignment.Center) {
            ShopText("FR", 23, true, Primary)
        }
        Column {
            ShopText(title, 20, true)
            Gap(5)
            ShopText(subtitle, 13, color = TextSecondary)
        }
    }
}

@Composable
private fun ProfileMenuItem(title: Int, subtitle: Int, action: () -> Unit) {
    val shape = RoundedCornerShape(12.dp)
    Row(Modifier.fillMaxWidth().clip(shape).background(Surface).border(1.dp, Color(0xFFE0E0E0), shape)
        .clickable(role = Role.Button, onClick = action).heightIn(min = 66.dp).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            ShopText(stringResource(title), 15, true)
            Gap(4)
            ShopText(stringResource(subtitle), 12, color = TextSecondary)
        }
        ShopText("›", 23, color = TextSecondary)
    }
}
