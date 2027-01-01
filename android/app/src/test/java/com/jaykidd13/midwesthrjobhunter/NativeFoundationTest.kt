package com.jaykidd13.midwesthrjobhunter

import org.junit.Assert.assertEquals
import org.junit.Test

class NativeFoundationTest {
    @Test
    fun releaseVersionMatchesGradleConfiguration() {
        assertEquals("0.1.0", BuildConfig.VERSION_NAME)
    }
}
