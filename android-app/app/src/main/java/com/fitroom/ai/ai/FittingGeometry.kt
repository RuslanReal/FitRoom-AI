package com.fitroom.ai.ai

import kotlin.math.abs
import kotlin.math.ln

internal enum class FittingGeometry(val ratio: String, val width: Int, val height: Int) {
    Square("1:1",1024,1024), Portrait23("2:3",848,1264), Landscape32("3:2",1264,848),
    Portrait34("3:4",896,1200), Landscape43("4:3",1200,896), Portrait45("4:5",928,1152),
    Landscape54("5:4",1152,928), Portrait916("9:16",768,1376), Landscape169("16:9",1376,768),
    Wide("21:9",1584,672);

    private fun distance(w: Int, h: Int) = abs(ln((w.toDouble()/h) / (width.toDouble()/height)))
    fun needsWarning(w: Int, h: Int) = distance(w,h) > ln(1.10)
    companion object {
        fun nearest(w: Int, h: Int) = entries.minBy { it.distance(w,h) }
        fun from(ratio: String) = entries.first { it.ratio == ratio }
    }
}
