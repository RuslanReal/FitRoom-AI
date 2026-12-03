package com.fitroom.ai.ui.screens

import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.*

internal fun normalizePhoneEdit(previous: TextFieldValue, proposed: TextFieldValue): TextFieldValue {
    val raw = proposed.text
    val digits = raw.filter { it in '0'..'9' }
    val wholeNumber = previous.selection.length == previous.text.length
    val hasPrefix = wholeNumber && (raw.trimStart().startsWith("+7") ||
        (digits.length == 11 && digits.first() in "78"))
    val skip = if (hasPrefix) 1 else 0
    val national = digits.drop(skip)
    if (national.length > 10 && !wholeNumber) return previous
    val result = national.take(10)
    if (result == raw) return proposed
    fun map(offset: Int) = (raw.take(offset).count { it in '0'..'9' } - skip).coerceIn(0, result.length)
    return TextFieldValue(result, TextRange(map(proposed.selection.start), map(proposed.selection.end)))
}

internal object CheckoutPhoneMask : VisualTransformation {
    override fun filter(text: AnnotatedString): TransformedText {
        val positions = IntArray(text.length + 1)
        val display = buildString {
            append("+7")
            text.forEachIndexed { index, digit ->
                when (index) {
                    0 -> append(" (")
                    3 -> append(") ")
                    6, 8 -> append('-')
                }
                positions[index] = length
                append(digit)
            }
            positions[text.length] = length
        }
        return TransformedText(AnnotatedString(display), object : OffsetMapping {
            override fun originalToTransformed(offset: Int) = positions[offset]
            override fun transformedToOriginal(offset: Int): Int {
                // Separators belong to the boundary between their neighbouring digits.
                return (0 until text.length).count { positions[it] < offset }
            }
        })
    }
}
