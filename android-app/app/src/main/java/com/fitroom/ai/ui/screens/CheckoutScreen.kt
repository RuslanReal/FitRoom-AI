package com.fitroom.ai.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.data.model.*
import com.fitroom.ai.data.repository.ShoppingState
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*

@Composable
internal fun CheckoutScreen(cart: ShoppingState, form: CheckoutForm, edit: (CheckoutForm) -> Unit,
                            confirming: Boolean, confirm: () -> Unit, back: () -> Unit) {
    var validate by rememberSaveable { mutableStateOf(false) }
    val focus = LocalFocusManager.current
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding().imePadding()
        .verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            BackButton(back)
            ShopText(stringResource(R.string.checkout_title), 21, true)
        }
        Gap(20)
        if (cart.cart.isEmpty()) {
            ShopText(stringResource(R.string.empty_cart), 14, color = TextSecondary)
            return@Column
        }
        ShopText(stringResource(R.string.recipient), 17, true)
        Gap(14)
        CheckoutField(R.string.full_name, R.string.full_name_hint, form.fullName, { edit(form.copy(fullName = it)) },
            invalid = validate && !form.nameValid, errorId = R.string.full_name_hint)
        Gap(12)
        CheckoutPhoneField(form.phone, { edit(form.copy(phone = it)) }, validate && !form.phoneValid)
        Gap(28)
        ShopText(stringResource(R.string.shipping), 17, true)
        Gap(14)
        CheckoutField(R.string.delivery_address, R.string.address_hint, form.address, { edit(form.copy(address = it)) },
            invalid = validate && form.address.isBlank(), errorId = R.string.address_error, last = true)
        Gap(28)
        ShopText(stringResource(R.string.payment_method), 17, true)
        Gap(16)
        val shape = RoundedCornerShape(10.dp)
        val border = Color(0xFFE0E0E0)
        Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            PaymentMethod.entries.forEach { method ->
                val active = form.payment == method
                Row(Modifier.fillMaxWidth().clip(shape).background(Surface).border(1.dp, border, shape)
                    .selectable(active, enabled = !confirming, role = Role.RadioButton) { edit(form.copy(payment = method)) }
                    .heightIn(min = 43.dp).padding(horizontal = 13.dp), verticalAlignment = Alignment.CenterVertically) {
                    Spacer(Modifier.size(18.dp).background(if (active) Primary else Surface, CircleShape)
                        .border(1.dp, if (active) Primary else border, CircleShape))
                    Spacer(Modifier.width(13.dp))
                    ShopText(stringResource(if (method == PaymentMethod.CARD) R.string.bank_card else R.string.pay_on_receipt), 14, active)
                }
            }
        }
        Gap(30)
        ShopText(stringResource(R.string.your_order), 17, true)
        Gap(16)
        val total = priceLabel(cart.subtotal)
        Column(Modifier.fillMaxWidth().background(SurfaceSubtle, RoundedCornerShape(12.dp)).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row {
                ShopText(pluralStringResource(R.plurals.product_count, cart.itemCount.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(),
                    cart.itemCount), 13, color = TextSecondary, modifier = Modifier.weight(1f))
                ShopText(total, 14)
            }
            ShopText(stringResource(R.string.delivery_separate), 12, color = TextSecondary)
            Row {
                ShopText(stringResource(R.string.goods_total), 14, true, modifier = Modifier.weight(1f))
                ShopText(total, 15, true, Primary)
            }
        }
        Gap(24)
        ShopAction(stringResource(R.string.confirm_order), {
            focus.clearFocus()
            validate = true
            if (form.valid) confirm()
        }, height = 54, size = 15, enabled = !confirming)
        Gap(12)
        ShopText(stringResource(R.string.demo_order_note), 12, color = TextSecondary)
    }
}

@Composable
internal fun CheckoutPhoneField(phone: String, edit: (String) -> Unit, invalid: Boolean) {
    // The prefix and punctuation exist only in the display; the IME edits national digits.
    val digits = phone.removePrefix("+7")
    var value by remember { mutableStateOf(TextFieldValue(digits, TextRange(digits.length))) }
    var focused by remember { mutableStateOf(false) }
    val label = stringResource(R.string.phone_number)
    val message = stringResource(R.string.phone_error)
    ShopText(label, 13, true)
    Gap(6)
    BasicTextField(value, { proposed ->
        value = normalizePhoneEdit(value, proposed)
        edit(if (value.text.isEmpty()) "" else "+7${value.text}")
    }, Modifier.fillMaxWidth().onFocusChanged { focused = it.isFocused }.semantics {
        contentDescription = label
        if (invalid) error(message)
    }, singleLine = true, textStyle = shopStyle(14).copy(color = TextPrimary),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone, imeAction = ImeAction.Next),
        visualTransformation = if (focused || value.text.isNotEmpty()) CheckoutPhoneMask else VisualTransformation.None,
        decorationBox = { input ->
            Box(Modifier.fillMaxWidth().heightIn(min = 48.dp).background(Surface, RoundedCornerShape(10.dp))
                .padding(horizontal = 15.dp), contentAlignment = Alignment.CenterStart) {
                if (!focused && value.text.isEmpty()) ShopText(stringResource(R.string.phone_hint), 14, color = TextSecondary)
                input()
            }
        })
    if (invalid) ShopText(message, 12, color = MaterialTheme.colorScheme.error)
}

@Composable
private fun CheckoutField(labelId: Int, hint: Int, value: String, edit: (String) -> Unit,
                          type: KeyboardType = KeyboardType.Text, invalid: Boolean, errorId: Int, last: Boolean = false) {
    val label = stringResource(labelId)
    val message = stringResource(errorId)
    val focus = LocalFocusManager.current
    ShopText(label, 13, true)
    Gap(6)
    BasicTextField(value, edit, Modifier.fillMaxWidth().semantics {
        contentDescription = label
        if (invalid) error(message)
    }, singleLine = true, textStyle = shopStyle(14).copy(color = TextPrimary),
        keyboardOptions = KeyboardOptions(keyboardType = type, imeAction = if (last) ImeAction.Done else ImeAction.Next),
        keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
        decorationBox = { input ->
            Box(Modifier.fillMaxWidth().heightIn(min = 48.dp).background(Surface, RoundedCornerShape(10.dp))
                .padding(horizontal = 15.dp), contentAlignment = Alignment.CenterStart) {
                if (value.isEmpty()) ShopText(stringResource(hint), 14, color = TextSecondary)
                input()
            }
        })
    if (invalid) ShopText(message, 12, color = MaterialTheme.colorScheme.error)
}
