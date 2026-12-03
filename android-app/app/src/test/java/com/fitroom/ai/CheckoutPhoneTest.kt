package com.fitroom.ai

import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import com.fitroom.ai.data.model.CheckoutForm
import com.fitroom.ai.ui.screens.CheckoutPhoneMask
import com.fitroom.ai.ui.screens.normalizePhoneEdit
import org.junit.Assert.*
import org.junit.Test

class CheckoutPhoneTest {
    @Test fun pasteFormatsNationalOrPrefixedNumberAndKeepsCursorAtEnd() {
        for (paste in listOf("7012345678", "87012345678", "+77012345678", "+7 (701) 234-56-78")) {
            val value = normalizePhoneEdit(TextFieldValue(), TextFieldValue(paste, TextRange(paste.length)))
            assertEquals("7012345678", value.text)
            assertEquals(TextRange(10), value.selection)
            assertEquals("+7 (701) 234-56-78", CheckoutPhoneMask.filter(AnnotatedString(value.text)).text.text)
        }
    }

    @Test fun maskMapsCursorAcrossPunctuationAndProtectsCountryCode() {
        val mapping = CheckoutPhoneMask.filter(AnnotatedString("7012345678")).offsetMapping
        for (i in 0..10) assertEquals(i, mapping.transformedToOriginal(mapping.originalToTransformed(i)))
        for (i in 0..4) assertEquals(0, mapping.transformedToOriginal(i))
        for (i in 7..9) assertEquals(3, mapping.transformedToOriginal(i))
        val original = TextFieldValue("7012345678", TextRange(4))
        val deleted = normalizePhoneEdit(original, TextFieldValue("701345678", TextRange(3)))
        assertEquals(TextRange(3), deleted.selection)
        val replaced = normalizePhoneEdit(deleted, TextFieldValue("7019345678", TextRange(4)))
        assertEquals("+7 (701) 934-56-78", CheckoutPhoneMask.filter(AnnotatedString(replaced.text)).text.text)
        assertEquals(TextRange(4), replaced.selection)
        assertEquals(original, normalizePhoneEdit(original, TextFieldValue("70129345678", TextRange(5))))
    }

    @Test fun prefixAloneAndPartialNumberAreNotValid() {
        for (raw in listOf("", "+7", "+7701234567")) assertFalse(CheckoutForm(phone = raw).phoneValid)
        assertTrue(CheckoutForm(phone = "+77012345678").phoneValid)
        assertEquals("", normalizePhoneEdit(TextFieldValue(), TextFieldValue("+7")).text)
    }
}
