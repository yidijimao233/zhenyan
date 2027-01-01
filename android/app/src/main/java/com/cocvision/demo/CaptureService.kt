package com.cocvision.demo

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import androidx.annotation.RequiresApi
import androidx.core.content.IntentCompat
import java.nio.ByteBuffer
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

// One user-authorized session per task. The reader is created on the first
// request after the user confirms the editor. No screenshot cache or recorder.
class CaptureService : Service() {
    companion object {
        private const val CHANNEL = "editor_capture"
        private var pending: ((CaptureService?, String) -> Unit)? = null

        @RequiresApi(30)
        fun request(host: Activity, consent: Intent, ready: (CaptureService?, String) -> Unit) {
            if (pending != null) return ready(null, "正在等待上一次共享请求")
            pending = ready
            try {
                host.startForegroundService(Intent(host, CaptureService::class.java).putExtra("grant", consent))
                Handler(Looper.getMainLooper()).postDelayed({
                    if (pending === ready) {
                        pending = null
                        ready(null, "未能启动系统共享屏幕")
                    }
                }, 10000)
            } catch (e: Exception) {
                pending = null
                ready(null, "无法启动系统共享屏幕，请检查系统授权")
            }
        }
    }

    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var reader: ImageReader? = null
    private var worker: HandlerThread? = null
    private val waiting = AtomicReference<CompletableFuture<ByteArray>?>(null)
    private val callback = object : MediaProjection.Callback() {
        override fun onStop() = finish()
    }
    private var closed = false
    var onLost: (() -> Unit)? = null

    override fun onBind(intent: Intent?) = null

    @RequiresApi(30)
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "stop" || pending == null) {
            finish()
            return START_NOT_STICKY
        }
        val ready = pending!!
        pending = null
        try {
            val end = PendingIntent.getService(this, 1,
                Intent(this, CaptureService::class.java).setAction("stop"), PendingIntent.FLAG_IMMUTABLE)
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "摆阵截图", NotificationManager.IMPORTANCE_LOW))
            val note = Notification.Builder(this, CHANNEL).setOngoing(true)
                .setSmallIcon(R.drawable.ic_launcher).setContentTitle("阵型识别 · 兼容截图")
                .setContentText("仅供本次摆阵使用，点此停止共享和操作")
                .setContentIntent(end).build()
            startForeground(132, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
            val grant = requireNotNull(IntentCompat.getParcelableExtra(requireNotNull(intent), "grant", Intent::class.java))
            val manager = getSystemService(MediaProjectionManager::class.java)
            projection = requireNotNull(manager.getMediaProjection(Activity.RESULT_OK, grant))
            projection!!.registerCallback(callback, Handler(Looper.getMainLooper()))
        } catch (e: Exception) {
            finish()
            ready(null, "系统未能开启兼容截图，未操作游戏")
            return START_NOT_STICKY
        }
        ready(this, "")
        return START_NOT_STICKY
    }

    @Synchronized
    private fun attach(w: Int, h: Int): Boolean {
        if (closed) return false
        reader?.let { return it.width == w && it.height == h }
        val thread = HandlerThread("editor-frames").apply { start() }
        worker = thread
        val frames = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 3)
        reader = frames
        frames.setOnImageAvailableListener({ source ->
            val request = waiting.get()
            try {
                source.acquireLatestImage()?.use { image ->
                    if (request != null && !request.isDone) {
                        val plane = image.planes[0]
                        request.complete(rgbaRows(plane.buffer, w, h, plane.rowStride, plane.pixelStride))
                    }
                }
            } catch (e: Exception) {
                request?.complete(byteArrayOf(98))
            }
        }, Handler(thread.looper))
        display = requireNotNull(projection!!.createVirtualDisplay("Editor", w, h,
            resources.displayMetrics.densityDpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            frames.surface, null, null))
        return true
    }

    fun shot(w: Int, h: Int, full: Boolean): ByteArray {
        val next = CompletableFuture<ByteArray>()
        if (!waiting.compareAndSet(null, next)) return byteArrayOf(98)
        return try {
            if (!attach(w, h)) return byteArrayOf(97)
            val pixels = next.get(1800, TimeUnit.MILLISECONDS)
            if (full || pixels.size == 1) return pixels
            val original = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            original.copyPixelsFromBuffer(ByteBuffer.wrap(pixels))
            val half = Bitmap.createScaledBitmap(original, w / 2, h / 2, true)
            original.recycle()
            ByteArray(half.byteCount).also { half.copyPixelsToBuffer(ByteBuffer.wrap(it)); half.recycle() }
        } catch (e: Exception) {
            byteArrayOf(97)
        } finally {
            waiting.compareAndSet(next, null)
        }
    }

    @Synchronized
    fun finish() {
        if (closed) return
        closed = true
        onLost?.invoke()
        onLost = null
        waiting.getAndSet(null)?.complete(byteArrayOf(97))
        display?.release()
        reader?.close()
        worker?.quitSafely()
        projection?.unregisterCallback(callback)
        projection?.stop()
        projection = null
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        finish()
        super.onDestroy()
    }
}
