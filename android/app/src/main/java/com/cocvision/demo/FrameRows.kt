package com.cocvision.demo

import java.nio.ByteBuffer

// ImageReader may pad each row, including on an emulator. Do not feed padding to Pillow.
internal fun rgbaRows(data: ByteBuffer, w: Int, h: Int, stride: Int, pixelStride: Int): ByteArray {
    val width = w * 4
    require(w > 0 && h > 0 && pixelStride == 4 && stride >= width)
    val origin = data.position()
    require(data.remaining().toLong() >= (h - 1L) * stride + width)
    val pixels = ByteArray(width * h)
    if (stride == width) {
        data.get(pixels)
    } else {
        for (row in 0 until h) {
            data.position(origin + row * stride)
            data.get(pixels, row * width, width)
        }
    }
    return pixels
}
