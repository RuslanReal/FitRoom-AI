package com.fitroom.ai.data.model

import androidx.annotation.DrawableRes

internal data class Product(
    val id: String,
    val name: String,
    val priceKzt: Int,
    @DrawableRes val photo: Int,
    val category: Category, val currency: String, val gender: String, val colors: List<String>,
    val sizes: List<String>, val sizeMode: String, val material: String, val styles: List<String>,
    val seasons: List<String>, val purpose: List<String>, val image: String, val description: String,
    val initialSize: String? = null
) {
    fun accepts(size: String?) = if (sizeMode == "none") size.isNullOrEmpty() else size in sizes
}

internal enum class Category(val label: String) {
    tops("Футболки и поло"), shirts("Рубашки"), sweatshirts("Худи и свитшоты"),
    bottoms("Брюки и джинсы"), outerwear("Верхняя одежда"), shoes("Обувь"), accessories("Аксессуары")
}
