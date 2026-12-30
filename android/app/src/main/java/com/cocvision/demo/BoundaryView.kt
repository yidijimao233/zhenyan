package com.cocvision.demo

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.util.AttributeSet
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import org.json.JSONObject

class BoundaryView @JvmOverloads constructor(
    context: Context, attrs: AttributeSet? = null
) : View(context, attrs) {

    private var bitmap: Bitmap? = null
    private var imageWidth = 1f
    private var imageHeight = 1f

    var cx = 0f; private set
    var cy = 0f; private set
    var hw = 0f; private set
    private var ratio = 0.753f
    private var grid = 44

    private val shade = Paint().apply { color = Color.argb(140, 0, 0, 0); style = Paint.Style.FILL }
    private val outline = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(255, 220, 0); style = Paint.Style.STROKE; strokeWidth = 5f
    }
    private val gridLine = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(200, 255, 255, 255); style = Paint.Style.STROKE; strokeWidth = 1.5f
    }
    private val bitmapPaint = Paint(Paint.FILTER_BITMAP_FLAG)

    fun clearImage() {
        bitmap = null
        dragging = false
        invalidate()
    }

    fun setup(bitmap: Bitmap, proposal: JSONObject) {
        this.bitmap = bitmap
        imageWidth = proposal.getDouble("width").toFloat()
        imageHeight = proposal.getDouble("height").toFloat()
        cx = proposal.getDouble("cx").toFloat()
        cy = proposal.getDouble("cy").toFloat()
        hw = proposal.getDouble("hw").toFloat()
        ratio = proposal.optDouble("ratio", 0.753).toFloat()
        grid = proposal.optInt("grid", 44)
        requestLayout()
        invalidate()
    }

    fun boundaryJson(): String =
        JSONObject().put("cx", cx.toDouble()).put("cy", cy.toDouble()).put("hw", hw.toDouble()).toString()

    fun nudge(du: Int, dv: Int) {
        val step = hw / grid
        cx += (du - dv) * step
        cy += (du + dv) * step * ratio
        invalidate()
    }

    fun resize(steps: Int) {
        hw = (hw * (1f + steps * 1f / grid)).coerceIn(imageWidth * 0.05f, imageWidth * 3f)
        invalidate()
    }

    private fun scale(): Float = minOf(width / imageWidth, height / imageHeight).coerceAtLeast(.0001f)

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val w = MeasureSpec.getSize(widthMeasureSpec)
        val h = if (imageWidth > 0) (w * imageHeight / imageWidth).toInt() else w
        setMeasuredDimension(w, resolveSize(h.coerceAtLeast(1), heightMeasureSpec))
    }

    private fun tileToView(u: Float, v: Float): Pair<Float, Float> {
        val s = scale()
        val step = hw / grid
        val x = cx + (u - v) * step
        val y = cy - ratio * hw + (u + v) * step * ratio
        return Pair(x * s + (width - imageWidth * s) / 2, y * s + (height - imageHeight * s) / 2)
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val bmp = bitmap ?: return
        val s = scale()
        val left = (width - imageWidth * s) / 2
        val top = (height - imageHeight * s) / 2
        canvas.drawBitmap(bmp, null, RectF(left, top, width - left, height - top), bitmapPaint)

        val g = grid.toFloat()
        val (tx, ty) = tileToView(0f, 0f)
        val (rx, ry) = tileToView(g, 0f)
        val (bx, by) = tileToView(g, g)
        val (lx, ly) = tileToView(0f, g)
        val diamond = Path().apply { moveTo(tx, ty); lineTo(rx, ry); lineTo(bx, by); lineTo(lx, ly); close() }

        val outside = Path().apply {
            fillType = Path.FillType.EVEN_ODD
            addRect(0f, 0f, width.toFloat(), height.toFloat(), Path.Direction.CW)
            addPath(diamond)
        }
        canvas.drawPath(outside, shade)

        var k = 4
        while (k < grid) {
            val kf = k.toFloat()
            val (ax, ay) = tileToView(kf, 0f); val (bx2, by2) = tileToView(kf, g)
            canvas.drawLine(ax, ay, bx2, by2, gridLine)
            val (cx2, cy2) = tileToView(0f, kf); val (dx, dy) = tileToView(g, kf)
            canvas.drawLine(cx2, cy2, dx, dy, gridLine)
            k += 4
        }
        canvas.drawPath(diamond, outline)
    }

    private var lastX = 0f
    private var lastY = 0f
    private var dragging = false

    private val pinch = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(detector: ScaleGestureDetector): Boolean {
            hw = (hw * detector.scaleFactor).coerceIn(imageWidth * 0.05f, imageWidth * 3f)
            invalidate()
            return true
        }
    })

    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (bitmap == null) return false
        pinch.onTouchEvent(event)
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {

                parent?.requestDisallowInterceptTouchEvent(true)
                lastX = event.x; lastY = event.y; dragging = true
            }
            MotionEvent.ACTION_POINTER_DOWN -> dragging = false
            MotionEvent.ACTION_MOVE -> if (dragging && event.pointerCount == 1) {
                val s = scale()
                cx += (event.x - lastX) / s
                cy += (event.y - lastY) / s
                lastX = event.x; lastY = event.y
                invalidate()
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                parent?.requestDisallowInterceptTouchEvent(false)
                dragging = false
            }
        }
        return true
    }
}
