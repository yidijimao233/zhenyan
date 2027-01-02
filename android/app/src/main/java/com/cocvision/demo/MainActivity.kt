package com.cocvision.demo

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.OpenableColumns
import android.provider.Settings
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.IntentCompat
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.cocvision.demo.databinding.ActivityMainBinding
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding

    private companion object {

        val worker: ExecutorService = Executors.newSingleThreadExecutor()
        var namesJson: String = "[]"
        var inputSize: Int = 1280
        const val CHINA = "com.tencent.tmgp.supercell.clashofclans"
        var asked = 0L
        var asking = false
        const val ASK_AGAIN = 6 * 3600_000L
        val LAYOUT_TYPES = setOf("application/json", "text/json", "application/octet-stream")
        const val WAIT = 8
        const val PHONE_READY = false
        const val FAST_READY = true
    }

    private var sampleIndex = 0
    private var busy = false
    private var waiting: (() -> Unit)? = null
    private var imported = false
    private var round = 0
    private var counted = 101
    @Volatile private var shown: File? = null
    private var keepBox: AlertDialog? = null
    private var nextBox: AlertDialog? = null
    private var overBox: AlertDialog? = null
    private var layoutPath = ""
    private var edited = false
    private var reviewDialog: ReviewDialog? = null
    private var lookSeconds = 0.0

    private val pickImage = registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) startAlignment { copyUriToCache(uri) }
    }

    private val saveLog = registerForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri: Uri? ->
        if (uri != null) exportLog(uri)
    }

    private val pickLayout = registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) importFile(uri)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.pickButton.setOnClickListener { if (!expired()) keepEdits { pickImage.launch("image/*") } }
        binding.importButton.setOnClickListener { if (!expired()) keepEdits { pickLayout.launch("*/*") } }
        if (BuildConfig.EXPIRES > 0) binding.intro.text = getString(R.string.trial, lastDay()) + "\n\n" + binding.intro.text
        if (!expired()) mustRead()
        binding.updateButton.setOnClickListener { openDownload() }
        binding.sampleButton.setOnClickListener {
            if (expired()) return@setOnClickListener
            val samples = assets.list("samples")?.filter { it.endsWith(".jpg") }?.sorted().orEmpty()
            if (samples.isEmpty()) {
                binding.status.text = "安装包里没有示例图"
            } else {
                keepEdits {
                    val name = samples[sampleIndex % samples.size]
                    sampleIndex++
                    startAlignment { copyAssetToCache("samples/$name", "sample.jpg") }
                }
            }
        }

        val view = binding.boundaryView
        binding.moveUpLeft.setOnClickListener { view.nudge(-1, 0) }
        binding.moveDownRight.setOnClickListener { view.nudge(1, 0) }
        binding.moveUpRight.setOnClickListener { view.nudge(0, -1) }
        binding.moveDownLeft.setOnClickListener { view.nudge(0, 1) }
        binding.grow.setOnClickListener { view.resize(1) }
        binding.shrink.setOnClickListener { view.resize(-1) }
        binding.confirmButton.setOnClickListener { startRecognition(view.boundaryJson()) }
        binding.skipButton.setOnClickListener { startRecognition("") }

        binding.placeButton.setOnClickListener { askAndPlace() }
        binding.reviewButton.setOnClickListener { reviewLayout() }
        binding.logButton.setOnClickListener { askLog() }
        binding.slotButton.isClickable = false
        binding.modeFast.isEnabled = FAST_READY && cannot() == null && !phone()
        binding.modeSteady.isEnabled = cannot() == null
        binding.slotButton.visibility = if (cannot() == null && screen() == (2800 to 1840)) View.VISIBLE else View.GONE
        binding.modeGroup.isSingleSelection = true
        binding.modeGroup.isSelectionRequired = true
        binding.modeGroup.check(if (mode() == "fast") R.id.modeFast else R.id.modeSteady)
        binding.modeGroup.addOnButtonCheckedListener { _, id, on ->
            if (on) { getPreferences(MODE_PRIVATE).edit().putString("mode", if (id == R.id.modeFast) "fast" else "steady").apply(); showMode() }
        }
        showMode()

        val realign = { if (!imported && !busy) { binding.placePanel.visibility = View.GONE; binding.alignPanel.visibility = View.VISIBLE } }
        binding.realignButton.setOnClickListener {
            if (!edited) realign() else AlertDialog.Builder(this).setMessage(R.string.realign_ask)
                .setPositiveButton(R.string.realign_go) { _, _ -> realign() }.setNegativeButton(R.string.cancel, null).show()
        }
        binding.slotButton.setText(R.string.slot_none)
        if (savedInstanceState == null) takeShared(intent)
    }

    private fun keepEdits(go: () -> Unit) {
        if (!edited) go() else keepBox = AlertDialog.Builder(this).setMessage(R.string.edits_ask)
            .setPositiveButton(R.string.edits_go) { _, _ -> go() }.setNegativeButton(R.string.cancel, null).show()
    }

    private fun lastDay() = java.text.SimpleDateFormat("M 月 d 日 HH:mm", java.util.Locale.CHINA).format(java.util.Date(BuildConfig.EXPIRES))

    private fun mustRead() {
        val memo = getPreferences(MODE_PRIVATE)
        if (memo.getInt("read", 0) >= BuildConfig.VERSION_CODE) return
        val ok = AlertDialog.Builder(this).setTitle(R.string.must_title).setMessage(R.string.must).setCancelable(false)
            .setPositiveButton(R.string.must_ok) { _, _ -> memo.edit().putInt("read", BuildConfig.VERSION_CODE).apply() }.show()
            .getButton(AlertDialog.BUTTON_POSITIVE)
        ok.isEnabled = false
        for (left in WAIT downTo 0) ok.postDelayed({
            ok.text = getString(R.string.must_ok) + if (left > 0) "（$left）" else ""
            ok.isEnabled = left == 0
        }, (WAIT - left) * 1000L)
    }

    private fun over(): Boolean {
        if (BuildConfig.EXPIRES == 0L) return false
        val memo = getPreferences(MODE_PRIVATE)
        val now = maxOf(System.currentTimeMillis(), memo.getLong("seen", 0L), BuildConfig.BUILT)
        memo.edit().putLong("seen", now).apply()
        return now >= BuildConfig.EXPIRES
    }

    private fun expired(): Boolean {
        if (!over()) return false
        if (overBox?.isShowing == true) return true
        overBox = AlertDialog.Builder(this).setTitle(R.string.over_title).setMessage(getString(R.string.over, lastDay()))
            .setPositiveButton(R.string.update_go) { _, _ -> openDownload() }.setNegativeButton(R.string.over_ok, null).show()
        return true
    }

    override fun onStart() {
        super.onStart()
        remind()
        if (asking || asked != 0L && SystemClock.elapsedRealtime() - asked < ASK_AGAIN) return
        asking = true
        Update.ask { version ->
            asking = false
            if (version == null) return@ask
            asked = SystemClock.elapsedRealtime()
            getPreferences(MODE_PRIVATE).edit().putString("newest", version).apply()
            if (!isDestroyed) remind()
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) remind()
    }

    private fun remind() {
        val memo = getPreferences(MODE_PRIVATE)
        val newest = memo.getString("newest", null)?.takeIf { Update.newer(it) }
        binding.updateButton.visibility = if (newest != null) View.VISIBLE else View.GONE
        if (newest == null) return
        binding.updateButton.text = getString(R.string.update_line, newest)

        if (memo.getString("told_version", null) == newest || !hasWindowFocus() || busy || over() || PlaceService.live?.working == true) return
        memo.edit().putString("told_version", newest).apply()
        AlertDialog.Builder(this).setTitle(getString(R.string.update_title, newest)).setMessage(getString(R.string.update, BuildConfig.VERSION_NAME))
            .setPositiveButton(R.string.update_go) { _, _ -> openDownload() }.setNegativeButton(R.string.update_later, null).show()
    }

    private fun openDownload() {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(Update.PAGE)))
        } catch (e: ActivityNotFoundException) {
            AlertDialog.Builder(this).setMessage(R.string.no_browser).setPositiveButton(R.string.over_ok, null).show()
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        takeShared(intent)
    }

    private fun takeShared(intent: Intent) {

        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        val uri = when (intent.action) {
            Intent.ACTION_SEND -> IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
            Intent.ACTION_VIEW -> intent.data
            else -> null
        } ?: return
        if (expired()) return
        val start = when {
            uri.scheme == "zhenyan" -> { -> importLink(uri.toString()) }
            intent.action == Intent.ACTION_VIEW || isLayoutFile(intent.type, uri) -> { -> importFile(uri) }
            else -> { -> startAlignment { copyUriToCache(uri) } }
        }

        if (busy || nextBox?.isShowing == true) { waiting = start; Toast.makeText(this, R.string.next_image, Toast.LENGTH_LONG).show() }
        else if (edited && binding.alignPanel.visibility != View.VISIBLE) { waiting = start; nextShared() }
        else start()
    }

    private fun isLayoutFile(type: String?, uri: Uri): Boolean {
        val real = try { contentResolver.getType(uri) } catch (e: Exception) { null }.orEmpty()
        return !real.startsWith("image/") && (type in LAYOUT_TYPES || real in LAYOUT_TYPES)
    }

    private fun importFile(uri: Uri) = startImport { python, folder ->
        val file = File(cacheDir, "picked_layout")
        contentResolver.openInputStream(uri).use { input ->
            requireNotNull(input) { "打不开这个文件" }
            file.outputStream().use { out ->
                val buffer = ByteArray(65536)
                var total = 0
                while (total <= 1024 * 1024) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    total += n
                    out.write(buffer, 0, n)
                }
            }
        }
        python.callAttr("open_file", file.absolutePath, nameOf(uri), folder)
    }

    private fun importLink(link: String) = startImport { python, folder -> python.callAttr("open_link", link, folder) }

    private fun nameOf(uri: Uri): String = try {
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
    } catch (e: Exception) { null }.orEmpty().removeSuffix(".json").take(60)

    private fun startImport(read: (PyObject, String) -> PyObject) {
        if (busy || expired()) return
        if (PlaceService.live?.working == true) {
            binding.status.setText(R.string.place_busy)
            return
        }
        val before = binding.status.text
        setBusy(true, getString(R.string.importing))
        worker.execute {
            val result = try {
                if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
                JSONObject(read(Python.getInstance().getModule("coc_vision.importer"), File(cacheDir, "import").absolutePath).toString())
            } catch (e: SecurityException) {
                JSONObject().put("ok", false).put("error", getString(R.string.import_no_read))
            } catch (e: java.io.IOException) {
                JSONObject().put("ok", false).put("error", getString(R.string.import_no_read))
            } catch (e: Throwable) {
                JSONObject().put("ok", false).put("error", "没导入，出错了：${e.javaClass.simpleName}: ${e.message}")
            }
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread

                if (!result.optBoolean("ok") && (layoutPath.isNotEmpty() || binding.alignPanel.visibility == View.VISIBLE)) {
                    setBusy(false, before.toString())
                    AlertDialog.Builder(this).setMessage(result.optString("error") + getString(R.string.import_kept)).setPositiveButton(R.string.over_ok, null).show()
                } else {
                    clearOld()
                    showResult(result, 0.0)
                }
            }
        }
    }

    private fun clearOld() {
        round++
        keepBox?.dismiss()
        binding.comparison.visibility = View.GONE
        shown = null
        layoutPath = ""
        edited = false
        binding.boundaryView.clearImage()
        binding.results.removeAllViews()
        binding.alignPanel.visibility = View.GONE
        binding.placePanel.visibility = View.GONE
    }

    private fun startAlignment(getImage: () -> File) {
        if (busy) return
        if (PlaceService.live?.working == true) {
            binding.status.setText(R.string.place_busy)
            return
        }
        setBusy(true, getString(R.string.preparing))
        clearOld()
        worker.execute {
            try {
                val image = getImage()
                ensureReady()
                val mobile = Python.getInstance().getModule("coc_vision.mobile")
                val started = System.currentTimeMillis()
                val repaired = lookAt(image)
                if (isDestroyed) return@execute
                val preview = File(cacheDir, "aligned_input.png")
                if (repaired) runOnUiThread { binding.status.setText(R.string.comparing) }
                fun propose(model: WallModel?) = JSONObject(
                    mobile.callAttr("propose", image.absolutePath, preview.absolutePath, model).toString()
                )

                val proposal = if (!repaired || "walls.onnx" !in (assets.list("") ?: emptyArray())) propose(null)
                    else withModel("walls.onnx") { propose(WallModel(it, File(filesDir, "wall_ms.txt"))) }
                lookSeconds = (System.currentTimeMillis() - started) / 1000.0
                val aligned = if (proposal.optBoolean("normalized")) preview else image
                val bitmap = if (proposal.optBoolean("ok")) loadSampled(aligned, 1600) else null
                runOnUiThread {
                    if (isDestroyed) return@runOnUiThread
                    setBusy(false, "")
                    if (bitmap == null) {
                        binding.status.text = proposal.optString("error", "打不开这张图片")
                    } else {
                        shown = aligned
                        binding.comparison.text = proposal.optString("comparison")
                        binding.comparison.visibility = if (binding.comparison.text.isEmpty()) View.GONE else View.VISIBLE
                        binding.boundaryView.setup(bitmap, proposal)
                        binding.alignHint.setText(
                            when {
                                proposal.optBoolean("sure") -> R.string.align_hint
                                proposal.optBoolean("auto") -> R.string.align_hint_check
                                else -> R.string.align_hint_manual
                            }
                        )
                        proposal.optJSONArray("screen_notes")?.let { hints ->
                            for (i in 0 until hints.length()) binding.alignHint.append("\n" + hints.getString(i))
                        }

                        if (proposal.optBoolean("sure")) {
                            startRecognition(binding.boundaryView.boundaryJson(), proposal.optBoolean("selected"))
                        } else binding.alignPanel.visibility = View.VISIBLE
                    }
                }
            } catch (e: Throwable) {
                runOnUiThread { setBusy(false, "出错了：${e.javaClass.simpleName}: ${e.message}") }
            }
        }
    }

    private fun startRecognition(boundaryJson: String, selected: Boolean = false) {
        if (expired() || PlaceService.live?.working == true) return
        if (busy) return
        binding.alignPanel.visibility = View.GONE
        binding.placePanel.visibility = View.GONE
        edited = false
        setBusy(true, getString(R.string.working))
        binding.results.removeAllViews()
        worker.execute {
            val started = System.currentTimeMillis()
            val result: JSONObject = try {
                recognize(boundaryJson, selected = selected).also { lookForHoles(it) }
            } catch (e: Throwable) {
                JSONObject().put("ok", false).put("error", "出错了：${e.javaClass.simpleName}: ${e.message}")
            }
            val seconds = lookSeconds + (System.currentTimeMillis() - started) / 1000.0
            runOnUiThread { showResult(result, seconds) }
        }
    }

    private fun lookAt(image: File): Boolean {
        val mobile = Python.getInstance().getModule("coc_vision.mobile")
        withModel("detector.onnx") { session ->
            fun detect(first: ByteArray, label: Int) {
                var input = first
                var times = 0
                while (input.isNotEmpty() && !isDestroyed) {
                    val message = getString(label, ++times)
                    runOnUiThread { binding.status.text = message }
                    input = mobile.callAttr("step", runModel(session, input)).toJava(ByteArray::class.java)
                }
            }
            detect(mobile.callAttr("prepare", image.absolutePath, namesJson, inputSize, true)
                .toJava(ByteArray::class.java), R.string.looking)

            if (isDestroyed || !mobile.callAttr("needs_repair").toBoolean()) return false
            runOnUiThread { binding.status.setText(R.string.restoring) }
            try {
                detect(mobile.callAttr("begin_repair").toJava(ByteArray::class.java), R.string.looking_hd)
            } catch (_: Throwable) {
                mobile.callAttr("skip_repair")
            }
        }
        return true
    }

    private fun recognize(payload: String, selected: Boolean = false, editing: Boolean = false): JSONObject {

        val folder = if (editing && File(layoutPath).parentFile?.name == "result") "revised" else "result"
        val outDir = File(cacheDir, folder).apply { mkdirs() }
        val mobile = Python.getInstance().getModule("coc_vision.mobile")

        fun finish(model: WallModel?) = if (editing) mobile.callAttr("edit", payload, outDir.absolutePath, model)
            else mobile.callAttr("finish", outDir.absolutePath, payload, model, selected)
        val said = if (selected || "walls.onnx" !in (assets.list("") ?: emptyArray())) finish(null)
            else withModel("walls.onnx") { finish(WallModel(it, File(filesDir, "wall_ms.txt"))) }
        return JSONObject(said.toString())
    }

    private fun reviewLayout() {
        val image = shown ?: return
        if (busy || imported || layoutPath.isEmpty() || expired()) return
        if (PlaceService.live?.working == true) { binding.status.setText(R.string.place_busy); return }
        val status = binding.status.text.toString()
        setBusy(true, getString(R.string.review_loading))
        worker.execute {
            val photo = try { loadSampled(image, 2400) } catch (e: Throwable) { null }
            runOnUiThread {
                if (isDestroyed || isFinishing) return@runOnUiThread
                if (photo == null) { setBusy(false, getString(R.string.review_no_image)); return@runOnUiThread }
                val dialog = ReviewDialog(this, photo, worker, binding.placeButton.isEnabled,
                    save = { edits -> recognize(edits, editing = true).also { lookForHoles(it) } },
                    finish = { result, seconds, place ->
                        if (result == null) setBusy(false, status) else {
                            edited = true
                            binding.results.removeAllViews()
                            showResult(result, seconds)
                            binding.root.post { binding.root.scrollTo(0, 0) }
                        }
                        if (place && binding.placeButton.isEnabled && waiting == null) askAndPlace()
                    })
                reviewDialog = dialog
                dialog.setOnDismissListener {
                    reviewDialog = null
                    if (busy && !isDestroyed) setBusy(false, status)
                }
                dialog.show()
            }
        }
    }

    override fun onConfigurationChanged(now: android.content.res.Configuration) {
        super.onConfigurationChanged(now)
        reviewDialog?.arrange()
    }

    override fun onDestroy() {
        reviewDialog?.dismiss()
        super.onDestroy()
    }

    private fun lookForHoles(result: JSONObject) {
        val layout = result.optString("layout"); val image = shown ?: return
        if (layout.isEmpty()) return
        try {
            val found = JSONObject(Python.getInstance().getModule("autoplace.phone").callAttr("look", layout, image.absolutePath, File(filesDir, "place").absolutePath).toString())
            result.put("count", found.optInt("count", 101))
            if (found.optInt("n") > 0) result.put("holes", found)
        } catch (e: Exception) { }
    }

    private inline fun <T> withModel(name: String, use: (OrtSession) -> T): T {
        val file = copyAssetToCache(name, name, overwrite = false)
        OrtEnvironment.getEnvironment().setTelemetry(false)
        val session = OrtSession.SessionOptions().use { options ->
            options.setIntraOpNumThreads(4)
            OrtEnvironment.getEnvironment().createSession(file.absolutePath, options)
        }
        return session.use(use)
    }

    private fun ensureReady() {
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(applicationContext))
        }
        if (namesJson == "[]") {
            val meta = JSONObject(assets.open("detector.json").bufferedReader().use { it.readText() })
            namesJson = meta.getJSONArray("names").toString()
            inputSize = meta.getInt("size")
        }
    }

    private fun runModel(activeSession: OrtSession, inputBytes: ByteArray): ByteArray {
        val env = OrtEnvironment.getEnvironment()
        val floats = ByteBuffer.wrap(inputBytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        val shape = longArrayOf(1, 3, inputSize.toLong(), inputSize.toLong())
        OnnxTensor.createTensor(env, floats, shape).use { tensor ->
            val inputName = activeSession.inputNames.first()
            activeSession.run(mapOf(inputName to tensor)).use { outputs ->
                val out = (outputs[0] as OnnxTensor).floatBuffer
                val bytes = ByteBuffer.allocate(out.remaining() * 4).order(ByteOrder.LITTLE_ENDIAN)
                bytes.asFloatBuffer().put(out)
                return bytes.array()
            }
        }
    }

    class WallModel(private val session: OrtSession, private val note: File) {
        fun run(picture: ByteArray, around: ByteArray): ByteArray {
            val began = android.os.SystemClock.elapsedRealtime(); val env = OrtEnvironment.getEnvironment()
            fun tensor(bytes: ByteArray, vararg shape: Long) = OnnxTensor.createTensor(env, ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer(), shape)
            tensor(picture, 1, 3, 1200, 1200).use { a -> tensor(around, 1, 5, 50, 50).use { b ->
                session.run(mapOf("picture" to a, "around" to b)).use { outputs ->
                    val out = (outputs[0] as OnnxTensor).floatBuffer
                    try { note.appendText("${android.os.SystemClock.elapsedRealtime() - began}\n") } catch (e: Exception) { }
                    return ByteBuffer.allocate(out.remaining() * 4).order(ByteOrder.LITTLE_ENDIAN).also { it.asFloatBuffer().put(out) }.array()
                }
            } }
        }
    }

    private fun showResult(result: JSONObject, seconds: Double) {
        setBusy(false, "")
        if (!result.optBoolean("ok")) {
            binding.status.text = result.optString("error", "识别失败")
            return
        }
        imported = result.optBoolean("imported")
        binding.status.text = result.optString("summary") + if (imported) "" else String.format("（用时 %.1f 秒）", seconds)
        binding.realignButton.visibility = if (imported) View.GONE else View.VISIBLE
        binding.reviewButton.visibility = if (imported) View.GONE else View.VISIBLE

        layoutPath = result.optString("layout")
        counted = result.optInt("count", 101)

        val warnings = result.optJSONArray("notes")?.toString().orEmpty()
        val aligned = !warnings.contains("没有对齐地图边界") && !warnings.contains("重新对齐边界")
        binding.placePanel.visibility = if (layoutPath.isNotEmpty()) View.VISIBLE else View.GONE
        binding.placeButton.isEnabled = aligned && cannot() == null
        binding.reviewButton.isEnabled = aligned
        if (!aligned) addText(getString(R.string.place_align_first), bold = false)

        result.optJSONObject("holes")?.let {
            addText(it.optString("text"), bold = true)
            addImage(File(it.optString("image")))
        }

        val notes = result.optJSONArray("notes")
        if (notes != null) {
            for (i in 0 until notes.length()) addText("提醒：" + notes.getString(i), bold = false)
        }
        val images = result.getJSONArray("images")
        for (i in 0 until images.length()) {
            val item = images.getJSONObject(i)
            addText(item.getString("title"), bold = true)
            addImage(File(item.getString("path")))
        }
        val report = result.optString("report")
        if (report.isNotEmpty()) {
            addText("详细记录", bold = true)
            addText(report, bold = false, mono = true)
        }
    }

    private fun mode() = if (FAST_READY && !phone() && getPreferences(MODE_PRIVATE).getString("mode", "") == "fast") "fast" else "steady"

    private fun showMode() {
        val words = getString(if (mode() == "fast") R.string.mode_fast_hint else R.string.mode_steady_hint)
        binding.modeHint.text = cannot() ?: ((if (FAST_READY) words else words + getString(R.string.mode_fast_later)) + careful())
    }

    private fun cannot(): String? {
        if (Build.VERSION.SDK_INT < 30) return getString(R.string.old_android)
        val (long, short) = screen()
        return when {
            long < short * 1.39 || long > short * 2.4 -> getString(R.string.wrong_screen, long, short)
            phone() && !PHONE_READY -> getString(R.string.phone_later)
            phone() && short < 1000 -> getString(R.string.too_coarse, long, short)
            else -> null
        }
    }

    private fun phone() = Build.VERSION.SDK_INT >= 30 && screen().let { (long, short) -> long > short * 1.68 }

    private fun screen(): Pair<Int, Int> {
        val b = windowManager.maximumWindowMetrics.bounds
        return maxOf(b.width(), b.height()) to minOf(b.width(), b.height())
    }

    private fun careful(): String {
        val (long, short) = screen()
        return (if (phone()) getString(R.string.phone_screen) else if (long != 2800 || short != 1840) getString(R.string.other_screen) else "") + (if (short < 1500) getString(R.string.low_screen) else "")
    }

    private fun askAndPlace(sure: Boolean = false, of: Int = round) {
        if (expired() || changed(of)) return
        cannot()?.let { binding.status.text = it; return }
        val service = PlaceService.live
        if (service == null) {
            AlertDialog.Builder(this).setTitle(R.string.need_service_title).setMessage(R.string.need_service)
                .setPositiveButton(R.string.need_service_go) { _, _ -> startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
                .setNegativeButton(R.string.cancel, null).show()
            return
        }
        if (service.working) { binding.status.setText(R.string.place_busy); return }

        if (counted < 90 && !sure) {
            AlertDialog.Builder(this).setTitle(if (imported) R.string.few_import_title else R.string.few_title).setMessage(getString(if (imported) R.string.few_import else R.string.few, counted))
                .setPositiveButton(R.string.few_go) { _, _ -> askAndPlace(sure = true, of = of) }.setNegativeButton(R.string.cancel, null).show()
            return
        }
        val games = listOf(R.string.game_cn to CHINA, R.string.game_global to "com.supercell.clashofclans")
            .mapNotNull { (name, id) -> packageManager.getLaunchIntentForPackage(id)?.let { getString(name) to it } }
        when (games.size) {
            0 -> binding.status.setText(R.string.no_game)
            1 -> place(games[0].second, of)
            else -> AlertDialog.Builder(this).setTitle(R.string.which_game)
                .setItems(games.map { it.first }.toTypedArray()) { _, i -> place(games[i].second, of) }.show()
        }
    }

    private fun changed(of: Int): Boolean {
        if (!busy && of == round && layoutPath.isNotEmpty()) return false
        if (!busy) Toast.makeText(this, R.string.layout_changed, Toast.LENGTH_LONG).show()
        return true
    }

    private fun place(game: Intent, of: Int) {
        if (changed(of)) return

        val service = PlaceService.live ?: return askAndPlace(sure = true, of = of)
        val folder = File(filesDir, "place").absolutePath
        val layout = layoutPath; val id = game.`package` ?: game.component?.packageName ?: ""; val mode = mode()
        val started = service.start({
            if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))

            Python.getInstance().getModule("autoplace.phone").callAttr("run", service, layout, folder, 0, id, mode).toString()
        }) { text ->
            val result = try { JSONObject(text) } catch (e: JSONException) { JSONObject().put("text", text) }
            service.finishBar(result.optString("text"))
            if (!isDestroyed) {
                binding.status.text = result.optString("text")
            }
        }
        if (started) startActivity(game.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) else binding.status.setText(R.string.place_busy)
    }

    private fun askLog() {
        if (PlaceService.live?.working == true) { Toast.makeText(this, R.string.place_busy, Toast.LENGTH_LONG).show(); return }
        val log = RunLog(File(filesDir, "place"))
        val box = AlertDialog.Builder(this).setTitle(R.string.log_title)
        if (!log.exists()) { box.setMessage(R.string.log_none).setPositiveButton(R.string.over_ok, null).show(); return }
        box.setMessage(getString(R.string.log_ask, log.time(), log.said())).setNegativeButton(R.string.cancel, null)
            .setPositiveButton(R.string.log_go) { _, _ ->
                try { saveLog.launch(log.name()) } catch (e: ActivityNotFoundException) { Toast.makeText(this, R.string.log_no_picker, Toast.LENGTH_LONG).show() }
            }.show()
    }

    private fun exportLog(uri: Uri) {

        if (PlaceService.live?.working == true) { Toast.makeText(this, R.string.place_busy, Toast.LENGTH_LONG).show(); return }
        val app = applicationContext
        worker.execute {
            val about = "阵眼 ${BuildConfig.VERSION_NAME}（${BuildConfig.VERSION_CODE}）\n${Build.MANUFACTURER} ${Build.MODEL}，安卓 ${Build.VERSION.RELEASE}\n"
            val said = try {
                checkNotNull(app.contentResolver.openOutputStream(uri, "w")).use { RunLog(File(app.filesDir, "place")).write(it, about) }
                R.string.log_done
            } catch (e: Exception) { R.string.log_failed }
            runOnUiThread { Toast.makeText(app, said, Toast.LENGTH_LONG).show() }
        }
    }

    private fun addText(text: String, bold: Boolean, mono: Boolean = false) {
        val view = TextView(this).apply {
            this.text = text
            textSize = if (mono) 12f else 15f
            setTextIsSelectable(true)
            if (bold) setTypeface(typeface, Typeface.BOLD)
            if (mono) typeface = Typeface.MONOSPACE
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = if (bold) dp(20) else dp(6) }
        }
        binding.results.addView(view)
    }

    private fun addImage(file: File) {
        val bitmap = loadSampled(file, 2200) ?: return
        val view = ImageView(this).apply {
            setImageBitmap(bitmap)
            adjustViewBounds = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(6) }
        }
        binding.results.addView(view)
    }

    private fun loadSampled(file: File, maxWidth: Int): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / sample > maxWidth) sample *= 2
        return BitmapFactory.decodeFile(file.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
    }

    private fun setBusy(busy: Boolean, message: String) {
        this.busy = busy
        binding.progress.visibility = if (busy) View.VISIBLE else View.GONE
        binding.pickButton.isEnabled = !busy
        binding.sampleButton.isEnabled = !busy
        binding.importButton.isEnabled = !busy
        binding.confirmButton.isEnabled = !busy
        binding.skipButton.isEnabled = !busy
        binding.status.text = message
        if (!busy && waiting != null) binding.root.post { nextShared() }
    }

    private fun nextShared() {
        if (waiting == null || busy || isDestroyed || nextBox?.isShowing == true || binding.alignPanel.visibility == View.VISIBLE) return
        val go = { waiting?.let { start -> if (!busy) { waiting = null; start() } } }
        if (binding.results.childCount == 0) { go(); return }
        nextBox = AlertDialog.Builder(this).setTitle(R.string.next_title).setMessage(R.string.next_ask).setCancelable(false)
            .setPositiveButton(R.string.next_go) { _, _ -> go() }.setNegativeButton(R.string.next_no) { _, _ -> waiting = null }.show()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun copyUriToCache(uri: Uri): File {
        val target = File(cacheDir, "picked_image")
        contentResolver.openInputStream(uri).use { input ->
            requireNotNull(input) { "打不开这张图片" }
            target.outputStream().use { out ->
                val buffer = ByteArray(65536)
                var total = 0L
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    total += n
                    require(total <= 64L * 1024 * 1024) { "图片超过 64 MB，请选择单张手机截图。" }
                    out.write(buffer, 0, n)
                }
            }
        }
        return target
    }

    private fun copyAssetToCache(assetPath: String, name: String, overwrite: Boolean = true): File {
        val target = File(cacheDir, name)

        val installedAt = packageManager.getPackageInfo(packageName, 0).lastUpdateTime
        val upToDate = !overwrite && target.exists() && target.lastModified() >= installedAt && try {
            assets.openFd(assetPath).use { it.length == target.length() }
        } catch (e: Exception) {
            false
        }
        if (!upToDate) {
            assets.open(assetPath).use { input -> target.outputStream().use { input.copyTo(it) } }
        }
        return target
    }
}
