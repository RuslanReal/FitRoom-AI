package com.fitroom.ai

import com.fitroom.ai.ai.FittingGeometry
import org.junit.Assert.*
import org.junit.Test

class FittingGeometryTest {
    @Test fun exactAndOffTableDimensions() {
        for (format in FittingGeometry.entries) {
            assertEquals(format,FittingGeometry.nearest(format.width,format.height))
            assertFalse(format.needsWarning(format.width,format.height))
        }
        assertEquals("3:4",FittingGeometry.nearest(300,400).ratio)
        assertEquals("16:9",FittingGeometry.nearest(1500,900).ratio)
        val extreme = FittingGeometry.nearest(100,1500)
        assertEquals("9:16",extreme.ratio)
        assertTrue(extreme.needsWarning(100,1500))
        assertEquals("21:9",FittingGeometry.nearest(1500,100).ratio)
    }
}
