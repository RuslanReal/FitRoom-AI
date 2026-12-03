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
@Config(sdk = [34], qualifiers = "w360dp-h640dp")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ProfileFlowTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()

    private fun tab(label: String) = ui.onNode(hasText(label) and isSelectable())
    private fun back() = ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }

    @Test fun guestUsesExistingSectionsAndReentersDemoWithoutLosingLocalData() {
        val repo = (ui.activity.application as FitRoomApplication).shopping
        repo.toggleFavorite("hoodie")
        repo.add("shirt", "L")
        val initial = repo.state.value
        ui.setContent { FitRoomAITheme { FitRoomNavHost() } }
        val demo = ui.onNodeWithText("Продолжить в деморежиме")
        demo.performScrollTo().performClick()
        tab("Профиль").performClick()
        tab("Профиль").assertIsSelected().performClick()
        ui.onNodeWithText("Гость · Деморежим").assertIsDisplayed()
        ui.onNodeWithText("Мои заказы").performScrollTo().performClick()
        ui.onNodeWithContentDescription("Назад").assertExists()
        back()
        tab("Профиль").assertIsSelected()
        ui.onNodeWithText("Сохранённые товары").performScrollTo().performClick()
        tab("Избранное").assertIsSelected()
        ui.onNodeWithText("Худи Oversize").assertExists()
        tab("Корзина").performClick()
        ui.onNodeWithText("Размер L").assertExists()
        tab("Профиль").performClick()
        tab("Профиль").performClick()
        back()
        tab("Главная").assertIsSelected()
        back()
        demo.assertExists()
        tab("Профиль").assertDoesNotExist()
        demo.performScrollTo().performClick()
        tab("Главная").assertIsSelected()
        org.junit.Assert.assertEquals(initial, repo.state.value)
    }

    @Test fun unavailableSectionsShowNonModalMessagesAboveNavigation() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost("profile") } }
        for ((hint, title) in listOf(
            "Имя, почта и контакты" to "Личные данные",
            "Уведомления и приватность" to "Настройки"
        )) {
            ui.onNodeWithText(hint).performScrollTo().performClick()
            ui.onNodeWithText("$title: пока недоступно в деморежиме").assertIsDisplayed()
            tab("Профиль").assertIsDisplayed()
            ui.onNode(isDialog()).assertDoesNotExist()
        }
        ui.mainClock.advanceTimeBy(5500)
        ui.onNodeWithText("Настройки: пока недоступно в деморежиме").assertDoesNotExist()
    }
}
