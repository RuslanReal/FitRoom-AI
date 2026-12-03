package com.fitroom.ai

import android.app.Application
import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.compose.runtime.*
import com.fitroom.ai.data.model.CheckoutForm
import com.fitroom.ai.data.repository.CheckoutResult
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import com.fitroom.ai.data.repository.CartKey
import com.fitroom.ai.data.repository.ShoppingRepository

class FitRoomApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        com.fitroom.ai.data.repository.LocalProductRepository.load(this)
    }
    private val historyDb by lazy { androidx.room.Room.databaseBuilder(
        this, com.fitroom.ai.ai.history.ChatDatabase::class.java, "stylist-history.db").build() }
    internal val fittingHistory by lazy { com.fitroom.ai.ai.history.FittingHistory(historyDb,
        java.io.File(noBackupFilesDir, "saved-fittings")) }
    internal val chatHistory by lazy { com.fitroom.ai.ai.history.ChatHistory(historyDb,
        java.io.File(noBackupFilesDir, "stylist-photos")) }
    internal val shopping by lazy { ShoppingRepository(getSharedPreferences("shopping_v1", Context.MODE_PRIVATE)) }
}

internal class ShoppingViewModel(private val repository: ShoppingRepository) : ViewModel() {
    val state = repository.state
    val orders = repository.orders
    fun toggleFavorite(id: String) = repository.toggleFavorite(id)
    fun add(id: String, size: String?) = repository.add(id, size)
    fun decrement(key: CartKey) = repository.decrement(key)
    fun remove(key: CartKey) = repository.remove(key)

    var draft by mutableStateOf(CheckoutForm())
        private set
    var confirming by mutableStateOf(false)
        private set
    var checkoutResult by mutableStateOf<CheckoutResult?>(null)
        private set

    fun editDraft(value: CheckoutForm) { if (!confirming) draft = value }
    fun dismissCheckoutResult() { checkoutResult = null }

    fun confirmCheckout() {
        if (confirming || checkoutResult != null) return
        val form = draft
        confirming = true
        viewModelScope.launch {
            try {
                val result = withContext(Dispatchers.IO) { repository.createDemoOrder(form) }
                if (result == CheckoutResult.CREATED) draft = CheckoutForm()
                checkoutResult = result
            } finally {
                confirming = false
            }
        }
    }
}
