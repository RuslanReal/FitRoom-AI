package com.fitroom.ai

import android.graphics.Bitmap
import android.net.Uri
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.fitroom.ai.ai.*
import com.fitroom.ai.data.repository.LocalProductRepository
import com.fitroom.ai.navigation.FitRoomNavHost
import com.fitroom.ai.ui.screens.TryOnScreen
import com.fitroom.ai.ui.screens.TryOnResultScreen
import com.fitroom.ai.ui.theme.FitRoomAITheme
import androidx.compose.runtime.*
import androidx.compose.foundation.layout.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import com.fitroom.ai.ui.screens.AiStylistScreen
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w412dp-h917dp")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AiFlowTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()
    private fun click(text: String) = ui.onNodeWithText(text).performScrollTo().performClick()
    private fun back() = ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }

    @Test fun profileStylistSuggestionsAndUnavailableRecommendationsReturnToProfile() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost("profile") } }
        click("Подберите образ по фото и предпочтениям")
        ui.waitUntil(10000) { ui.onAllNodesWithText("Что надеть на собеседование?").fetchSemanticsNodes().isNotEmpty() }
        click("Что надеть на собеседование?")
        ui.onNodeWithContentDescription("Спросите о стиле...").assertTextContains("Что надеть на собеседование?")
        ui.onNodeWithContentDescription("Отправить запрос").performClick()
        ui.waitUntil(10000) { ui.onAllNodesWithText("AI-сервис пока не подключён").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("AI-сервис пока не подключён").assertExists()
        click("Посмотреть рекомендации →")
        ui.onNodeWithText("Рекомендации ещё не созданы").assertExists()
        back()
        ui.onNodeWithText("Персональный помощник").assertExists()
        back()
        ui.onNodeWithText("Мой аккаунт").assertExists()
        click("Подберите образ по фото и предпочтениям")
        ui.onNodeWithContentDescription("Спросите о стиле...").assertTextContains("Что надеть на собеседование?")
        ui.onNodeWithContentDescription("История чатов").performClick()
        ui.onNodeWithText("Новый чат").performClick()
        ui.onNodeWithText("AI-сервис пока не подключён").assertDoesNotExist()
        ui.onNodeWithContentDescription("История чатов").performClick()
        ui.onAllNodesWithText("Что надеть на собеседование?").onFirst().performClick()
        ui.onNodeWithText("AI-сервис пока не подключён").assertExists()
        back()
        click("История AI-примерок")
        ui.waitUntil(10000) { ui.onAllNodesWithText("Создать первую примерку").fetchSemanticsNodes().isNotEmpty() }
        ui.onNodeWithText("Создать первую примерку").performClick()
        ui.onNodeWithText("Выбрать одежду").assertExists()
    }

    @Test fun stylistComposerTracksAvailableBottomWhileHeaderStaysFixed() {
        var height by mutableStateOf(680.dp)
        val session = AiSession(null, { null })
        ui.setContent {
            FitRoomAITheme {
                Box(Modifier.height(height).fillMaxWidth().consumeWindowInsets(WindowInsets.safeDrawing).testTag("viewport")) {
                    AiStylistScreen(session, {}, {})
                }
            }
        }
        val title = ui.onNodeWithText("Персональный помощник")
        val titleTop = title.getUnclippedBoundsInRoot().top
        val field = ui.onNodeWithContentDescription("Спросите о стиле...")
        fun checkPlacement() {
            val bounds = field.assertIsDisplayed().getUnclippedBoundsInRoot()
            val bottom = ui.onNodeWithTag("viewport").getUnclippedBoundsInRoot().bottom
            assertEquals(8f, (bottom - bounds.bottom).value, 1f)
            assertEquals(titleTop, title.assertIsDisplayed().getUnclippedBoundsInRoot().top)
            for (label in listOf("Добавить фотографию", "Отправить запрос")) {
                val button = ui.onNodeWithContentDescription(label).assertIsDisplayed().getUnclippedBoundsInRoot()
                assertEquals((bounds.top + bounds.bottom).value / 2, (button.top + button.bottom).value / 2, 1f)
            }
        }
        checkPlacement()
        ui.runOnIdle { height = 350.dp }
        checkPlacement()
        field.performTextInput("Повседневный образ")
        ui.onNodeWithContentDescription("Отправить запрос").performClick()
        ui.onNodeWithText("Посмотреть рекомендации →").assertIsDisplayed()
        checkPlacement()
        ui.runOnIdle { height = 680.dp }
        checkPlacement()
    }

    @Test fun detailsPassProductAndCatalogSelectionOnlyChangesTryOn() {
        ui.setContent { FitRoomAITheme { FitRoomNavHost("catalog") } }
        ui.onNodeWithText("Худи Oversize").performClick()
        ui.onNodeWithText("Примерить с AI", substring = true).performScrollTo().performClick()
        ui.onNodeWithText("Худи Oversize").assertExists()
        ui.onNodeWithText("Добавить фотографию").assertExists()
        click("Начать AI-примерку")
        ui.onNodeWithText("Сначала выберите свою фотографию").assertExists()
        click("Выбрать другую одежду")
        ui.onNodeWithText("Классическая рубашка").performClick()
        ui.onNodeWithText("Классическая рубашка").assertExists()
        back()
        ui.onNodeWithText("Товар").assertExists()
        ui.onNodeWithText("Худи Oversize").assertExists()
    }

    @Test fun localPreviewSelectionCancellationReplacementValidationAndRemoval() {
        val first = Uri.parse("content://selected/first")
        val second = Uri.parse("content://selected/second")
        val session = TryOnWorkflow(FittingStore(java.io.File(ui.activity.cacheDir,"preview")),null) { uri ->
            if (uri == first || uri == second) Bitmap.createBitmap(40, 60, Bitmap.Config.ARGB_8888)
            else throw SecurityException()
        }
        ui.setContent {
            FitRoomAITheme {
                TryOnScreen(session, {}, {}, {})
            }
        }
        ui.runOnIdle { session.picked(first) }
        fun awaitPhoto() = ui.waitUntil(10000) {
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
            session.photo is PhotoState.Selected
        }
        awaitPhoto()
        ui.onNodeWithContentDescription("До").assertExists()
        click("Начать AI-примерку")
        ui.onNodeWithText("Сначала выберите товар").assertExists()
        ui.runOnIdle {
            session.picked(null)
            assertEquals(first, (session.photo as PhotoState.Selected).uri)
            session.select(LocalProductRepository.products.first().id)
            session.picked(second)
        }
        awaitPhoto()
        ui.runOnIdle {
            assertEquals(second, (session.photo as PhotoState.Selected).uri)
            assertEquals(FitStage.Ready, session.stage)
        }
        click("Начать AI-примерку")
        ui.onNodeWithText("Примерочная недоступна в этой сборке.").assertExists()
        click("Удалить фото")
        ui.onNodeWithText("Добавить фотографию").assertExists()
        ui.runOnIdle { session.picked(Uri.parse("content://revoked/image")) }
        ui.onNodeWithText("Не удалось открыть фото. Выберите JPG или PNG заново.").assertExists()
        ui.runOnIdle { assertEquals(PhotoState.Error, session.photo) }
    }
}
