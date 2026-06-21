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
import org.json.JSONObject
import java.io.BufferedWriter
import java.io.File
import java.io.OutputStreamWriter
import java.net.Inet4Address
import java.net.InetAddress
import java.security.SecureRandom
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * Headless whitelist-bypass joiner (kulikov0/whitelist-bypass v0.3.6).
 * Runs librelay.so and exposes a local SOCKS5 proxy for xray.
 */
class WhitelistBypassService : Service() {

    companion object {
        const val CHANNEL_ID = "WhitelistBypassChannel"
        const val NOTIFICATION_ID = 7702
        const val ACTION_START = "com.papaha.vpn.BYPASS_START"
        const val ACTION_STOP = "com.papaha.vpn.BYPASS_STOP"
        const val EXTRA_JOIN_LINK = "join_link"
        const val EXTRA_PLATFORM = "platform"
        const val EXTRA_SOCKS_PORT = "socks_port"
        const val EXTRA_DISPLAY_NAME = "display_name"
        const val PION_SIGNALING_PORT = 9001

        @Volatile var isRunning = false

        @Volatile var socksUser: String = ""
            private set
        @Volatile var socksPass: String = ""
            private set
        @Volatile var socksPort: Int = 10808
            private set

        private val logBuffer = mutableListOf<String>()
        private val logLock = Any()

        @Volatile var onLogLine: ((String) -> Unit)? = null
        @Volatile var onConnected: (() -> Unit)? = null
        @Volatile var onCaptchaUrl: ((String) -> Unit)? = null

        fun getRecentLogs(limit: Int = 50): List<String> = synchronized(logLock) {
            logBuffer.takeLast(limit)
        }

        private fun addLog(msg: String) {
            synchronized(logLock) {
                if (logBuffer.size > 300) logBuffer.removeAt(0)
                logBuffer.add(msg)
            }
            onLogLine?.invoke(msg)
        }

        private fun generateToken(length: Int): String {
            val chars = "abcdefghijklmnopqrstuvwxyz0123456789"
            val random = SecureRandom()
            return buildString {
                repeat(length) { append(chars[random.nextInt(chars.length)]) }
            }
        }

        fun resetAuth(port: Int) {
            socksPort = port
            socksUser = generateToken(16)
            socksPass = generateToken(24)
        }
    }

