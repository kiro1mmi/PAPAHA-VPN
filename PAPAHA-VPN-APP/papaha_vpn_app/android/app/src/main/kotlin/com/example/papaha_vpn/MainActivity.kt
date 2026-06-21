package com.example.papaha_vpn

import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {

    companion object {
        const val APPS_CHANNEL = "com.example.papaha_vpn/apps"
        const val BYPASS_CHANNEL = "com.papaha.vpn/bypass"
        const val BYPASS_LOGS_CHANNEL = "com.papaha.vpn/bypass_logs"
        // Legacy TURN channel (deprecated, kept for compatibility)
        const val TURN_CHANNEL = "com.papaha.vpn/turn"
        const val TURN_LOGS_CHANNEL = "com.papaha.vpn/turn_logs"
    }

    private var bypassHandler: WhitelistBypassHandler? = null
    private var turnHandler: VkTurnProxyHandler? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        bypassHandler = WhitelistBypassHandler(this)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, BYPASS_CHANNEL)
            .setMethodCallHandler(bypassHandler)

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, BYPASS_LOGS_CHANNEL)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    bypassHandler?.setLogSink(events)
                }
                override fun onCancel(arguments: Any?) {
                    bypassHandler?.setLogSink(null)
                }
            })

        turnHandler = VkTurnProxyHandler(this)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, TURN_CHANNEL)
            .setMethodCallHandler(turnHandler)

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, TURN_LOGS_CHANNEL)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    turnHandler?.setLogSink(events)
                }
                override fun onCancel(arguments: Any?) {
                    turnHandler?.setLogSink(null)
                }
            })

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, APPS_CHANNEL)
            .setMethodCallHandler { call, result ->
                if (call.method == "getInstalledApps") {
                    try {
                        val pm = packageManager
                        val seen = HashSet<String>()
                        val apps = mutableListOf<Map<String, String>>()

                        fun addApp(pkgName: String, label: String) {
                            if (pkgName == packageName) return
                            if (!seen.add(pkgName)) return
                            apps.add(
                                mapOf(
                                    "packageName" to pkgName,
                                    "label" to label.ifBlank { pkgName }
                                )
                            )
                        }

                        @Suppress("DEPRECATION")
                        val installed = pm.getInstalledApplications(PackageManager.GET_META_DATA)
                        for (appInfo in installed) {
                            val pkg = appInfo.packageName ?: continue
                            val label = try {
                                pm.getApplicationLabel(appInfo).toString()
                            } catch (_: Exception) {
                                pkg
                            }
                            addApp(pkg, label)
                        }

                        val launchIntent = Intent(Intent.ACTION_MAIN)
                            .addCategory(Intent.CATEGORY_LAUNCHER)
                        val resolveInfos = pm.queryIntentActivities(launchIntent, 0)
                        for (ri in resolveInfos) {
                            val pkgName = ri.activityInfo?.packageName ?: continue
                            val label = try {
                                ri.loadLabel(pm).toString()
                            } catch (_: Exception) {
                                pkgName
                            }
                            if (seen.contains(pkgName)) {
                                val idx = apps.indexOfFirst { it["packageName"] == pkgName }
                                if (idx >= 0 && label.isNotBlank()) {
                                    apps[idx] = mapOf(
                                        "packageName" to pkgName,
                                        "label" to label
                                    )
                                }
                            } else {
                                addApp(pkgName, label)
                            }
                        }

                        result.success(
                            apps.sortedBy { (it["label"] as String).lowercase() }
                        )
                    } catch (e: Exception) {
                        result.error("APPS_ERROR", e.message, null)
                    }
                } else {
                    result.notImplemented()
                }
            }
    }
}
