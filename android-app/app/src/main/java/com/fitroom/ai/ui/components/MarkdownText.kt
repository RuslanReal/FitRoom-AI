package com.fitroom.ai.ui.components

import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.ParagraphStyle
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextIndent
import androidx.compose.ui.unit.sp
import com.fitroom.ai.ui.theme.TextPrimary

@Composable
internal fun MarkdownText(text: String, modifier: Modifier = Modifier) {
    Text(remember(text) { formatMarkdown(text) }, modifier, color = TextPrimary, style = shopStyle(13))
}

private val heading = Regex("""^(#{1,6})[ \t]+(?=\S)""")
private val listItem = Regex("""^([ \t]*)([-+*]|\d{1,9}[.)])[ \t]+(?=\S)""")
private val strong = SpanStyle(fontWeight = FontWeight.SemiBold)
private val italic = SpanStyle(fontStyle = FontStyle.Italic)

internal fun formatMarkdown(source: String): AnnotatedString = buildAnnotatedString {
    val lines = source.lines()
    lines.forEachIndexed { index, line ->
        val start = length
        val title = heading.find(line)
        val item = listItem.find(line)
        when {
            title != null -> {
                appendInline(line.substring(title.value.length))
                addStyle(strong, start, length)
            }
            item != null -> {
                val (indent, marker) = item.destructured
                append(indent)
                append(if (marker.first().isDigit()) marker.dropLast(1) + ". " else "• ")
                appendInline(line.substring(item.value.length))
            }
            else -> appendInline(line)
        }
        if (index < lines.lastIndex) append('\n')
        if (item != null) addStyle(ParagraphStyle(textIndent = TextIndent(restLine = 16.sp)), start, length)
    }
}

private data class Marker(val char: Char, val pos: Int, val width: Int)
private data class StyledRange(val start: Int, val end: Int, val style: SpanStyle)

// Match before rendering: unmatched delimiters are always emitted literally.
private fun AnnotatedString.Builder.appendInline(line: String) {
    val stack = ArrayDeque<Marker>()
    val omit = BooleanArray(line.length)
    val spans = mutableListOf<StyledRange>()
    var i = 0
    while (i < line.length) {
        val char = line[i]
        if (char == '\\' && line.getOrNull(i + 1) in listOf('*', '_', '\\')) {
            omit[i] = true
            i += 2
            continue
        }
        if (char != '*' && char != '_') { i++; continue }
        val start = i
        while (i < line.length && line[i] == char) i++
        if (i - start > 3) continue
        val before = line.getOrNull(start - 1)
        val after = line.getOrNull(i)
        if (char == '_' && before?.isLetterOrDigit() == true && after?.isLetterOrDigit() == true) continue
        var pos = start
        if (before != null && !before.isWhitespace()) {
            while (pos < i) {
                val open = stack.lastOrNull() ?: break
                if (open.char != char || open.width > i - pos) break
                stack.removeLast()
                omit.fill(true, open.pos, open.pos + open.width)
                omit.fill(true, pos, pos + open.width)
                spans += StyledRange(open.pos + open.width, pos, if (open.width == 2) strong else italic)
                pos += open.width
            }
        }
        if (after != null && !after.isWhitespace()) {
            while (pos < i) {
                val width = minOf(2, i - pos)
                stack.addLast(Marker(char, pos, width))
                pos += width
            }
        }
    }
    val offsets = IntArray(line.length + 1)
    line.forEachIndexed { index, c ->
        offsets[index] = length
        if (!omit[index]) append(c)
    }
    offsets[line.length] = length
    spans.forEach { addStyle(it.style, offsets[it.start], offsets[it.end]) }
}
