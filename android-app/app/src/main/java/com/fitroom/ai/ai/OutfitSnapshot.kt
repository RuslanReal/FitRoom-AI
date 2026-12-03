package com.fitroom.ai.ai

import org.json.JSONArray
import org.json.JSONException
import java.util.Locale

internal data class SuggestedItem(val id: String, val name: String, val price: Int)

internal data class OutfitSnapshot(val items: List<SuggestedItem>, val total: Int, val remaining: Int?) {
    // The exact paragraphs stored by contract-2 clients, including pre-card versions.
    fun transcript(): String = buildList {
        items.forEach { add("- ${it.name} — ${money(it.price)}") }
        add("**Итого: ${money(total)}**")
        remaining?.let { add("Остаток бюджета: ${money(it)}") }
    }.joinToString("\n")

    private fun money(value: Int) = "%,d ₸".format(Locale.US, value).replace(',', ' ')
}

internal fun readOutfits(array: JSONArray): List<OutfitSnapshot> {
    if (array.length() !in 1..4) throw JSONException("invalid outfits")
    return List(array.length()) { index ->
        val row = array.getJSONObject(index)
        val entries = row.getJSONArray("items")
        if (entries.length() !in 1..8) throw JSONException("invalid items")
        val items = List(entries.length()) {
            val entry = entries.getJSONObject(it)
            val price = entry.opt("price") as? Int ?: throw JSONException("invalid price")
            if (price < 0) throw JSONException("negative price")
            SuggestedItem(entry.getString("id"), entry.getString("name"), price)
        }
        val total = row.opt("total") as? Int ?: throw JSONException("invalid total")
        if (items.distinctBy { it.id }.size != items.size || items.sumOf { it.price.toLong() } != total.toLong())
            throw JSONException("invalid outfit")
        if (!row.has("remaining")) throw JSONException("missing remainder")
        val remaining = if (row.isNull("remaining")) null else row.opt("remaining") as? Int
            ?: throw JSONException("invalid remainder")
        if (remaining != null && remaining < 0) throw JSONException("negative remainder")
        OutfitSnapshot(items, total, remaining)
    }
}
