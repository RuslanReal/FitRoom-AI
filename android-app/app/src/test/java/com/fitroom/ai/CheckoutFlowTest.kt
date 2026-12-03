package com.fitroom.ai

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.fitroom.ai.navigation.FitRoomNavHost
import com.fitroom.ai.ui.theme.FitRoomAITheme
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w412dp-h917dp")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CheckoutFlowTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()

    @Test fun draftSurvivesReturnAndLocalConfirmationClosesCheckout() {
        val repo = (ui.activity.application as FitRoomApplication).shopping
        repo.add("hoodie", "XL")
        repo.add("hoodie", "XL")
        ui.setContent { FitRoomAITheme { FitRoomNavHost("cart") } }
        fun openCheckout() {
            val button = hasText("Перейти к оформлению")
            ui.onNode(hasScrollToIndexAction()).performScrollToNode(button)
            ui.onNode(button).performClick()
        }
        openCheckout()
        ui.onNodeWithText("Главная").assertDoesNotExist()
        val confirm = ui.onNodeWithText("Подтвердить заказ")
        confirm.performScrollTo().performClick()
        ui.onNodeWithText("Введите адрес доставки").assertExists()
        ui.onNodeWithContentDescription("Имя и фамилия").performScrollTo().performTextInput("Anna Test")
        val phone = ui.onNodeWithContentDescription("Номер телефона")
        phone.performScrollTo().performClick()
        phone.assertTextContains("+7")
        phone.performTextInput("+77000000000")
        ui.onNodeWithContentDescription("Адрес доставки").performScrollTo().performTextInput("Demo street 1")
        ui.onNodeWithText("Оплата при получении").performScrollTo().performClick()
        ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }
        ui.onNodeWithText("Размер XL").assertExists()
        openCheckout()
        ui.onNodeWithContentDescription("Имя и фамилия").assertTextContains("Anna Test")
        phone.assertTextContains("+7 (700) 000-00-00")
        ui.onNodeWithContentDescription("Адрес доставки").assertTextContains("Demo street 1")
        ui.onNodeWithText("Оплата при получении").assertIsSelected()
        ui.onAllNodesWithText("37 980 ₸").assertCountEquals(2)
        confirm.performScrollTo().performClick()
        val message = hasText("Демонстрационный заказ создан", substring = true)
        ui.waitUntil(5000) { ui.onAllNodes(message).fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("OK", ignoreCase = true).performClick()
        ui.onNodeWithText("Корзина пуста").assertIsDisplayed()
        ui.onNodeWithText("Перейти к оформлению").assertDoesNotExist()
        confirm.assertDoesNotExist()
        ui.onNodeWithText("Профиль").performClick()
        ui.onNodeWithText("Мои заказы").performClick()
        ui.waitUntil(5000) { ui.onAllNodesWithText("Демозаказ").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("37 980 ₸").assertIsDisplayed()
        ui.onNodeWithText("Подробнее →").performClick()
        ui.onNodeWithText("XL · 2 шт. · 18 990 ₸").assertExists()
        ui.onNodeWithText("Выбранный способ оплаты: Оплата при получении").assertExists()
        ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }
        ui.onNodeWithText("Мой аккаунт").assertIsDisplayed()
    }

    @Test fun emptyHistoryAndLegacyOrdersOutsideCatalog() {
        val app = ui.activity.application as FitRoomApplication
        val prefs = app.getSharedPreferences("shopping_v1", 0)
        ui.setContent { FitRoomAITheme { FitRoomNavHost("profile") } }
        ui.onNodeWithText("Мои заказы").performClick()
        ui.waitUntil(5000) { ui.onAllNodesWithText("У вас пока нет заказов").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithContentDescription("Назад").performClick()
        prefs.edit().putString("demo_order_legacy", """{"items":[{"product":"old_sku","size":"S","quantity":1,"unitPriceKzt":100}],"subtotalKzt":100}""")
            .putString("demo_order_recent", """{"createdAt":1700000000000,"items":[],"subtotalKzt":200}""").commit()
        ui.onNodeWithText("Мои заказы").performClick()
        ui.waitUntil(5000) { ui.onAllNodesWithText("Демозаказ").fetchSemanticsNodes().size == 2 }
        ui.onNodeWithText("Дата не сохранена").assertExists()
        ui.onNodeWithText("Товар вне каталога").assertExists()
        ui.onNodeWithText("В пути").performClick()
        ui.onNodeWithText("У демонстрационных заказов нет статуса доставки").assertExists()
        ui.onNodeWithText("Демозаказ").assertDoesNotExist()
    }
}
