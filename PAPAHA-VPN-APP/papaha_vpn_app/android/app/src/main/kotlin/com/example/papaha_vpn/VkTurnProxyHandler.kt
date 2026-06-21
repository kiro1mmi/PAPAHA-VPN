package com.example.papaha_vpn

import android.content.Intent
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

class VkTurnProxyHandler(private val activity: MainActivity) : MethodChannel.MethodCallHandler {

    private var logSink: EventChannel.EventSink? = null
    private var connectedNotified = false

    fun setLogSink(sink: EventChannel.EventSink?) {
        logSink = sink
        VkTurnProxyService.onLogLine = { line ->
            activity.runOnUiThread {
                logSink?.success(line)
            }
        }
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "start" -> {
                val peer = call.argument<String>("peer")
                val vkLink = call.argument<String>("vkLink")
                if (peer.isNullOrBlank() || vkLink.isNullOrBlank()) {
                    result.error("INVALID_ARGS", "peer и vkLink обязательны", null)
                    return
                }
                val listen = call.argument<String>("listen") ?: "127.0.0.1:9000"
                val threads = call.argument<Int>("threads") ?: 4
                val useUdp = call.argument<Boolean>("useUdp") ?: true

                connectedNotified = false
                VkTurnProxyService.onConnected = {
                    if (!connectedNotified) {
                        connectedNotified = true
                        activity.runOnUiThread {
                            logSink?.success("__CONNECTED__")
                        }
                    }
                }

                val intent = Intent(activity, VkTurnProxyService::class.java).apply {
                    action = VkTurnProxyService.ACTION_START
                    putExtra(VkTurnProxyService.EXTRA_PEER, peer)
                    putExtra(VkTurnProxyService.EXTRA_VK_LINK, vkLink)
                    putExtra(VkTurnProxyService.EXTRA_LISTEN, listen)
                    putExtra(VkTurnProxyService.EXTRA_THREADS, threads)
                    putExtra(VkTurnProxyService.EXTRA_USE_UDP, useUdp)
                }
                activity.startForegroundService(intent)
                result.success(true)
            }
            "stop" -> {
                val intent = Intent(activity, VkTurnProxyService::class.java).apply {
                    action = VkTurnProxyService.ACTION_STOP
                }
                activity.startService(intent)
                result.success(true)
            }
            "isRunning" -> result.success(VkTurnProxyService.isRunning)
            "getLogs" -> result.success(VkTurnProxyService.getRecentLogs())
            else -> result.notImplemented()
        }
    }
}
