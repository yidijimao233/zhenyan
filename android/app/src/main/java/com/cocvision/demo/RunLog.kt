package com.cocvision.demo

import java.io.File
import java.io.OutputStream
import java.io.RandomAccessFile
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

internal class RunLog(private val folder: File) {
    private companion object {
        val NAMES = listOf("log.txt", "report.json")
        const val MOST = 2L * 1024 * 1024
        val PATHS = Regex("""(?:content://|file://|/storage/|/data/|/sdcard/|/mnt/)[^\s"'\\]+""")
    }

    private val files get() = NAMES.map { File(folder, it) }.filter { it.isFile && it.length() > 0 && (it.name != "report.json" || finished()) }

    fun exists() = files.isNotEmpty()

    private fun date(pattern: String) = SimpleDateFormat(pattern, Locale.CHINA).format(Date(files.maxOfOrNull { it.lastModified() } ?: 0L))
    fun time() = date("M 月 d 日 HH:mm")
    fun name() = "阵眼摆阵记录-" + date("yyyyMMdd-HHmm") + ".zip"

    private fun finished(): Boolean {
        val log = File(folder, "log.txt"); val report = File(folder, "report.json")
        return report.isFile && !(log.isFile && report.lastModified() < log.lastModified() - 1000)
    }

    fun said(): String {
        if (!finished()) return "这次没有走到最后"
        return try { clean(org.json.JSONObject(File(folder, "report.json").readText()).optString("text")).take(300) } catch (e: Exception) { "" }
    }

    private fun clean(text: String) = PATHS.replace(text) {
        val last = it.value.substringAfterLast('/')
        if (last.endsWith(".py")) "[本机]/$last" else "[本机路径]"
    }

    private fun tail(file: File): String = RandomAccessFile(file, "r").use {
        val from = maxOf(0L, it.length() - MOST)
        it.seek(from)
        val bytes = ByteArray((it.length() - from).toInt()); it.readFully(bytes)

        String(bytes, Charsets.UTF_8).let { s -> if (from > 0) s.substringAfter('\n', "") else s }
    }

    fun write(output: OutputStream, about: String) {
        val found = files
        check(found.isNotEmpty())
        ZipOutputStream(output.buffered()).use { zip ->
            fun add(name: String, text: String) { zip.putNextEntry(ZipEntry(name)); zip.write(text.toByteArray()); zip.closeEntry() }
            add("说明.txt", about + "摆阵时间：" + time() + "\n" + said() + "\n")
            for (file in found) add(file.name, clean(tail(file)))
        }
    }
}
