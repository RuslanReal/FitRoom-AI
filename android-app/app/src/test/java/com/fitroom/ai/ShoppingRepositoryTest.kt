package com.fitroom.ai

import android.content.Context
import com.fitroom.ai.data.repository.*
import com.fitroom.ai.data.model.CheckoutForm
import org.json.JSONObject
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ShoppingRepositoryTest {
    @org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
    @Test fun productScreensReceiveBundledPhotosOrTheExpectedCategoryPlaceholder() {
        val resources = RuntimeEnvironment.getApplication().resources
        val awaitingPhotos = setOf("shirt_oxford", "coat_wool", "jacket_parka")
        for (product in LocalProductRepository.products) {
            val selected = resources.getResourceEntryName(product.photo)
            if (product.id in awaitingPhotos && selected == "placeholder_${product.category.name}") continue
            assertEquals(product.id, product.image, selected)
            val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
            android.graphics.BitmapFactory.decodeResource(resources, product.photo, bounds)
            assertEquals(product.id, 1024, bounds.outWidth)
            assertEquals(product.id, 1024, bounds.outHeight)
        }
    }
    @Test fun packagedCatalogAndLegacyProductsMatchSharedSource() {
        val assets = RuntimeEnvironment.getApplication().assets.open("products.json").use { it.readBytes() }
        val shared = listOf("../../shared/catalog/products.json", "../shared/catalog/products.json")
            .map { java.io.File(it) }.first { it.isFile }
        assertArrayEquals(shared.readBytes(), assets)
        val products = LocalProductRepository.products
        assertEquals(50, products.size)
        assertEquals(50, products.distinctBy { it.id }.size)
        assertEquals(mapOf("hoodie" to 18990, "shirt" to 12990, "trousers" to 15990, "sneakers" to 24990),
            products.take(4).associate { it.id to it.priceKzt })
        assertTrue(products.all { it.priceKzt >= 0 && it.currency == "KZT" && it.photo != 0 })
        val corrupted = JSONObject(assets.decodeToString())
        corrupted.getJSONArray("products").getJSONObject(1).put("id", "hoodie")
        assertThrows(IllegalArgumentException::class.java) { LocalProductRepository.parse(corrupted.toString()) { _, _ -> 1 } }
    }

    @Test fun shoesAndSizelessAccessoryPersistAlongsideLegacyCart() {
        prefs.edit().putString("cart", """[["hoodie","M",1]]""").putStringSet("favorites", setOf("shirt")).commit()
        val repo = ShoppingRepository(prefs)
        repo.add("acc_tote", null)
        repo.add("shoe_canvas", "42")
        repo.add("shoe_canvas", "M")
        repo.toggleFavorite("acc_tote")
        val restored = ShoppingRepository(prefs).state.value
        assertEquals(setOf("shirt", "acc_tote"), restored.favorites)
        assertEquals(3L, restored.itemCount)
        assertEquals(29970L, restored.subtotal)
        assertEquals(1, restored.cart[CartKey("acc_tote", "")])
    }
    private val prefs get() = RuntimeEnvironment.getApplication().getSharedPreferences("test_store", Context.MODE_PRIVATE)

    @Test fun demoCheckoutCommitsOnceForCurrentCartWithoutContactData() {
        val repo = ShoppingRepository(prefs)
        val form = CheckoutForm("Anna Test", "+7 (700) 000-00-00", "Demo street 1")
        assertEquals(CheckoutResult.EMPTY_CART, repo.createDemoOrder(form))
        repo.toggleFavorite("shirt")
        repo.add("shirt", "S")
        repo.add("hoodie", "M")
        repo.add("hoodie", "M")
        for (invalid in listOf(form.copy(fullName = " "), form.copy(phone = "123"), form.copy(address = " "))) {
            assertEquals(CheckoutResult.INVALID_FORM, repo.createDemoOrder(invalid))
            assertEquals(50970L, repo.state.value.subtotal)
        }
        assertEquals(CheckoutResult.CREATED, repo.createDemoOrder(form))
        assertEquals(CheckoutResult.EMPTY_CART, repo.createDemoOrder(form))
        val record = prefs.all.filterKeys { it.startsWith("demo_order_") }.values.single() as String
        val receipt = JSONObject(record)
        assertEquals(50970L, receipt.getLong("subtotalKzt"))
        assertEquals(2, receipt.getJSONArray("items").length())
        assertFalse(listOf(form.fullName, form.phone, form.address).any(record::contains))
        val history = runBlocking { ShoppingRepository(prefs).orders.first() }.single()
        assertNotNull(history.createdAt)
        assertEquals(3L, history.count)
        assertEquals(50970L, history.subtotalKzt)
        assertEquals(ShoppingState(favorites = setOf("shirt")), ShoppingRepository(prefs).state.value)
    }

    @Test fun historyReadsReceiptsInDateOrderWithoutRepricingOrRewritingLegacyData() = runBlocking {
        val repo = ShoppingRepository(prefs)
        assertTrue(repo.orders.first().isEmpty())
        val old = """{"items":[{"product":"hoodie","size":"XL","quantity":2,"unitPriceKzt":700},{"product":"removed","size":"S","quantity":1,"unitPriceKzt":30}],"subtotalKzt":1430,"paymentChoice":"ON_RECEIPT"}"""
        prefs.edit().putString("demo_order_old", old)
            .putString("demo_order_newer", """{"createdAt":200,"items":[]}""")
            .putString("demo_order_earlier", """{"createdAt":100}""")
            .putString("demo_order_unreadable", "{").commit()
        val orders = ShoppingRepository(prefs).orders.first()
        assertEquals(listOf("newer", "earlier", "old", "unreadable"), orders.map { it.id })
        val legacy = orders[2]
        assertNull(legacy.createdAt)
        assertEquals(1430L, legacy.subtotalKzt)
        assertEquals(3L, legacy.count)
        assertEquals(700L, legacy.items.first().unitPriceKzt)
        assertEquals("removed", legacy.items.last().productId)
        assertNull(orders.last().subtotalKzt)
        assertEquals(old, prefs.getString("demo_order_old", null))
    }

    @Test fun sameSizeMergesDifferentSizesStaySeparateAndTotalsSurviveReopening() {
        val repo = ShoppingRepository(prefs)
        val medium = CartKey("hoodie", "M")
        val large = CartKey("hoodie", "L")
        repo.toggleFavorite("hoodie")
        repo.add("hoodie", "M")
        repo.add("hoodie", "M")
        repo.add("hoodie", "L")
        assertEquals(mapOf(medium to 2, large to 1), repo.state.value.cart)
        assertEquals(56970L, repo.state.value.subtotal)
        val reopened = ShoppingRepository(prefs)
        assertEquals(repo.state.value, reopened.state.value)
        reopened.toggleFavorite("hoodie")
        reopened.decrement(medium)
        assertEquals(37980L, reopened.state.value.subtotal)
        reopened.remove(large)
        assertEquals(18990L, reopened.state.value.subtotal)
        reopened.remove(medium)
        assertEquals(ShoppingState(), ShoppingRepository(prefs).state.value)
    }

    @Test fun missingUnknownAndUnconfirmedSizesCannotBeAdded() {
        val repo = ShoppingRepository(prefs)
        repo.add("shirt", null)
        repo.add("hoodie", "XXXL")
        repo.add("trousers", "M")
        repo.add("unknown", "M")
        assertEquals(ShoppingState(), repo.state.value)
    }
}
