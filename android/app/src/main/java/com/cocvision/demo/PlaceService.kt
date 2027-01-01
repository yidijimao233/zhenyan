package com.cocvision.demo

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.accessibilityservice.GestureDescription.StrokeDescription
import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Display
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.RequiresApi
import java.nio.ByteBuffer
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

interface Hands {

    fun shot(full: Boolean): ByteArray

    fun play(text: String): Int

    fun paced(text: String): Int

    fun flow(text: String): Int

    fun hold(text: String, more: Boolean): Int

    fun size(): String
    fun stopped(): Boolean

    fun touched(): Boolean

    fun quiet(): Long

    fun resume()

    fun calm(ms: Int): Boolean

    fun done(): Int

    fun why(): String
    fun say(text: String)

    fun ask(text: String, yes: String): Boolean

    fun choose(text: String, left: String, right: String): Int

    fun mark(text: String)

    fun strict(on: Boolean)
}

class PlaceService : AccessibilityService(), Hands {

    companion object {

        @Volatile var live: PlaceService? = null
            private set

        private const val SHOT_GAP = 340L
    }

    private val main = Handler(Looper.getMainLooper())
    private val pool = Executors.newSingleThreadExecutor()
    private val job = Executors.newSingleThreadExecutor()
    private val ears = Handler(android.os.HandlerThread("cocplace-ears").apply { start() }.looper)
    private var lastShot = 0L
    @Volatile private var shared: CaptureService? = null
    private var held: StrokeDescription? = null
    @Volatile private var stop = false
    @Volatile private var strict = false
    @Volatile private var reason = ""
    @Volatile private var touched = false
    @Volatile private var touchedAt = 0L
    @Volatile private var count = 0
    @Volatile private var sending = false
    @Volatile private var sentAt = 0L
    @Volatile var working = false
        private set
    private var bar: LinearLayout? = null
    private var label: TextView? = null
    private var stopButton: Button? = null
    private var yesButton: Button? = null
    private var leftButton: Button? = null
    private var pending: CompletableFuture<Boolean>? = null
    @Volatile private var choice: CompletableFuture<Int>? = null
    private var lines: View? = null

    private val port = DebugPort(this)

