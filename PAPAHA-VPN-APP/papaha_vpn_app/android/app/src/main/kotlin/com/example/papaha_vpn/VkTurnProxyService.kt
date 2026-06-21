package com.example.papaha_vpn

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import java.io.BufferedReader
import java.io.File
import java.io.FileOutputStream
import java.io.InputStreamReader
import java.net.InetAddress
import kotlin.concurrent.thread

class VkTurnProxyService : Service() {

    companion object {
        const val CHANNEL_ID = "VkTurnProxyChannel"
        const val NOTIFICATION_ID = 7701
        const val ACTION_START = "com.papaha.vpn.TURN_START"
        const val ACTION_STOP = "com.papaha.vpn.TURN_STOP"
        const val EXTRA_PEER = "peer"
        const val EXTRA_VK_LINK = "vk_link"
        const val EXTRA_LISTEN = "listen"
        const val EXTRA_THREADS = "threads"
        const val EXTRA_USE_UDP = "use_udp"

        @Volatile var isRunning = false

        private val logBuffer = mutableListOf<String>()
        private val logLock = Any()

        @Volatile var onLogLine: ((String) -> Unit)? = null
        @Volatile var onConnected: (() -> Unit)? = null

        fun getRecentLogs(limit: Int = 50): List<String> = synchronized(logLock) {
            logBuffer.takeLast(limit)
        }

        private fun addLog(msg: String) {
            synchronized(logLock) {
                if (logBuffer.size > 300) logBuffer.removeAt(0)
                logBuffer.add(msg)
            }
            onLogLine?.invoke(msg)
            if (msg.contains("Established DTLS connection", ignoreCase = true) ||
                msg.contains("DTLS handshake complete", ignoreCase = true) ||
                msg.contains("dtls connected", ignoreCase = true)) {
                onConnected?.invoke()
            }
        }
    }

    private var wakeLock: PowerManager.WakeLock? = null
    private var process: Process? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "VK TURN Proxy",
                NotificationManager.IMPORTANCE_LOW
            )
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopProxy()
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_START -> {
                if (isRunning) return START_STICKY
                val peer = intent.getStringExtra(EXTRA_PEER) ?: return START_NOT_STICKY
                val vkLink = intent.getStringExtra(EXTRA_VK_LINK) ?: return START_NOT_STICKY
                val listen = intent.getStringExtra(EXTRA_LISTEN) ?: "127.0.0.1:9000"
                val threads = intent.getIntExtra(EXTRA_THREADS, 1)
                val useUdp = intent.getBooleanExtra(EXTRA_USE_UDP, true)
                startForegroundService(peer, vkLink, listen, threads, useUdp)
                return START_STICKY
            }
        }
        return START_NOT_STICKY
    }

    private fun startForegroundService(
        peer: String,
        vkLink: String,
        listen: String,
        threads: Int,
        useUdp: Boolean
    ) {
        val notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("PAPAHA VK TURN")
            .setContentText("Запуск обхода...")
            .setSmallIcon(R.drawable.ic_vpn_notification)
            .setOngoing(true)
            .build()
        startForeground(NOTIFICATION_ID, notification)
        isRunning = true

        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PapahaVkTurn::Lock")
        wakeLock?.acquire(10 * 60 * 60 * 1000L)

        addLog("=== Запуск VK TURN прокси ===")
        thread { runBinary(peer, vkLink, listen, threads, useUdp) }
    }

    private fun prepareBinary(): File? {
        val abi = android.os.Build.SUPPORTED_ABIS.firstOrNull() ?: ""
        val assetName = when {
            abi.contains("arm64") -> "vk_turn_client_arm64"
            abi.contains("arm") -> "vk_turn_client_arm"
            else -> "vk_turn_client_arm64"
        }
        val outFile = File(filesDir, "vk_turn_client")
        if (outFile.exists() && outFile.length() > 1_000_000) return outFile
        return try {
            assets.open(assetName).use { input ->
                FileOutputStream(outFile).use { output ->
                    input.copyTo(output)
                }
            }
            outFile.setExecutable(true)
            addLog("Бинарник: $assetName (${outFile.length() / 1024} KB)")
            outFile
        } catch (e: Exception) {
            addLog("Ошибка подготовки бинарника ($assetName): ${e.message}")
            null
        }
    }

    private fun resolvePeer(peer: String): String {
        return try {
            if (!peer.contains(":")) return peer
            val parts = peer.split(":")
            val host = parts[0]
            val port = parts[1]
            val ip = InetAddress.getByName(host).hostAddress ?: host
            "$ip:$port"
        } catch (_: Exception) {
            peer
        }
    }

    private fun runBinary(
        peer: String,
        vkLink: String,
        listen: String,
        threads: Int,
        useUdp: Boolean
    ) {
        val binary = prepareBinary()
        if (binary == null) {
            isRunning = false
            stopSelf()
            return
        }

        val cmd = mutableListOf(
            binary.absolutePath,
            "-peer", resolvePeer(peer),
            "-vk-link", vkLink,
            "-listen", listen
        )
        if (threads > 0) {
            cmd.add("-n")
            cmd.add(threads.toString())
        }
        if (useUdp) cmd.add("-udp")

        addLog("Команда: ${cmd.joinToString(" ")}")

        try {
            process = ProcessBuilder(cmd)
                .redirectErrorStream(true)
                .start()

            BufferedReader(InputStreamReader(process!!.inputStream)).use { reader ->
                var line: String?
                while (reader.readLine().also { line = it } != null) {
                    addLog(line ?: "")
                }
            }
            val code = process?.waitFor()
            addLog("=== Прокси остановлен (код $code) ===")
        } catch (e: Exception) {
            addLog("Критическая ошибка: ${e.message}")
        } finally {
            isRunning = false
            if (wakeLock?.isHeld == true) wakeLock?.release()
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    private fun stopProxy() {
        addLog("=== Остановка прокси ===")
        isRunning = false
        process?.let { p ->
            try {
                p.destroy()
            } catch (_: Exception) {}
        }
        process = null
        if (wakeLock?.isHeld == true) wakeLock?.release()
    }

    override fun onDestroy() {
        stopProxy()
        super.onDestroy()
    }
}
