package com.example.papaha_vpn

import android.content.Intent
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

class WhitelistBypassHandler(private val activity: MainActivity) : MethodChannel.MethodCallHandler {

    private var logSink: EventChannel.EventSink? = null
    private var connectedNotified = false

    fun setLogSink(sink: EventChannel.EventSink?) {
        logSink = sink
        WhitelistBypassService.onLogLine = { line ->
            activity.runOnUiThread {
                logSink?.success(line)
            }
        }
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "start" -> {
                val joinLink = call.argument<String>("joinLink")
                if (joinLink.isNullOrBlank()) {
                    result.error("INVALID_ARGS", "joinLink обязателен", null)
                    return
                }
                val platform = call.argument<String>("platform") ?: "vk"
                val socksPort = call.argument<Int>("socksPort") ?: 10808
                val displayName = call.argument<String>("displayName") ?: "PAPAHA VPN"

                connectedNotified = false
                WhitelistBypassService.onConnected = {
                    if (!connectedNotified) {
                        connectedNotified = true
                        activity.runOnUiThread {
                            logSink?.success("__CONNECTED__")
                        }
                    }
                }
                WhitelistBypassService.onCaptchaUrl = { url ->
                    activity.runOnUiThread {
                        logSink?.success("__CAPTCHA__:$url")
                    }
                }

                val intent = Intent(activity, WhitelistBypassService::class.java).apply {
                    action = WhitelistBypassService.ACTION_START
                    putExtra(WhitelistBypassService.EXTRA_JOIN_LINK, joinLink)
                    putExtra(WhitelistBypassService.EXTRA_PLATFORM, platform)
                    putExtra(WhitelistBypassService.EXTRA_SOCKS_PORT, socksPort)
                    putExtra(WhitelistBypassService.EXTRA_DISPLAY_NAME, displayName)
                }
                activity.startForegroundService(intent)
                result.success(true)
            }
            "stop" -> {
                val intent = Intent(activity, WhitelistBypassService::class.java).apply {
                    action = WhitelistBypassService.ACTION_STOP
                }
                activity.startService(intent)
                result.success(true)
            }
            "isRunning" -> result.success(WhitelistBypassService.isRunning)
            "getSocksAuth" -> {
                result.success(
                    mapOf(
                        "host" to "127.0.0.1",
                        "port" to WhitelistBypassService.socksPort,
                        "user" to WhitelistBypassService.socksUser,
                        "pass" to WhitelistBypassService.socksPass
                    )
                )
            }
            "getLogs" -> result.success(WhitelistBypassService.getRecentLogs())
            else -> result.notImplemented()
        }
    }
}