    private var wakeLock: PowerManager.WakeLock? = null
    private var process: Process? = null
    private var relayThread: Thread? = null
    private var stdinWriter: BufferedWriter? = null
    private val pendingCommands = mutableListOf<String>()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Whitelist Bypass",
                NotificationManager.IMPORTANCE_LOW
            )
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopRelay()
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_START -> {
                if (isRunning) return START_STICKY
                val joinLink = intent.getStringExtra(EXTRA_JOIN_LINK) ?: return START_NOT_STICKY
                val platform = intent.getStringExtra(EXTRA_PLATFORM) ?: "vk"
                val port = intent.getIntExtra(EXTRA_SOCKS_PORT, 10808)
                val displayName = intent.getStringExtra(EXTRA_DISPLAY_NAME) ?: "PAPAHA VPN"
                startForegroundService(joinLink, platform, port, displayName)
                return START_STICKY
            }
        }
        return START_NOT_STICKY
    }

    private fun startForegroundService(
        joinLink: String,
        platform: String,
        port: Int,
        displayName: String
    ) {
        resetAuth(port)
        val notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("PAPAHA · Режим обхода")
            .setContentText("Подключение через $platform...")
            .setSmallIcon(R.drawable.ic_vpn_notification)
            .setOngoing(true)
            .build()
        startForeground(NOTIFICATION_ID, notification)
        isRunning = true

        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PapahaBypass::Lock")
        wakeLock?.acquire(10 * 60 * 60 * 1000L)

        addLog("=== whitelist-bypass joiner ($platform) ===")
        thread { runRelay(joinLink, platform, displayName) }
    }

    private fun relayModeFor(platform: String): String = when (platform.lowercase()) {
        "wb", "wbstream" -> "wbstream-headless-joiner"
        "telemost", "tm" -> "telemost-headless-joiner"
        else -> "vk-headless-joiner"
    }

    private fun runRelay(joinLink: String, platform: String, displayName: String) {
        val relayBin = File(applicationInfo.nativeLibraryDir, "librelay.so")
        if (!relayBin.exists()) {
            addLog("librelay.so не найден в ${applicationInfo.nativeLibraryDir}")
            isRunning = false
            stopSelf()
            return
        }

        relayThread = Thread {
            try {
                val mode = relayModeFor(platform)
                val cmd = listOf(
                    relayBin.absolutePath,
                    "--mode", mode,
                    "--ws-port", PION_SIGNALING_PORT.toString(),
                    "--socks-host", "127.0.0.1",
                    "--socks-port", socksPort.toString(),
                    "--socks-user", socksUser,
                    "--socks-pass", socksPass
                )
                addLog("Команда: ${cmd.joinToString(" ")}")

                val proc = ProcessBuilder(cmd)
                    .redirectErrorStream(true)
                    .start()

                synchronized(this@WhitelistBypassService) {
                    process = proc
                    stdinWriter = BufferedWriter(OutputStreamWriter(proc.outputStream))
                    pendingCommands.forEach { writeStdin(it) }
                    pendingCommands.clear()
                }

                sendJoinCommand(joinLink, platform, displayName)

                proc.inputStream.bufferedReader().forEachLine { line ->
                    handleRelayLine(line)
                }
                val code = proc.waitFor()
                addLog("=== Joiner остановлен (код $code) ===")
            } catch (e: Exception) {
                addLog("Критическая ошибка: ${e.message}")
            } finally {
                if (isRunning) {
                    isRunning = false
                    if (wakeLock?.isHeld == true) wakeLock?.release()
                    stopForeground(STOP_FOREGROUND_REMOVE)
                    stopSelf()
                }
            }
        }.also { it.start() }
    }

    private fun sendJoinCommand(joinLink: String, platform: String, displayName: String) {
        val plat = platform.lowercase()
        when {
            plat == "wb" || plat == "wbstream" -> {
                val roomId = joinLink.removePrefix("wbstream://").trim()
                val json = JSONObject().apply {
                    put("displayName", displayName)
                    put("roomId", roomId)
                    put("tunnelMode", "video")
                    put("vp8Fps", 24)
                    put("vp8Batch", 30)
                    put("dualTrack", false)
                }
                writeStdin("JOIN:$json")
            }
            plat == "telemost" || plat == "tm" -> {
                val json = JSONObject().apply {
                    put("displayName", displayName)
                    put("joinLink", joinLink)
                    put("vp8Fps", 24)
                    put("vp8Batch", 30)
                    put("dualTrack", false)
                }
                writeStdin("JOIN:$json")
            }
            else -> {
                val json = JSONObject().apply {
                    put("joinLink", joinLink)
                    put("displayName", displayName)
                    put("tunnelMode", "dc")
                    put("vp8Fps", 24)
                    put("vp8Batch", 30)
                    put("dualTrack", false)
                }
                writeStdin("AUTH:$json")
            }
        }
    }

    private fun handleRelayLine(line: String) {
        when {
            line.startsWith("RESOLVE:") -> {
                val hostname = line.removePrefix("RESOLVE:")
                try {
                    val all = InetAddress.getAllByName(hostname)
                    val address = all.firstOrNull { it is Inet4Address } ?: all.first()
                    writeStdin(address.hostAddress ?: "")
                } catch (_: Exception) {
                    writeStdin("")
                }
            }
            line.startsWith("STATUS:") -> {
                val status = line.removePrefix("STATUS:")
                addLog("STATUS: $status")
                when {
                    status == "TUNNEL_CONNECTED" -> onConnected?.invoke()
                    status.startsWith("CAPTCHA:") -> {
                        val url = status.removePrefix("CAPTCHA:")
                        onCaptchaUrl?.invoke(url)
                        addLog("CAPTCHA required: $url")
                    }
                    status.startsWith("ERROR:") -> addLog("ERROR: $status")
                }
            }
            else -> addLog(line)
        }
    }

    @Synchronized
    private fun writeStdin(line: String) {
        if (stdinWriter == null) {
            pendingCommands.add(line)
            return
        }
        try {
            stdinWriter?.write(line)
            stdinWriter?.newLine()
            stdinWriter?.flush()
        } catch (e: Exception) {
            addLog("writeStdin error: ${e.message}")
        }
    }

    private fun stopRelay() {
        addLog("=== Остановка whitelist-bypass ===")
        isRunning = false
        try {
            stdinWriter?.close()
        } catch (_: Exception) {}
        stdinWriter = null
        val activeProcess = process
        process = null
        activeProcess?.let { p ->
            try {
                p.destroy()
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    if (!p.waitFor(1500, TimeUnit.MILLISECONDS)) {
                        p.destroyForcibly()
                    }
                } else {
                    p.waitFor()
                }
            } catch (_: Exception) {}
        }
        relayThread?.interrupt()
        relayThread = null
        if (wakeLock?.isHeld == true) wakeLock?.release()
    }

    override fun onDestroy() {
        stopRelay()
        super.onDestroy()
    }
}
