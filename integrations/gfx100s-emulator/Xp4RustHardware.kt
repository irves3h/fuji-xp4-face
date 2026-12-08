package com.github.nyabanban.fuji.emulator.runtime

import com.github.nyabanban.fuji.emulator.api.DmaMemory
import java.io.BufferedReader
import java.io.InputStreamReader
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Base64

/** 中文类说明：将固件实际图像、请求与几何送入复刻XP4模型，返回原始硬件槽和候选DMA。 */
object Xp4RustHardware {
    val modelPath: String = System.getProperty("fuji.xp4.model", "")
    val enabled: Boolean get() = modelPath.isNotEmpty()
    private var process: Process? = null
    private var reader: BufferedReader? = null
    private var payload = ByteArray(0)
    private var count = 0L
    private var rawCount = 0
    private var seedCount = 0
    private var hostMs = 0.0
    private var lastRequest = emptyList<Int>()
    private var lastGeometry = emptyList<List<Int>>()
    private var lastInput = 0L
    private var lastScalar = 0
    private var weights = emptyList<Int>()
    private var lastRequestAddress = 0L

    /** 方法说明：在首个请求创建唯一Rust工作进程，二进制与模型均使用现有本地构建。 */
    private fun worker(): Process {
        if (process == null) {
            process = ProcessBuilder(System.getProperty("fuji.xp4.worker", if (System.getProperty("os.name").startsWith("Windows")) "target/release/xp4-face.exe" else "target/release/xp4-face"),
                "--internal-worker", "--model", modelPath).redirectError(ProcessBuilder.Redirect.INHERIT).start()
            reader = BufferedReader(InputStreamReader(process!!.inputStream, Charsets.UTF_8))
            Runtime.getRuntime().addShutdownHook(Thread { process?.destroy() })
        }
        return process!!
    }

    /** 方法说明：按当前YYUV地址和stride读取亮度，使用客体本次真实请求及MMIO投影几何。 */
    fun detect(memory: DmaMemory, words: LongArray): Int {
        val dimensions = words[0x040 ushr 2]
        val width = (dimensions and 1023).toInt().let { if (it == 0) 640 else it }
        val height = ((dimensions ushr 16) and 1023).toInt().let { if (it == 0) 480 else it }
        val stride = (words[0x044 ushr 2] and 32767).toInt().let { if (it == 0) width * 2 else it * 2 }
        lastInput = words[0x048 ushr 2] and 0xffff_ffffL
        val yyuv = ByteArray(stride * height)
        memory.read(lastInput, ByteBuffer.wrap(yyuv))
        val luma = ByteArray(width * height)
        for (y in 0 until height) for (x in 0 until width)
            luma[y * width + x] = yyuv[y * stride + (x / 2) * 4 + (x and 1)]
        val request = ByteArray(144)
        // 中文说明：两版原厂FE请求对象地址由原厂ARM全局引用对照确定，评分核心继续只接收本次真实请求。
        val applicationMinor = ByteArray(1)
        memory.read(0x01747177L, ByteBuffer.wrap(applicationMinor))
        lastRequestAddress = if ((applicationMinor[0].toInt() and 255) == 0x12) 0x03addf10L else 0x03addfe0L
        memory.read(lastRequestAddress, ByteBuffer.wrap(request))
        lastRequest = request.map { it.toInt() and 255 }
        lastGeometry = (0 until 15).map { index ->
            val offset = (0x330 + index * 20) ushr 2
            listOf((words[offset + 2] and 0x1fff).toInt(), (words[offset + 3] and 0x3ffff).toInt(), (words[offset + 4] and 0x1ffff).toInt())
        }
        lastScalar = (words[0x018 ushr 2] and 4095).toInt()
        // 中文说明：三组A/B融合权重由原厂本次配置写入，沿用动态值。
        weights = (0 until 3).flatMap { family ->
            val packedWeight = words[(0x5d4 + family * 4) ushr 2]
            listOf((packedWeight and 65535).toInt(), ((packedWeight ushr 16) and 65535).toInt())
        }
        val job = mapOf("id" to "firmware-${++count}", "source_id" to "firmware-hardware-mmio", "path" to "firmware-memory",
            "width" to width, "height" to height, "format" to "gray", "request" to lastRequest,
            "geometry" to lastGeometry, "weights" to weights, "scalar" to lastScalar, "threshold" to (words[0x5d0 ushr 2] and 0x1fffff))
        val output = worker().outputStream
        output.write(Formats.json.writeValueAsBytes(mapOf("job" to job, "bytes" to luma.size)))
        output.write(10); output.write(luma); output.flush()
        val line = reader!!.readLine() ?: error("XP4 Rust工作进程退出，code=${process!!.exitValue()}")
        val result = Formats.json.readTree(line)
        val candidates = result["candidates"]
        val seeds = result["seeds"].map { it.asInt() }
        rawCount = candidates.size(); seedCount = seeds.size; hostMs = result["timing"]["total_ms"].asDouble()
        payload = ByteArray(rawCount * 8)
        val packed = ByteBuffer.wrap(payload).order(ByteOrder.LITTLE_ENDIAN)
        for (candidate in candidates) {
            val a = candidate["score_a"].asInt(); val b = candidate["score_b"].asInt()
            packed.putInt(a or ((b and 16383) shl 18))
            packed.putInt((b ushr 14) or (candidate["grid_x"].asInt() shl 2) or
                (candidate["grid_y"].asInt() shl 12) or (candidate["roll"].asInt() shl 21) or
                (candidate["pose"].asInt() shl 25) or (candidate["scale"].asInt() shl 28))
        }
        for (offset in 0x600..0x6cc step 4) words[offset ushr 2] = 0
        words[0x600 ushr 2] = seedCount.toLong()
        words[0x604 ushr 2] = rawCount.toLong() and 65535
        words[0x608 ushr 2] = rawCount.toLong() and 1023
        for ((slot, index) in seeds.withIndex()) {
            val c = candidates[index]; val pose = c["pose"].asInt(); val family = if (pose == 0) 0 else if (pose <= 2) 1 else 2
            val scale = c["scale"].asInt(); val geometry = lastGeometry[scale]
            val score = (weights[family * 2] * c["score_a"].asInt() + weights[family * 2 + 1] * c["score_b"].asInt()) ushr 6
            val base = (0x610 + slot * 12) ushr 2
            words[base] = (scale or (c["roll"].asInt() shl 4) or (pose shl 8)).toLong() or ((score.toLong() and 0x1fffff) shl 11)
            words[base + 1] = ((geometry[0] * c["grid_x"].asInt() + geometry[1]) ushr 1).toLong() and 0x1ffff
            words[base + 2] = ((geometry[0] * c["grid_y"].asInt() + geometry[2]) ushr 1).toLong() and 0xffff
        }
        return seedCount
    }

