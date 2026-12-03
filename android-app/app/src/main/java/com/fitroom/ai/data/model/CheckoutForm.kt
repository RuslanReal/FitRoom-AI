package com.fitroom.ai.data.model

internal enum class PaymentMethod { CARD, ON_RECEIPT }

internal data class CheckoutForm(
    val fullName: String = "",
    val phone: String = "",
    val address: String = "",
    val payment: PaymentMethod = PaymentMethod.CARD
) {
    val nameValid get() = fullName.trim().split(Regex("\\s+")).count { part -> part.any(Char::isLetter) } >= 2
    val phoneValid get() = phone.trim().replace(Regex("[\\s()\\-]"), "").matches(Regex("(\\+7|7|8)[0-9]{10}"))
    val valid get() = nameValid && phoneValid && address.isNotBlank()
}
