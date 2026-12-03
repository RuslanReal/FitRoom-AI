package com.fitroom.ai.data.repository

import android.content.SharedPreferences
import com.fitroom.ai.data.model.CheckoutForm
import com.fitroom.ai.data.model.DemoOrder
import com.fitroom.ai.data.model.OrderLine
import com.fitroom.ai.data.model.PaymentMethod
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal data class CartKey(val productId: String, val size: String)
internal enum class CheckoutResult { CREATED, INVALID_FORM, EMPTY_CART, SAVE_FAILED }

internal data class ShoppingState(
    val favorites: Set<String> = emptySet(),
    val cart: Map<CartKey, Int> = emptyMap()
) {
    val itemCount get() = cart.values.sumOf { it.toLong() }
    val subtotal get() = cart.entries.sumOf { (key, quantity) ->
        LocalProductRepository.byId.getValue(key.productId).priceKzt.toLong() * quantity
    }
}

internal class ShoppingRepository(private val prefs: SharedPreferences) {
    private val products = LocalProductRepository.byId
    private val mutableState = MutableStateFlow(load())
    val state = mutableState.asStateFlow()
    // The receipts in shopping_v1 remain the only order store. Decode off the UI thread
    // when history is observed, including receipts created before timestamps existed.
    private val receiptRevision = MutableStateFlow(0L)
    val orders = receiptRevision.map {
        prefs.all.asSequence().filter { it.key.startsWith(RECEIPT_PREFIX) }
            .map { (key, raw) -> decodeReceipt(key.removePrefix(RECEIPT_PREFIX), raw as? String) }
            .sortedWith(compareByDescending<DemoOrder> { it.createdAt }.thenBy { it.id })
            .toList()
    }.flowOn(Dispatchers.IO)

    fun toggleFavorite(id: String) = update { old ->
        if (id !in products) old else old.copy(favorites =
            if (id in old.favorites) old.favorites - id else old.favorites + id)
    }

    fun add(id: String, size: String?) {
        if (products[id]?.accepts(size) != true) return
        val key = CartKey(id, size.orEmpty())
        update { old ->
            val quantity = old.cart[key] ?: 0
            if (quantity == Int.MAX_VALUE) old else old.copy(cart = old.cart + (key to quantity + 1))
        }
    }

    fun decrement(key: CartKey) = update { old ->
        val quantity = old.cart[key] ?: return@update old
        if (quantity <= 1) old else old.copy(cart = old.cart + (key to quantity - 1))
    }

    fun remove(key: CartKey) = update { it.copy(cart = it.cart - key) }

    // Called on the IO dispatcher. Receipt and cart are persisted in the same edit.
    @Synchronized
    fun createDemoOrder(form: CheckoutForm): CheckoutResult {
        val current = mutableState.value
        if (current.cart.isEmpty()) return CheckoutResult.EMPTY_CART
        if (!form.valid) return CheckoutResult.INVALID_FORM
        val lines = JSONArray()
        current.cart.forEach { (key, qty) ->
            lines.put(JSONObject().put("product", key.productId).put("size", key.size)
                .put("quantity", qty).put("unitPriceKzt", products.getValue(key.productId).priceKzt))
        }
        val receipt = JSONObject().put("createdAt", System.currentTimeMillis()).put("items", lines).put("subtotalKzt", current.subtotal)
            .put("paymentChoice", form.payment.name)
        val saved = prefs.edit().putString("$RECEIPT_PREFIX${UUID.randomUUID()}", receipt.toString())
            .putString("cart", "[]").commit()
        if (!saved) return CheckoutResult.SAVE_FAILED
        mutableState.value = current.copy(cart = emptyMap())
        receiptRevision.value++
        return CheckoutResult.CREATED
    }

    @Synchronized
    private fun update(transform: (ShoppingState) -> ShoppingState) {
        val next = transform(mutableState.value)
        if (next == mutableState.value) return
        val lines = JSONArray()
        next.cart.forEach { (key, qty) -> lines.put(JSONArray().put(key.productId).put(key.size).put(qty)) }
        prefs.edit().putStringSet("favorites", next.favorites).putString("cart", lines.toString()).apply()
        mutableState.value = next
    }

    private fun load(): ShoppingState {
        val ids = prefs.getStringSet("favorites", emptySet()).orEmpty().intersect(products.keys)
        val lines = runCatching { JSONArray(prefs.getString("cart", "[]")) }.getOrElse { JSONArray() }
        val cart = buildMap {
            for (i in 0 until lines.length()) {
                val line = lines.optJSONArray(i) ?: continue
                val key = CartKey(line.optString(0), line.optString(1))
                val qty = line.optInt(2)
                if (qty > 0 && products[key.productId]?.accepts(key.size) == true) put(key, qty)
            }
        }
        return ShoppingState(ids, cart)
    }
}

private const val RECEIPT_PREFIX = "demo_order_"

private fun decodeReceipt(id: String, raw: String?): DemoOrder {
    val json = raw?.let { runCatching { JSONObject(it) }.getOrNull() } ?: JSONObject()
    val array = json.optJSONArray("items")
    val items = List(array?.length() ?: 0) { i ->
        val item = array?.optJSONObject(i)
        OrderLine(item?.optString("product").orEmpty(), item?.optString("size")?.takeIf(String::isNotBlank),
            item?.optInt("quantity", -1)?.takeIf { it > 0 }, item?.optLong("unitPriceKzt", -1)?.takeIf { it >= 0 })
    }
    return DemoOrder(id, json.optLong("createdAt", -1).takeIf { it >= 0 }, items,
        json.optLong("subtotalKzt", -1).takeIf { it >= 0 },
        PaymentMethod.entries.find { it.name == json.optString("paymentChoice") })
}
