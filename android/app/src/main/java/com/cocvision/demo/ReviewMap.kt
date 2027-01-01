package com.cocvision.demo

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import org.json.JSONObject
import kotlin.math.min

internal class ReviewMap(context: Context, private val photo: Bitmap) : View(context) {
    var spots = emptyList<JSONObject>()
    var selected: JSONObject? = null
    var onPick: (JSONObject?, Float, Float) -> Unit = { _, _, _ -> }
    private val dp = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val bounds = RectF()
    private val outline = Path()
    private var w = photo.width.toFloat()
    private var h = photo.height.toFloat()
    private var left = 0f
    private var top = 0f
    private var zoom = 1f
    private val scale get() = min(width / w, height / h) * zoom
    private fun x(p: JSONObject) = left + p.getDouble("x").toFloat() * scale
    private fun y(p: JSONObject) = top + p.getDouble("y").toFloat() * scale

    fun load(draft: JSONObject, items: List<JSONObject>) {
        spots = items
        w = draft.getInt("width").toFloat()
        h = draft.getInt("height").toFloat()
    }

    fun focus(spot: JSONObject? = null) {
        zoom = if (spot == null) 1f else 2.8f
        left = width / 2f - (spot?.getDouble("x")?.toFloat() ?: w / 2) * scale
        top = height / 2f - (spot?.getDouble("y")?.toFloat() ?: h / 2) * scale
        clamp()
    }

    private fun clamp() {
        fun limit(p: Float, spare: Float) = if (spare >= 0) spare / 2f else p.coerceIn(spare, 0f)
        left = limit(left, width - w * scale)
        top = limit(top, height - h * scale)
        invalidate()
    }

    override fun onSizeChanged(width: Int, height: Int, oldWidth: Int, oldHeight: Int) = focus(selected)

    private fun magnify(amount: Float, x: Float, y: Float) {
        val before = zoom
        zoom = (zoom * amount).coerceIn(1f, 7f)
        left = x - (x - left) * zoom / before
        top = y - (y - top) * zoom / before
        clamp()
    }

    private val pinch = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(detector: ScaleGestureDetector): Boolean {
            magnify(detector.scaleFactor, detector.focusX, detector.focusY)
            return true
        }
    })
    private val gestures = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true
        override fun onScroll(a: MotionEvent?, b: MotionEvent, dx: Float, dy: Float): Boolean {
            if (!pinch.isInProgress && b.pointerCount == 1) {
                left -= dx
                top -= dy
                clamp()
            }
            return true
        }

        override fun onDoubleTap(e: MotionEvent): Boolean {
            if (zoom > 2f) focus() else magnify(3f, e.x, e.y)
            return true
        }

        override fun onSingleTapConfirmed(e: MotionEvent): Boolean {
            if (!isEnabled || !bounds.contains(e.x, e.y)) return false
            fun dist(p: JSONObject): Float {
                val dx = x(p) - e.x
                val dy = y(p) - e.y
                return dx * dx + dy * dy
            }
            val radius = 15f * dp
            val near = spots.minByOrNull(::dist)?.takeIf { dist(it) <= radius * radius }
            onPick(near, (e.x - left) / scale, (e.y - top) / scale)
            return true
        }
    })

    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (!isEnabled) return false
        pinch.onTouchEvent(event)
        gestures.onTouchEvent(event)
        return true
    }

    override fun onDraw(canvas: Canvas) {
        canvas.drawColor(Color.rgb(23, 35, 33))
        bounds.set(left, top, left + w * scale, top + h * scale)
        paint.style = Paint.Style.FILL
        paint.color = Color.WHITE
        canvas.drawBitmap(photo, null, bounds, paint)
        for (spot in spots) {
            val active = spot === selected
            val tint = when (spot.getString("state")) {
                "gap" -> Color.rgb(255, 210, 47)
                "guess", "check" -> Color.rgb(255, 135, 58)
                "done" -> Color.rgb(71, 230, 152)
                else -> Color.WHITE
            }
            val radius = dp * (if (active) 6f else if (tint == Color.WHITE) 2.4f else 4.5f)
            paint.style = Paint.Style.FILL
            paint.color = Color.BLACK
            canvas.drawCircle(x(spot), y(spot), radius + dp, paint)
            paint.color = tint
            canvas.drawCircle(x(spot), y(spot), radius, paint)
        }
        val active = selected ?: return
        val poly = active.getJSONArray("polygon")
        outline.reset()
        for (i in 0..6 step 2) {
            val u = left + poly.getDouble(i).toFloat() * scale
            val v = top + poly.getDouble(i + 1).toFloat() * scale
            if (i == 0) outline.moveTo(u, v) else outline.lineTo(u, v)
        }
        outline.close()
        paint.style = Paint.Style.STROKE
        paint.color = Color.BLACK
        paint.strokeWidth = dp * 4f
        canvas.drawPath(outline, paint)
        paint.color = Color.CYAN
        paint.strokeWidth = dp * 2f
        canvas.drawPath(outline, paint)
    }
}
