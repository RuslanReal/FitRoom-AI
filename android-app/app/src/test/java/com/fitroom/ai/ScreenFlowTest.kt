package com.fitroom.ai

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import com.fitroom.ai.navigation.CATALOG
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
class ScreenFlowTest {
    @get:Rule val ui = createComposeRule()

    @Test fun registrationValidatesAndReturnsToLoginWithoutSigningIn() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost() } }
        fun click(text: String) = ui.onNodeWithText(text).performScrollTo().performClick()
        fun enter(label: String, text: String) = ui.onNodeWithContentDescription(label)
            .performScrollTo().performTextInput(text)
        click("Зарегистрироваться")
        click("Зарегистрироваться")
        ui.onNodeWithText("Введите корректный адрес почты").assertExists()
        ui.onNodeWithText("Примите условия использования").assertExists()
        enter("Имя", "Alex")
        enter("Электронная почта", "user@example.com")
        enter("Пароль", "abcdefgh")
        enter("Подтверждение пароля", "abcdefg")
        ui.onNodeWithText("Пароли не совпадают").assertExists()
        enter("Подтверждение пароля", "h")
        click("Я принимаю условия использования")
        click("Зарегистрироваться")
        ui.onNodeWithText("Регистрация пока недоступна").assertIsDisplayed()
        ui.onNodeWithText("OK", ignoreCase = true).performClick()
        ui.onNodeWithText("Уже есть аккаунт?", substring = true).performScrollTo().performClick()
        ui.onNodeWithText("Войти").assertExists()
    }

    @Test fun catalogFiltersAndRestoresQueryAfterProductDetails() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost(CATALOG) } }
        ui.onNodeWithText("Обувь").performScrollTo().performClick()
        ui.onNodeWithText("Кроссовки").assertExists()
        ui.onNodeWithText("Худи Oversize").assertDoesNotExist()
        val search = ui.onNodeWithContentDescription("Поиск товаров")
        search.performTextInput("ХОЛЩОВЫЕ")
        ui.onNodeWithText("Кеды Холщовые").performClick()
        ui.onNodeWithText("42").performScrollTo().performClick().assertIsSelected()
        ui.onNodeWithContentDescription("Назад").performScrollTo().performClick()
        search.performTextClearance()
        val longQuery = "длинный запрос ".repeat(12) + "конец"
        search.performTextInput(longQuery)
        search.assertTextContains(longQuery)
        search.performTextClearance()
        search.performTextInput("oversize")
        ui.onNodeWithText("Товары не найдены").assertExists()
        ui.onNodeWithText("Все").performScrollTo().performClick()
        ui.onNodeWithText("Худи Oversize").performClick()
        ui.onNodeWithText("M").assertIsSelected()
        ui.onNodeWithText("XL").performScrollTo().performClick().assertIsSelected()
        ui.onNodeWithContentDescription("Назад").performScrollTo().performClick()
        search.assertTextContains("oversize")
        ui.onNodeWithText("Классическая рубашка").assertDoesNotExist()
    }
}
