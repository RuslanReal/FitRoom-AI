package com.fitroom.ai.data.model

internal data class OrderLine(val productId: String, val size: String?, val quantity: Int?, val unitPriceKzt: Long?)

internal data class DemoOrder(
    val id: String,
    val createdAt: Long?,
    val items: List<OrderLine>,
    val subtotalKzt: Long?,
    val payment: PaymentMethod?
) {
    val count: Long? get() = if (items.isEmpty() || items.any { it.quantity == null }) null
        else items.sumOf { it.quantity!!.toLong() }
}
