package com.fitroom.ai.data.repository

import android.content.Context
import com.fitroom.ai.data.model.Category
import com.fitroom.ai.data.model.Product
import org.json.JSONObject

internal object LocalProductRepository {
    lateinit var products: List<Product>
        private set
    lateinit var byId: Map<String, Product>
        private set
    private var realPhotoIds = emptySet<String>()
    fun supportsFitting(id: String) = id in realPhotoIds

    fun load(context: Context) {
        try {
            products = parse(context.assets.open("products.json").bufferedReader().use { it.readText() }) { image, category ->
                fun drawable(name: String) = context.resources.getIdentifier(name, "drawable", context.packageName)
                drawable(image).takeIf { it != 0 } ?: drawable("placeholder_${category.name}").also { require(it != 0) }
            }
            byId = products.associateBy { it.id }
            realPhotoIds = products.filterNot { context.resources.getResourceEntryName(it.photo).startsWith("placeholder_") }
                .map { it.id }.toSet()
        } catch (e: Exception) { throw IllegalStateException("Ошибка загрузки каталога products.json", e) }
    }

    fun parse(source: String, photo: (String, Category) -> Int): List<Product> {
        val root = JSONObject(source)
        require(root.get("schemaVersion") == 1)
        val rows = root.getJSONArray("products")
        val seen = mutableSetOf<String>()
        require(rows.length() > 0)
        return List(rows.length()) { index ->
            val row = rows.getJSONObject(index)
            fun text(key: String) = (row.get(key) as String).also { require(it.isNotBlank() && it == it.trim()) }
            fun list(key: String): List<String> {
                val array = row.getJSONArray(key)
                return List(array.length()) { (array.get(it) as String).also { s -> require(s.isNotBlank() && s == s.trim()) } }
                    .also { require(it.distinct() == it && (key == "sizes" || it.isNotEmpty())) }
            }
            val id = text("id")
            val image = text("image")
            val identifier = Regex("[a-z][a-z0-9_]*")
            require(id.matches(identifier) && seen.add(id) && image.matches(identifier))
            val category = Category.valueOf(text("category"))
            val price = row.get("price") as Int
            val currency = text("currency")
            require(price >= 0 && currency == "KZT")
            val mode = text("sizeMode")
            val sizes = list("sizes")
            require(mode in setOf("select", "none", "unknown") && (mode == "select") == sizes.isNotEmpty())
            val initial = if (row.has("initialSize")) text("initialSize").also { require(it in sizes) } else null
            Product(id, text("name"), price, photo(image, category), category, currency, text("gender"), list("colors"),
                sizes, mode, text("material"), list("styles"), list("seasons"), list("purpose"), image, text("description"), initial)
        }
    }
}
