package com.github.nyabanban.fuji.emulator.runtime

import com.github.nyabanban.fuji.emulator.api.DmaMemory
import java.nio.ByteBuffer
import java.util.Base64

/** 中文说明：可选观测及显式固定测试图回放；仅回放模式写模拟输入缓冲，不改固件代码、检测参数或结果。 */
object FaceResearchObservation {
    /** 中文说明：单幅固定测试图与来源标签一次发布，避免不同案例的标签和像素错配。 */
    private data class ReplayInput(val bytes: ByteArray, val label: String)
    @Volatile private var replayInput: ReplayInput? = null
    @Volatile var enabled: Boolean = false
    @Volatile var latestFace: Map<String, Any?> = emptyMap()
        private set
    @Volatile var latestTransfer: Map<String, Any?> = emptyMap()
        private set

    /** 方法说明：固定输入必须恰为640×480 YYUV，数据长度错误直接报告；默认不启用回放。 */
    fun setReplay(bytes: ByteArray, label: String) {
        require(bytes.size == 640 * 480 * 2) { "固定测试输入必须为614400字节YYUV" }
        replayInput = ReplayInput(bytes, label)
    }

    /** 方法说明：结束显式回放后恢复模拟器原图像链，不保留测试图覆盖。 */
    fun clearReplay() { replayInput = null }

    /** 方法说明：在原有检测完成调用前读取固定640×480 YYUV输入；读取失败记为采集错误，不解释为未检出。 */
    fun before(tick: Long, state: Map<String, Any?>, memory: DmaMemory?): Map<String, Any?> {
        val mode = (state["pendingMode"] as Number).toInt()
        val registers = state["registers"] as Map<*, *>
        val address = (registers["0xfff7c048"] as? Number)?.toLong() ?: 0L
        val record = linkedMapOf<String, Any?>("tick" to tick, "mode" to mode,
            "pass1Before" to state["pass1Count"], "pass2Before" to state["pass2Count"],
            "inputAddress" to address, "inputFormat" to "YYUV422-Y0-Y1-Cb-Cr",
            "width" to 640, "height" to 480, "stride" to 1280)
        if (mode == 0) {
            val input = ByteArray(640 * 480 * 2)
            try {
                val replay = replayInput
                if (replay != null) {
                    requireNotNull(memory).write(address, ByteBuffer.wrap(replay.bytes))
                    record["inputReplayLabel"] = replay.label
                    record["inputOrigin"] = "explicit-detector-YYUV-replay"
                }
                requireNotNull(memory).read(address, ByteBuffer.wrap(input))
                record["inputBase64"] = Base64.getEncoder().encodeToString(input)
            } catch (error: Exception) {
                record["captureError"] = error.message ?: error.javaClass.simpleName
            }
        }
        return record
    }

    /** 方法说明：原检测完成后关联计数、保留寄存器和候选槽，仅保留最近一份，避免逐帧积累大量图像。 */
    fun after(record: Map<String, Any?>, state: Map<String, Any?>, receipt: Map<String, Any?>) {
        val completed = record + mapOf("completedState" to state, "receipt" to receipt,
            "detectorOrigin" to (receipt["detectorOrigin"] ?: "host-PixelFaceDetector-functional-substitute"))
        if ((record["mode"] as Number).toInt() == 0) latestFace = completed else latestTransfer = completed
    }

    /** 方法说明：读出两个阶段的最近观测；关闭采集时原检测路径保持不变。 */
    fun read(): Map<String, Any?> = mapOf("enabled" to enabled, "lastFace" to latestFace,
        "lastTransfer" to latestTransfer,
        "accuracyScope" to if (System.getProperty("fuji.xp4.model", "").isNotEmpty()) "reconstructed-XP4-scoring" else "functional-substitute",
        "nativeFaceInferenceAvailable" to System.getProperty("fuji.xp4.model", "").isNotEmpty(),
        "detectorOrigin" to if (System.getProperty("fuji.xp4.model", "").isNotEmpty()) "reconstructed-xp4-rust" else "host-PixelFaceDetector-functional-substitute",
        "inputReplayLabel" to replayInput?.label)
}
