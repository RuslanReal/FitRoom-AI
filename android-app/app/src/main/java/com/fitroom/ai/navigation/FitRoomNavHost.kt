package com.fitroom.ai.navigation

import androidx.compose.animation.*
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import com.fitroom.ai.ai.BackendTryOnRepository
import com.fitroom.ai.ai.TryOnWorkflow
import com.fitroom.ai.ai.FittingStore
import com.fitroom.ai.ai.AiSession
import com.fitroom.ai.ai.AiRepository
import com.fitroom.ai.ai.OfflineAiRepository
import com.fitroom.ai.ai.readPreview
import androidx.compose.ui.res.stringResource
import com.fitroom.ai.data.repository.CheckoutResult
import com.fitroom.ai.ui.components.Notice
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.navigation.NavType
import androidx.navigation.compose.*
import androidx.navigation.navArgument
import com.fitroom.ai.data.repository.LocalProductRepository
import com.fitroom.ai.R
import com.fitroom.ai.FitRoomApplication
import com.fitroom.ai.ShoppingViewModel
import com.fitroom.ai.ui.screens.*

internal const val CATALOG = "catalog"
private const val TRY_ON = "try_on?product={product}"

private const val TransitionMillis = 250

private fun enterScreen(direction: Int) = fadeIn(tween(TransitionMillis)) +
    slideInHorizontally(tween(TransitionMillis)) { direction * it / 18 }

private fun exitScreen(direction: Int) = fadeOut(tween(TransitionMillis)) +
    slideOutHorizontally(tween(TransitionMillis)) { direction * it / 18 }

@Composable
internal fun FitRoomNavHost(startDestination: String = "login", stylist: AiRepository = OfflineAiRepository,
                           fitting: BackendTryOnRepository? = null) {
    val app = LocalContext.current.applicationContext as FitRoomApplication
    val shop = viewModel { ShoppingViewModel(app.shopping) }
    FitRoomNavHost(startDestination, shop, stylist, fitting)
}

