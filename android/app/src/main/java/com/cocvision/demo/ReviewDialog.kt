package com.cocvision.demo

import android.app.Dialog
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.LinearLayout
import android.widget.LinearLayout.LayoutParams
import android.widget.NumberPicker
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import com.chaquo.python.Python
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executor

internal class ReviewDialog(
    private val host: MainActivity,
    photo: Bitmap,
    private val worker: Executor,
    private val canPlace: Boolean,
    private val save: (String) -> JSONObject,
    private val finish: (JSONObject?, Double, Boolean) -> Unit
) : Dialog(host, android.R.style.Theme_Material_Light_NoActionBar) {
    private val wide get() = host.resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
    private val green = Color.rgb(38, 99, 72)
    private val map = ReviewMap(context, photo)
    private val title = label(17)
    private val detail = label(16)
    private val actions = column()
    private val undo = button("撤销") { preview(history.dropLast(1)) }
    private val body = column()
    private var history = emptyList<List<JSONObject>>()
    private var kinds = emptyMap<String, JSONObject>()
    private var pending = emptyList<JSONObject>()
    private var at = 0
    private var box: AlertDialog? = null
    private var busy = false
    private var grid = 44
    private var adding = false
    private val mobile by lazy { Python.getInstance().getModule("coc_vision.mobile") }

    private fun dp(n: Int) = (n * context.resources.displayMetrics.density).toInt()
    private fun column() = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
    private fun label(size: Int) = TextView(context).apply {
        textSize = size.toFloat()
        setTextColor(Color.rgb(27, 55, 44))
        setPadding(dp(8), dp(6), dp(8), dp(6))
    }
    private fun button(caption: String, main: Boolean = false, tap: () -> Unit) = Button(context).apply {
        text = caption
        isAllCaps = false
        textSize = 14f
        minWidth = 0
        minimumWidth = 0
        setPadding(dp(5), 0, dp(5), 0)
        setTextColor(if (main) Color.WHITE else green)
        backgroundTintList = ColorStateList.valueOf(if (main) green else Color.rgb(224, 238, 229))
        setOnClickListener { if (!busy && box?.isShowing != true) tap() }
    }
    private fun row(vararg views: View) = LinearLayout(context).apply {
        gravity = Gravity.CENTER_VERTICAL
        views.forEach { addView(it, LayoutParams(0, WRAP_CONTENT, 1f)) }
    }

    private fun ask() = object : AlertDialog.Builder(host) {
        override fun show(): AlertDialog = super.show().also { box = it }
    }

    fun arrange() {
        if (body.childCount < 2) return
        body.orientation = if (wide) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
        body.getChildAt(0).layoutParams = if (wide) LayoutParams(0, MATCH_PARENT, 1f) else LayoutParams(MATCH_PARENT, 0, 1f)
        body.getChildAt(1).layoutParams = if (wide) LayoutParams(dp(282), MATCH_PARENT) else LayoutParams(MATCH_PARENT, 0, 1f)
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setCancelable(false)
        val root = column()
        WindowCompat.setDecorFitsSystemWindows(window!!, false)
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, bars ->
            val edges = bars.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            view.setPadding(edges.left, edges.top, edges.right, edges.bottom)
            bars
        }
        root.setBackgroundColor(Color.rgb(248, 250, 247))
        root.addView(LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(button("返回") { closeDraft() }, dp(68), WRAP_CONTENT)
            addView(title, LayoutParams(0, WRAP_CONTENT, 1f))
            addView(undo, dp(68), WRAP_CONTENT)
        })
        val panel = column()
        panel.setPadding(dp(6), 0, dp(6), 0)
        panel.addView(row(button("建筑列表") { listSpots() }, button("下一处") { next() }))
        panel.addView(detail)
        panel.addView(actions)
        panel.addView(row(button("手动补建") {
            adding = true
            map.focus()
            detail.text = "请点当前图中漏掉的建筑中心，再选择建筑类型。"
        }, button("查看全图") { select(null) }))
        panel.addView(label(13).apply {
            text = "点标记选建筑，双击缩放，拖动看细节。橙色待核对，黄色可能漏建，绿色已修改。蓝框是占地范围。"
        })
        val side = ScrollView(context).apply { addView(panel) }
        body.addView(map)
        body.addView(side)
        arrange()
        root.addView(body, LayoutParams(MATCH_PARENT, 0, 1f))
        val apply = button("应用修改", !canPlace) { commit(false) }
        root.addView(if (canPlace) row(apply, button("确认并摆阵", true) { commit(true) }) else apply)
        setContentView(root)
        map.onPick = { spot, x, y ->
            if (!busy) {
                if (adding || spot == null) choose(emptyList()) { id -> locate(id, x, y) }
                else select(spot)
            }
        }
        preview(emptyList())
    }

    @Deprecated("Dialog back handling")
    override fun onBackPressed() = closeDraft()

    private fun closeDraft() {
        if (busy) return
        if (history.isEmpty()) dismiss() else ask()
            .setMessage("放弃这次还没应用的修改？")
            .setNegativeButton("继续核对", null)
            .setPositiveButton("放弃修改") { _, _ -> dismiss() }.show()
    }

    private fun task(message: String, work: () -> JSONObject, done: (JSONObject) -> Unit) {
        if (busy) return
        busy = true
        title.text = message
        map.isEnabled = false
        worker.execute {
            val result = try { work() } catch (e: Exception) {
                JSONObject().put("ok", false).put("error", e.message ?: "请重新核对")
            }
            host.runOnUiThread {
                if (!isShowing || host.isDestroyed || host.isFinishing) return@runOnUiThread
                busy = false
                map.isEnabled = true
                if (result.optBoolean("ok")) done(result)
                else ask().setTitle("没有应用修改").setMessage(result.optString("error"))
                    .setPositiveButton("知道了", null).show()
                undo.isEnabled = history.isNotEmpty()
                undo.alpha = if (undo.isEnabled) 1f else 0.45f
                title.text = "人工核对 · 待查 " + pending.size + " 处 · 修改 " + history.size + " 次"
            }
        }
    }

    private fun JSONArray.objects() = List(length()) { getJSONObject(it) }

    private fun preview(draft: List<List<JSONObject>>, placed: Pair<Int, Int>? = null) {
        task("正在核对…", {
            JSONObject(mobile.callAttr("review", JSONArray(draft.flatten()).toString()).toString())
        }) { data ->
            history = draft
            kinds = data.getJSONArray("catalog").objects().associateBy { it.getString("id") }
            grid = data.getInt("grid")
            val all = data.getJSONArray("items").objects()
            map.load(data, all)
            pending = all.filter { it.getString("state") in listOf("guess", "check", "gap") }
            val fresh = placed?.let { (x, y) -> all.firstOrNull { it.getString("state") != "gap" && it.getInt("tx") == x && it.getInt("ty") == y } }
            select(fresh ?: pending.getOrNull(at) ?: pending.firstOrNull())
        }
    }

    private fun stage(vararg changes: JSONObject) = preview(history + listOf(changes.toList()),
        changes.lastOrNull { it.getString("op") == "add" }?.let { it.getInt("tx") to it.getInt("ty") })
    private fun op(action: String, x: Int, y: Int) = JSONObject().put("op", action).put("tx", x).put("ty", y)
    private fun name(id: String) = kinds.getValue(id).getString("name")
    private fun describe(p: JSONObject): String {
        val label = when (p.getString("state")) {
            "guess" -> "推测"
            "check" -> "待核对"
            "gap" -> "疑似漏建"
            "done" -> "已修改"
            else -> "已识别"
        }
        return "$label · " + name(p.getString("type")) + " (" + p.getInt("tx") + ", " + p.getInt("ty") + ")"
    }

    private fun listSpots() {
        val all = pending + map.spots.filterNot { it in pending }.sortedBy { name(it.getString("type")) }
        ask().setTitle("待查位置排在最前面")
            .setItems(all.map(::describe).toTypedArray()) { _, i -> select(all[i]) }.show()
    }

    private fun next() {
        if (pending.isEmpty()) {
            Toast.makeText(host, "没有待查位置，仍可点图纠错。", Toast.LENGTH_SHORT).show()
            return
        }
        val now = pending.indexOfFirst { it === map.selected }
        select(pending[(if (now >= 0) now + 1 else at) % pending.size])
    }

    private fun select(p: JSONObject?) {
        adding = false
        pending.indexOfFirst { it === p }.let { if (it >= 0) at = it }
        map.selected = p
        map.focus(p)
        actions.removeAllViews()
        if (p == null) {
            detail.text = if (pending.isEmpty()) "没有待查位置。可点图中建筑纠错，或手动补建。"
                else "请选择标记，或点「下一处」逐个核对。"
            return
        }
        val id = p.getString("type")
        val tx = p.getInt("tx")
        val ty = p.getInt("ty")
        val gap = p.getString("state") == "gap"
        val opts = p.getJSONArray("options")
        val candidates = List(opts.length()) { opts.getString(it) }
        val multi = candidates.size > 1
        val walls = p.optInt("walls")
        detail.text = describe(p) + (if (multi) "\n可能是 " + candidates.joinToString("、", transform = ::name) else "") +
            if (walls > 0) "\n压着 $walls 格认出来的城墙，应用后这几格会去掉，别处的城墙也可能跟着变。位置偏了就点“调整位置”。" else ""
        fun change() = choose(candidates) { newId ->
            val shift = Math.floorDiv(kinds.getValue(id).getInt("size") - kinds.getValue(newId).getInt("size"), 2)
            position(newId, tx + shift, ty + shift, if (gap) null else p)
        }
        val caption = if (multi) "选择建筑补上" else if (gap) "确认补上" else "确认正确"
        actions.addView(button(caption, true) {
            if (multi) change()
            else if (gap) stage(op("add", tx, ty).put("type", id))
            else stage(op("confirm", tx, ty))
        }, MATCH_PARENT, WRAP_CONTENT)
        actions.addView(row(button("更换类型") { change() }, button("调整位置") {
            position(id, tx, ty, if (gap) null else p)
        }))
        actions.addView(button(if (gap) "此处无需补建" else "移除这座建筑") {
            stage(op(if (gap) "ignore" else "remove", tx, ty))
        }, MATCH_PARENT, WRAP_CONTENT)
    }

    private fun choose(first: List<String>, chosen: (String) -> Unit) {
        val ids = kinds.keys.sortedWith(compareBy({ it !in first }, { -kinds.getValue(it).getInt("lack") }))
        val names = ids.map { id ->
            val k = kinds.getValue(id)
            val size = k.getInt("size")
            val lack = k.getInt("lack")
            name(id) + "   " + size + "×" + size + (if (lack > 0) "    还缺 " + lack else "")
        }
        ask().setTitle("选择建筑类型")
            .setItems(names.toTypedArray()) { _, i -> chosen(ids[i]) }.show()
    }

    private fun locate(id: String, x: Float, y: Float) {
        task("正在定位…", { JSONObject(mobile.callAttr("locate", id, x.toDouble(), y.toDouble()).toString()) }) {
            position(id, it.getInt("tx"), it.getInt("ty"), null)
        }
    }

    private fun position(id: String, x: Int, y: Int, old: JSONObject?) {
        val size = kinds.getValue(id).getInt("size")
        fun picker(look: android.content.Context, n: Int) = NumberPicker(look).apply {
            minValue = 0
            maxValue = grid - size
            wrapSelectorWheel = false
            value = n.coerceIn(0, maxValue)
        }

        val look = android.view.ContextThemeWrapper(host, androidx.appcompat.R.style.ThemeOverlay_AppCompat_DayNight)
        fun word(s: String) = TextView(look).apply { text = s; textSize = 15f; gravity = Gravity.CENTER }
        val u = picker(look, x)
        val v = picker(look, y)
        ask().setTitle(name(id) + " · 起始格坐标")
            .setView(row(word("横格"), u, word("纵格"), v))
            .setNegativeButton("取消", null)
            .setPositiveButton(if (old == null) "补上" else "替换") { _, _ ->
                u.clearFocus()
                v.clearFocus()
                val add = op("add", u.value, v.value).put("type", id)
                if (old == null) stage(add)
                else stage(op("remove", old.getInt("tx"), old.getInt("ty")), add)
            }.show()
    }

    private fun commit(place: Boolean) {
        if (kinds.isEmpty()) return
        fun submit() {
            if (history.isEmpty()) {
                dismiss()
                finish(null, 0.0, place)
                return
            }
            val edits = JSONArray(history.flatten()).toString()
            val start = android.os.SystemClock.elapsedRealtime()
            task("正在更新建筑和城墙…", { save(edits) }) { result ->
                dismiss()
                finish(result, (android.os.SystemClock.elapsedRealtime() - start) / 1000.0, place)
            }
        }
        if (place && pending.isNotEmpty()) ask()
            .setMessage("还有 " + pending.size + " 处未核对。推测的建筑会保留，疑似漏建的位置不会自动补上。")
            .setNegativeButton("继续核对", null).setPositiveButton("按当前结果摆阵") { _, _ -> submit() }.show()
        else submit()
    }
}