    /** 方法说明：第二阶段按固件DMA请求数写入原始8字节候选，沿用现有IRQ及完成调度。 */
    fun transfer(memory: DmaMemory, words: LongArray) {
        val destination = words[0x6e0 ushr 2] and 0xffff_ffffL
        val requested = (words[0x6e4 ushr 2] and 2047).toInt()
        val bytes = minOf(requested, rawCount) * 8
        if (bytes > 0) memory.write(destination, ByteBuffer.wrap(payload, 0, bytes))
    }

    /** 方法说明：通过既有小型状态接口报告实际模型、原始候选和最后请求，便于逐帧核对。 */
    fun state(includePayload: Boolean = false): Map<String, Any?> {
        if (!enabled) return emptyMap()
        val result = linkedMapOf<String, Any?>("model" to modelPath,
            "requests" to count, "rawCandidates" to rawCount, "seeds" to seedCount, "hostMs" to hostMs,
            "inputAddress" to lastInput, "requestAddress" to lastRequestAddress, "scalar" to lastScalar, "weights" to weights, "request" to lastRequest, "geometry" to lastGeometry)
        if (includePayload) result["candidateDmaBase64"] = Base64.getEncoder().encodeToString(payload)
        return result
    }

    /** 方法说明：恢复两阶段之间保存的候选DMA，第二阶段继续搬运同一份结果。 */
    fun restore(raw: Any?) {
        val saved = raw as? Map<*, *> ?: return
        payload = Base64.getDecoder().decode(saved["candidateDmaBase64"] as? String ?: "")
        count = (saved["requests"] as? Number)?.toLong() ?: 0
        rawCount = (saved["rawCandidates"] as? Number)?.toInt() ?: 0
        seedCount = (saved["seeds"] as? Number)?.toInt() ?: 0
        hostMs = (saved["hostMs"] as? Number)?.toDouble() ?: 0.0
    }
}