@Composable
internal fun FitRoomNavHost(startDestination: String, shop: ShoppingViewModel, stylist: AiRepository = OfflineAiRepository,
                           fitting: BackendTryOnRepository? = null) {
    val nav = rememberNavController()
    val application = LocalContext.current.applicationContext as FitRoomApplication
    val chat: AiSession = viewModel(key = "stylist-history") {
        AiSession(null, { readPreview(application.contentResolver, it, 1600) }, stylist, application.chatHistory)
    }
    val state by shop.state.collectAsState()
    val workflow: TryOnWorkflow = viewModel {
        TryOnWorkflow(FittingStore(java.io.File(application.noBackupFilesDir,"current-fitting")), fitting, application.fittingHistory) {
            readPreview(application.contentResolver,it,1600)
        }
    }
    val openTab: (Int) -> Unit = { tab ->
        val target = when (tab) {
            R.string.favorites -> "favorites"
            R.string.basket -> "cart"
            R.string.profile -> "profile"
            else -> CATALOG
        }
        if (nav.currentDestination?.route != target) nav.navigate(target) {
            popUpTo(CATALOG)
            launchSingleTop = true
        }
    }
    val back: () -> Unit = { nav.popBackStack() }
    val history: () -> Unit = { nav.navigate("my_fittings") { launchSingleTop = true } }
    val openProduct: (String) -> Unit = { nav.navigate("product/$it") { launchSingleTop = true } }
    NavHost(nav, startDestination, modifier = Modifier.background(MaterialTheme.colorScheme.background),
        enterTransition = { enterScreen(1) }, exitTransition = { exitScreen(-1) },
        popEnterTransition = { enterScreen(-1) }, popExitTransition = { exitScreen(1) }) {
        composable("login") {
            LoginScreen(
                onRegisterClick = { nav.navigate("registration") { launchSingleTop = true } },
                onDemoClick = { nav.navigate(CATALOG) { launchSingleTop = true } }
            )
        }
        composable("registration") { RegistrationScreen { nav.popBackStack() } }
        composable(CATALOG) {
            CatalogScreen(LocalProductRepository.products, state.favorites, shop::toggleFavorite, openTab, openProduct)
        }
        composable("favorites") {
            FavoritesScreen(state.favorites.mapNotNull(LocalProductRepository.byId::get), shop::toggleFavorite,
                openProduct, openTab)
        }
        composable("cart") {
            CartScreen(state, { shop.add(it.productId, it.size) }, shop::decrement, shop::remove,
                { nav.navigate("product/${it.productId}?size=${it.size}") { launchSingleTop = true } }, openTab,
                { if (shop.state.value.cart.isNotEmpty()) nav.navigate("checkout") { launchSingleTop = true } })
        }
        composable("checkout") {
            CheckoutScreen(state, shop.draft, shop::editDraft, shop.confirming, shop::confirmCheckout, back)
        }
        composable("profile") {
            ProfileScreen(openTab, { nav.navigate("stylist") { launchSingleTop = true } },
                history) { nav.navigate("my_orders") { launchSingleTop = true } }
        }
        composable("my_orders") {
            val orders by shop.orders.collectAsState(initial = null)
            MyOrdersScreen(orders, back)
        }
        composable("product/{id}?size={size}", arguments = listOf(navArgument("id") { type = NavType.StringType },
            navArgument("size") { type = NavType.StringType; nullable = true; defaultValue = null })) {
            val product = LocalProductRepository.byId[it.arguments?.getString("id")]
            ProductDetailsScreen(product, it.arguments?.getString("size"), product?.id in state.favorites,
                shop::toggleFavorite, shop::add, { id -> nav.navigate("try_on?product=$id") { launchSingleTop = true } }, back)
        }
        composable(TRY_ON, arguments = listOf(navArgument("product") { type = NavType.StringType; nullable = true; defaultValue = null })) {
            val entry = it
            LaunchedEffect(entry) {
                if (entry.savedStateHandle.get<Boolean>("selected") != true) {
                    entry.arguments?.getString("product")?.let(workflow::select)
                    entry.savedStateHandle["selected"] = true
                }
            }
            TryOnScreen(workflow, { nav.navigate("choose_garment") { launchSingleTop = true } },
                { nav.navigate("try_result") { launchSingleTop = true } }, back, history)
        }
        composable("choose_garment") {
            CatalogScreen(LocalProductRepository.products.filter { LocalProductRepository.supportsFitting(it.id) }, state.favorites, shop::toggleFavorite,
                openTab, { id -> workflow.select(id); back() }, back)
        }
        composable("try_result") {
            TryOnResultScreen(workflow, openProduct, back, history)
        }
        composable("my_fittings") {
            FittingHistoryScreen(application.fittingHistory, { workflow.fit?.id }, back,
                { if (workflow.fit?.stage == com.fitroom.ai.ai.FitStage.Completed) workflow.newFitting()
                    nav.navigate("try_on") }, { nav.navigate("saved_fitting/$it") },
                saving = workflow.busy && workflow.fit?.stage == com.fitroom.ai.ai.FitStage.Completed)
        }
        composable("saved_fitting/{id}") {
            SavedFittingScreen(application.fittingHistory,it.arguments?.getString("id"),back,openProduct)
        }
        composable("stylist") {
            AiStylistScreen(chat, { nav.navigate("ai_looks") { launchSingleTop = true } }, back,
                { nav.navigate("chat_history") { launchSingleTop = true } }, openProduct)
        }
        composable("chat_history") { ChatHistoryScreen(chat, back) }
        composable("ai_looks") { RecommendationsScreen(back) }
    }
    shop.checkoutResult?.let { result ->
        LaunchedEffect(result) {
            if (result == CheckoutResult.CREATED && nav.currentDestination?.route == "checkout") nav.popBackStack()
        }
        Notice(stringResource(when (result) {
            CheckoutResult.CREATED -> R.string.demo_order_created
            CheckoutResult.EMPTY_CART -> R.string.empty_cart
            CheckoutResult.SAVE_FAILED -> R.string.order_save_failed
            CheckoutResult.INVALID_FORM -> R.string.check_required
        }), shop::dismissCheckoutResult)
    }
}