    override fun onServiceConnected() { live = this; port.open() }
    override fun onUnbind(intent: android.content.Intent?): Boolean { stop = true; shared?.finish(); pending?.complete(false); if (live === this) live = null; port.close(); hideBar(); return super.onUnbind(intent) }
    override fun onDestroy() { stop = true; pending?.complete(false); shared?.finish(); if (live === this) live = null; pool.shutdown(); job.shutdown(); ears.looper.quitSafely(); super.onDestroy() }
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}
    override fun onInterrupt() { stop = true; pending?.complete(false) }

    fun start(work: () -> String, capture: CaptureService? = null, done: (String) -> Unit): Boolean {
        if (working) return false
        working = true; stop = false; strict = false; touched = false; reason = ""; held = null
        shared = capture
        capture?.onLost = { halt() }
        main.removeCallbacks(tidy)
        showBar()
        job.execute {
            val result = try { work() } catch (e: Throwable) { "出错了：${e.message}" }
            main.post {
                capture?.onLost = null
                capture?.finish()
                shared = null
                working = false
                strict = false
                done(result)
            }
        }
        return true
    }

    override fun size() = screen().let { "${it.first} ${it.second}" }
    private fun screen(): Pair<Int, Int> {
        val b = (getSystemService(WINDOW_SERVICE) as WindowManager).maximumWindowMetrics.bounds
        return maxOf(b.width(), b.height()) to minOf(b.width(), b.height())
    }

    private fun px(v: Int) = if (Build.VERSION.SDK_INT < 30) v else v * screen().second / 1840

    private val phone get() = Build.VERSION.SDK_INT >= 30 && screen().let { it.first > it.second * 1.68 }
    private fun span(tablet: Int, phoneDp: Int) = if (phone) (phoneDp * resources.displayMetrics.density).toInt() else px(tablet)
    override fun stopped() = stop
    override fun why() = reason
    override fun touched() = touched
    override fun quiet() = SystemClock.uptimeMillis() - touchedAt
    override fun resume() { touched = false; held = null; sentAt = SystemClock.uptimeMillis() }
    override fun calm(ms: Int): Boolean = synchronized(gate) {
        if (quiet() < ms) return false
        touched = false; held = null; true
    }
    override fun done() = count

    private val gate = Any()
    private fun touch(why: String) { synchronized(gate) { if (!touched) reason = why; touched = true; touchedAt = SystemClock.uptimeMillis() }; choice?.complete(3) }
    override fun strict(on: Boolean) { strict = on }

    @Volatile var always = 0
    fun ready() { if (!working) { stop = false; touched = false } }

    private fun stroke(text: String, more: Boolean? = null): StrokeDescription {
        val p = text.trim().split(" ")
        val path = Path().apply { moveTo(p[2].toFloat(), p[3].toFloat()) }
        for (i in 4 until p.size - 1 step 2) path.lineTo(p[i].toFloat(), p[i + 1].toFloat())
        val start = p[0].toLong(); val length = maxOf(1L, p[1].toLong() - start)
        if (more == null || Build.VERSION.SDK_INT < 26) return StrokeDescription(path, start, length)
        return held?.continueStroke(path, start, length, more) ?: StrokeDescription(path, start, length, more)
    }

    private fun send(strokes: List<StrokeDescription>, on: Handler = main): Int {
        val began = SystemClock.uptimeMillis()
        val done = CompletableFuture<Int>()
        val gesture = GestureDescription.Builder().apply { strokes.forEach { addStroke(it) } }.build()
        sending = true
        try {
            val taken = dispatchGesture(gesture, object : GestureResultCallback() {
                override fun onCompleted(g: GestureDescription?) { done.complete((SystemClock.uptimeMillis() - began).toInt()) }

                override fun onCancelled(g: GestureDescription?) {
                    touch("系统取消了手势，发出后 ${SystemClock.uptimeMillis() - began} 毫秒，共 ${strokes.size} 笔，${strokes[0].duration} 毫秒，${if (strokes[0].willContinue()) "第一段" else "最后一段"}")
                    done.complete(-1)
                }
            }, on)
            return if (taken) try { done.get(65, TimeUnit.SECONDS) } catch (e: java.util.concurrent.TimeoutException) { -3 } else -2
        } finally { sentAt = SystemClock.uptimeMillis(); sending = false }
    }

    override fun play(text: String): Int { if (stop) return -9; if (touched) return -1; held = null; return send(text.split(";").map { stroke(it) }) }

    override fun paced(text: String): Int {
        if (Build.VERSION.SDK_INT < 26) return -2
        val began = SystemClock.uptimeMillis()
        held = null; count = 0
        for (one in text.split(";")) {
            if (stop) return -9
            if (touched) return -1
            val v = one.trim().split(" ").map { it.toFloat() }
            if (v[0] > 0) { SystemClock.sleep(v[0].toLong()); if (stop) return -9; if (touched) return -1 }
            val turn = 4 + 2 * (v[3].toInt() - 1)
            val lift = Path().apply { moveTo(v[4], v[5]); for (i in 6..turn step 2) lineTo(v[i], v[i + 1]) }
            val carry = Path().apply { moveTo(v[turn], v[turn + 1]); for (i in turn + 2 until v.size - 1 step 2) lineTo(v[i], v[i + 1]) }
            val first = StrokeDescription(lift, 0, v[1].toLong(), true)
            var result = send(listOf(first))
            if (result < 0) return result
            if (touched) return -1
            result = send(listOf(first.continueStroke(carry, 0, v[2].toLong(), false)))
            if (result < 0) return result
            count++
        }
        return (SystemClock.uptimeMillis() - began).toInt()
    }

    override fun flow(text: String): Int {
        if (Build.VERSION.SDK_INT < 26) return -2
        val began = SystemClock.uptimeMillis()
        held = null; count = 0
        var before: StrokeDescription? = null; var carry: Path? = null; var last = 0L
        var items = text.split(";")
        val rest = if (items[0].startsWith("@")) items[0].substring(1).toLong().also { items = items.drop(1) } else 8L

        var ready = 0L
        fun pause() { val ms = ready + rest - SystemClock.uptimeMillis(); if (ms > 0) SystemClock.sleep(ms) }
        for (one in items) {
            if (before != null) pause()
            if (stop) return -9
            if (touched) return -1
            val v = one.trim().split(" ").map { it.toFloat() }
            val turn = 4 + 2 * (v[3].toInt() - 1)
            val lift = Path().apply { moveTo(v[4], v[5]); for (i in 6..turn step 2) lineTo(v[i], v[i + 1]) }
            val strokes = ArrayList<StrokeDescription>(2)
            before?.let { strokes.add(it.continueStroke(carry!!, 0, last, false)) }
            val start = if (before == null) 0L else last + maxOf(1L, v[0].toLong())
            val next = StrokeDescription(lift, start, v[1].toLong(), true)
            strokes.add(next)
            val sent = SystemClock.uptimeMillis()
            val result = send(strokes, ears)
            if (result < 0) return result
            ready = sent + start + v[1].toLong()
            if (before != null) count++
            before = next; last = v[2].toLong()
            carry = Path().apply { moveTo(v[turn], v[turn + 1]); for (i in turn + 2 until v.size - 1 step 2) lineTo(v[i], v[i + 1]) }
        }
        before?.let {
            pause()
            if (stop) return -9
            if (touched) return -1
            val result = send(listOf(it.continueStroke(carry!!, 0, last, false)), ears)
            if (result < 0) return result
            count++
        }
        return (SystemClock.uptimeMillis() - began).toInt()
    }

    override fun hold(text: String, more: Boolean): Int {
        if (stop) return -9
        if (touched) return -1
        val next = stroke(text, more)
        val result = send(listOf(next))
        held = if (more && result >= 0) next else null
        return result
    }

    override fun shot(full: Boolean): ByteArray {
        if (Build.VERSION.SDK_INT < 30) return byteArrayOf(99)
        val wait = lastShot + SHOT_GAP - SystemClock.uptimeMillis()
        if (wait > 0) SystemClock.sleep(wait)
        lastShot = SystemClock.uptimeMillis()
        if (stop) return byteArrayOf(97)
        shared?.let { source ->
            val (w, h) = screen()
            return source.shot(w, h, full)
        }
        return take(full)
    }

    @RequiresApi(30)
    private fun take(full: Boolean): ByteArray {
        val done = CompletableFuture<ByteArray>()

        val box = AtomicReference<CompletableFuture<ByteArray>?>(done)
        takeScreenshot(Display.DEFAULT_DISPLAY, pool, object : TakeScreenshotCallback {
            override fun onSuccess(result: ScreenshotResult) {
                val got = try {
                    result.hardwareBuffer.use { buffer ->
                        val hardware = Bitmap.wrapHardwareBuffer(buffer, result.colorSpace)!!
                        val whole = hardware.copy(Bitmap.Config.ARGB_8888, false)
                        hardware.recycle()
                        val image = if (full) whole else Bitmap.createScaledBitmap(whole, whole.width / 2, whole.height / 2, true)
                        val bytes = ByteArray(image.byteCount)
                        image.copyPixelsToBuffer(ByteBuffer.wrap(bytes))
                        val packed = if (image.rowBytes == image.width * 4) bytes else
                            rgbaRows(ByteBuffer.wrap(bytes), image.width, image.height, image.rowBytes, 4)
                        if (image !== whole) image.recycle()
                        whole.recycle()
                        packed
                    }
                } catch (e: Throwable) { byteArrayOf(98) }
                box.get()?.complete(got)
            }
            override fun onFailure(code: Int) { box.get()?.complete(byteArrayOf(code.toByte())) }
        })
        return try { done.get(8, TimeUnit.SECONDS) } catch (e: Exception) { byteArrayOf(97) } finally { box.set(null) }
    }

    override fun ask(text: String, yes: String): Boolean {
        if (stop) return false
        val answer = CompletableFuture<Boolean>()
        main.post {
            size(big = true); label?.text = text
            yesButton?.apply { this.text = yes; visibility = View.VISIBLE; setOnClickListener { answer.complete(true) } }
            pending = answer
            if (stop) answer.complete(false)
        }
        val said = try { answer.get(10, TimeUnit.MINUTES) } catch (e: Exception) { false }
        main.post { pending = null; yesButton?.visibility = View.GONE; size(big = false) }
        SystemClock.sleep(300)
        return said && !stop
    }

    override fun choose(text: String, left: String, right: String): Int {
        if (stop) return 0
        if (touched) return 3
        if (always > 0) return always
        val answer = CompletableFuture<Int>(); choice = answer
        if (touched) answer.complete(3)
        main.post {
            size(big = true); label?.text = text

            val since = SystemClock.uptimeMillis()
            val pick = { n: Int -> View.OnClickListener { if (SystemClock.uptimeMillis() - since > 600) answer.complete(n) } }
            yesButton?.apply { this.text = right; visibility = View.VISIBLE; setOnClickListener(pick(2)) }
            leftButton?.apply { this.text = left; visibility = View.VISIBLE; setOnClickListener(pick(1)) }
            if (stop) answer.complete(0)
        }
        val said = try { answer.get(15, TimeUnit.MINUTES) } catch (e: Exception) { 0 }
        choice = null
        main.post { yesButton?.visibility = View.GONE; leftButton?.visibility = View.GONE; size(big = false) }
        SystemClock.sleep(300)
        return if (stop) 0 else said
    }

    override fun mark(text: String) {
        val done = CompletableFuture<Boolean>()
        main.post {
            val manager = getSystemService(WINDOW_SERVICE) as WindowManager
            lines?.let { try { manager.removeView(it) } catch (e: IllegalArgumentException) { } }
            lines = null
            if (text.isNotEmpty()) {
                val ends = text.split(";").map { one -> one.trim().split(" ").map { it.toFloat() } }
                val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.RED; strokeWidth = 9f; strokeCap = Paint.Cap.ROUND }
                val view = object : View(this) {
                    override fun onDraw(canvas: Canvas) { for (e in ends) canvas.drawLine(e[0], e[1], e[2], e[3], paint) }
                }
                val place = WindowManager.LayoutParams(
                    WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                        WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                    PixelFormat.TRANSLUCENT
                )
                if (Build.VERSION.SDK_INT >= 30) place.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                manager.addView(view, place); lines = view
            }
            done.complete(true)
        }
        try { done.get(3, TimeUnit.SECONDS) } catch (e: Exception) { }
        SystemClock.sleep(80)
    }

    private fun halt() { reason = "点了停止"; stop = true; label?.text = "正在停下…"; pending?.complete(false); choice?.complete(0) }
    override fun say(text: String) { main.post { label?.text = text } }

    @SuppressLint("SetTextI18n")
    private fun showBar() = main.post {
        hideBarNow()
        val density = resources.displayMetrics.density
        val dp = { v: Int -> (v * density).toInt() }
        label = TextView(this).apply { textSize = 13f; setTextColor(Color.WHITE); maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END; text = "准备中…" }
        fun small(words: String) = Button(this).apply {
            text = words; textSize = 13f; minWidth = 0; minimumWidth = 0; minHeight = 0; minimumHeight = 0; isAllCaps = false
            setPadding(dp(12), 0, dp(12), 0); includeFontPadding = false; stateListAnimator = null
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply { setColor(0xFF4A7C5D.toInt()); cornerRadius = 6 * density }
        }
        val slot = { LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, span(68, 32)).apply { marginStart = dp(6) } }
        yesButton = small("").apply { visibility = View.GONE }
        leftButton = small("").apply { visibility = View.GONE }

        stopButton = small("停止").apply { setOnTouchListener { _, e -> if (e.action == MotionEvent.ACTION_DOWN && working) halt(); false }; setOnClickListener { if (working) halt() } }
        bar = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), 0, dp(4), 0)
            background = GradientDrawable().apply { setColor(0xE6202020.toInt()); cornerRadius = 8 * density }

            setOnTouchListener { _, event ->
                if (event.action == MotionEvent.ACTION_OUTSIDE && working && (touched || strict && !sending && event.eventTime > sentAt)) {
                    touch("条子外面有触摸，按下比上次手势做完晚 ${event.eventTime - sentAt} 毫秒，触摸发生在 ${SystemClock.uptimeMillis() - event.eventTime} 毫秒前")
                }
                false
            }
            addView(label, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
            addView(leftButton, slot())
            addView(yesButton, slot())
            addView(stopButton, slot())
        }

        val place = WindowManager.LayoutParams(
            span(760, 250), span(84, 38), WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.START; x = span(690, 8); y = span(4, 2) }
        (getSystemService(WINDOW_SERVICE) as WindowManager).addView(bar, place)
    }

    fun finishBar(text: String) = main.post {
        size(big = true); label?.maxLines = 8; label?.text = text
        yesButton?.visibility = View.GONE; leftButton?.visibility = View.GONE
        main.postDelayed(tidy, 300_000)

        val since = SystemClock.uptimeMillis()
        stopButton?.apply { this.text = "知道了"; setOnClickListener { if (SystemClock.uptimeMillis() - since > 1000) hideBarNow() } }
    }

    private fun size(big: Boolean) {
        label?.maxLines = if (big) 4 else 1
        bar?.let {
            it.setPadding(it.paddingLeft, if (big) 16 else 0, it.paddingRight, if (big) 16 else 0)
            val place = it.layoutParams as WindowManager.LayoutParams
            place.width = if (big) span(1180, 360) else span(760, 250); place.height = if (big) WindowManager.LayoutParams.WRAP_CONTENT else span(84, 38)
            (getSystemService(WINDOW_SERVICE) as WindowManager).updateViewLayout(it, place)
        }
    }

    private val tidy = Runnable {
        bar?.let {
            val place = it.layoutParams as WindowManager.LayoutParams
            place.flags = place.flags and WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON.inv()
            (getSystemService(WINDOW_SERVICE) as WindowManager).updateViewLayout(it, place)
        }
    }
    fun hideBar() { main.post { hideBarNow() } }
    private fun hideBarNow() {
        main.removeCallbacks(tidy)
        lines?.let { try { (getSystemService(WINDOW_SERVICE) as WindowManager).removeView(it) } catch (e: IllegalArgumentException) { } }
        lines = null
        bar?.let { try { (getSystemService(WINDOW_SERVICE) as WindowManager).removeView(it) } catch (e: IllegalArgumentException) { } }
        bar = null
    }
}
