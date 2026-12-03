package com.fitroom.ai

import androidx.compose.ui.test.*
import androidx.activity.ComponentActivity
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
class DemoFlowTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()

    private fun tab(label: String) = ui.onNode(hasText(label) and hasClickAction())

    @Test fun demoAddsToCartOpensCorrectSizeAndRemovesLastItem() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost() } }
        ui.onNodeWithText("Продолжить в деморежиме").performScrollTo().performClick()
        ui.onNodeWithText("Худи Oversize").performClick()
        ui.onNodeWithText("XL").performScrollTo().performClick()
        ui.onNodeWithText("В корзину").performScrollTo().performClick()
        val notice = ui.onNodeWithText("Товар добавлен в корзину")
        notice.assertIsDisplayed()
        ui.onNodeWithText("OK", ignoreCase = true).assertDoesNotExist()
        ui.mainClock.advanceTimeBy(900)
        ui.onNodeWithText("В корзину").performScrollTo().performClick()
        ui.mainClock.advanceTimeBy(800)
        notice.assertIsDisplayed()
        ui.mainClock.advanceTimeBy(950)
        notice.assertDoesNotExist()
        ui.onNodeWithContentDescription("Назад").performScrollTo().performClick()
        ui.onNodeWithText("Рекомендуем").assertIsDisplayed()
        ui.onNodeWithText("Корзина").performClick()
        ui.onNodeWithText("Размер XL").assertExists()
        tab("Корзина").assertIsSelected()
        ui.onNodeWithText("Товары (2)").assertExists()
        ui.onNodeWithText("Худи Oversize").performClick()
        ui.onNodeWithText("XL").assertIsSelected()
        ui.onNodeWithContentDescription("Назад").performClick()
        ui.onNodeWithContentDescription("Удалить: Худи Oversize, XL").performClick()
        ui.onNodeWithText("Корзина пуста").assertExists()
    }

    @Test fun primaryTabsShareNavigationAndBackReturnsToCatalogOnce() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost() } }
        ui.onNodeWithText("Продолжить в деморежиме").performScrollTo().performClick()
        ui.onNodeWithContentDescription("Корзина").assertDoesNotExist()
        tab("Избранное").performClick()
        tab("Корзина").performClick()
        tab("Корзина").assertIsSelected().performClick()
        ui.onNodeWithContentDescription("Назад").assertDoesNotExist()
        tab("Избранное").performClick()
        tab("Избранное").assertIsSelected().performClick()
        tab("Главная").performClick()
        tab("Корзина").performClick()
        tab("Корзина").performClick()
        ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }
        tab("Главная").assertIsSelected()
        ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }
        ui.onNodeWithText("Продолжить в деморежиме").assertExists()
    }

    @Test fun favoritesAreSharedAcrossCatalogDetailsAndList() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost() } }
        ui.onNodeWithText("Продолжить в деморежиме").performScrollTo().performClick()
        val search = ui.onNodeWithContentDescription("Поиск товаров")
        search.performTextInput("Oversize")
        val add = ui.onNodeWithContentDescription("В избранное: Худи Oversize")
        add.performClick()
        ui.onNodeWithText("Избранное").performClick()
        ui.onNodeWithText("Подробнее").performClick()
        ui.onNodeWithContentDescription("Убрать из избранного: Худи Oversize").assertIsOn().performClick()
        ui.onNodeWithContentDescription("Назад").performClick()
        ui.onNodeWithText("В избранном пока нет товаров").assertExists()
        ui.onNodeWithText("Главная").performClick()
        search.assertTextContains("Oversize")
        add.assertIsOff()
    }

    @Test fun shirtNeedsExplicitSizeAndShoesWithoutSizesCannotBeAdded() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost() } }
        ui.onNodeWithText("Продолжить в деморежиме").performScrollTo().performClick()
        ui.onNodeWithText("Классическая рубашка").performClick()
        val button = ui.onNodeWithText("В корзину")
        button.assertIsNotEnabled()
        ui.onNodeWithText("L").performScrollTo().performClick()
        button.assertIsEnabled()
        ui.onNodeWithContentDescription("Назад").performScrollTo().performClick()
        ui.onNodeWithText("Обувь").performClick()
        ui.onNodeWithText("Кроссовки").performClick()
        ui.onNodeWithText("Нет данных о размерах").assertExists()
        button.assertIsNotEnabled()
    }
}
