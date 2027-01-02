package com.cocvision.demo

import android.os.Handler
import android.os.Looper
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

object Update {
    const val PAGE = "https://github.com/yidijimao233/zhenyan/releases/latest"
    private val TAG = Regex("/yidijimao233/zhenyan/releases/tag/v?(\\d{1,4}(?:\\.\\d{1,4}){1,3})$")

    fun ask(done: (String?) -> Unit) {
        thread(isDaemon = true) {
            val version = try { latest() } catch (e: Throwable) { null }
            Handler(Looper.getMainLooper()).post { done(version) }
        }
    }

    private fun latest(): String? {
        val line = URL(PAGE).openConnection() as HttpURLConnection
        try {
            line.requestMethod = "HEAD"
            line.instanceFollowRedirects = false
            line.useCaches = false
            line.connectTimeout = 10_000
            line.readTimeout = 10_000
            line.setRequestProperty("User-Agent", "zhenyan")
            return line.getHeaderField("Location")?.let { TAG.find(it) }?.groupValues?.get(1)
        } finally {
            line.disconnect()
        }
    }

    fun newer(version: String): Boolean {
        fun parts(s: String) = Regex("^\\d+(\\.\\d+)*").find(s)?.value.orEmpty().split(".").map { it.toIntOrNull() ?: 0 }
        val a = parts(version); val b = parts(BuildConfig.VERSION_NAME)
        for (i in 0 until maxOf(a.size, b.size)) (a.getOrElse(i) { 0 } - b.getOrElse(i) { 0 }).let { if (it != 0) return it > 0 }
        return false
    }
}
