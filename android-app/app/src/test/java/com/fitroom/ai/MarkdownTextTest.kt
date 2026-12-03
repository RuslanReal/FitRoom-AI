package com.fitroom.ai

import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import com.fitroom.ai.ui.components.formatMarkdown
import org.junit.Assert.*
import org.junit.Test

class MarkdownTextTest {
    @Test fun headingsListsAndMixedInlineStylesPreserveUnicodeAndParagraphs() {
        val result = formatMarkdown("## Образ 👕\n\n- **Худи за *18 990 ₸***\n2) _Белая_ рубашка\nстрока")
        assertEquals("Образ 👕\n\n• Худи за 18 990 ₸\n2. Белая рубашка\nстрока", result.text)
        fun styles(word: String) = result.text.indexOf(word).let { offset ->
            result.spanStyles.filter { it.start <= offset && it.end >= offset + word.length }.map { it.item }
        }
        assertTrue(styles("Образ").any { it.fontWeight == FontWeight.SemiBold })
        assertTrue(styles("Худи").none { it.fontStyle == FontStyle.Italic })
        assertTrue(styles("18 990 ₸").any { it.fontWeight == FontWeight.SemiBold })
        assertTrue(styles("18 990 ₸").any { it.fontStyle == FontStyle.Italic })
        assertTrue(styles("Белая").any { it.fontStyle == FontStyle.Italic })
        assertEquals(2, result.paragraphStyles.size)
    }

    @Test fun malformedDelimitersAndUnsupportedContentStayReadable() {
        val raw = "**без конца 👟\nцена_в_тенге и 2 * 3\n<img src='example'>\n****\n"
        assertEquals(raw, formatMarkdown(raw).text)
        assertEquals("*пример* и смешанный", formatMarkdown("\\*пример\\* и ***смешанный***").text)
    }

    @Test fun longAnswerWithManyIncompleteMarkersKeepsEveryLine() {
        val line = "Русский текст ₸ 👕 **открыто"
        val raw = "$line\n".repeat(1000)
        assertEquals(raw, formatMarkdown(raw).text)
    }
}
