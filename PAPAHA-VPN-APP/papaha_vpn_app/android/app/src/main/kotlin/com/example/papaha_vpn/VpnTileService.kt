package com.example.papaha_vpn

import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import androidx.annotation.RequiresApi

/**
 * Плитка в шторке (Quick Settings).
 *
 * Реальный VPN-движок живёт во Flutter (flutter_v2ray_plus). Поэтому плитка
 * НЕ запускает отдельный нативный сервис (он не работал), а открывает приложение
 * с командой toggle — Flutter сам подключает/отключает VPN через рабочий движок.
 *
 * Состояние плитки берётся из SharedPreferences, куда Flutter пишет актуальный
 * статус (widget_vpn_status). Так плитка горит "включено", даже если VPN включили
 * из самого приложения.
 */
@RequiresApi(Build.VERSION_CODES.N)
class VpnTileService : TileService() {

    companion object {
        const val PREFS_NAME = "FlutterSharedPreferences"
        const val KEY_VPN_STATUS = "flutter.widget_vpn_status"
        const val ACTION_TOGGLE_VPN = "com.example.papaha_vpn.WIDGET_TOGGLE_VPN"
    }

    private fun isConnected(): Boolean {
        val prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
        return prefs.getString(KEY_VPN_STATUS, "disconnected") == "connected"
    }

    override fun onStartListening() {
        super.onStartListening()
        updateTile()
    }

    override fun onTileAdded() {
        super.onTileAdded()
        updateTile()
    }

    override fun onClick() {
        super.onClick()
        // Открываем приложение с командой toggle. Flutter переключит VPN через
        // рабочий движок flutter_v2ray_plus и обновит статус плитки.
        val launchIntent = Intent(this, MainActivity::class.java).apply {
            action = ACTION_TOGGLE_VPN
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP or
                    Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            // Android 14+: нужен PendingIntent для запуска активити из плитки
            val pi = android.app.PendingIntent.getActivity(
                this, 0, launchIntent,
                android.app.PendingIntent.FLAG_IMMUTABLE or
                    android.app.PendingIntent.FLAG_UPDATE_CURRENT
            )
            startActivityAndCollapse(pi)
        } else {
            @Suppress("DEPRECATION")
            startActivityAndCollapse(launchIntent)
        }
    }

    private fun updateTile() {
        val tile = qsTile ?: return
        val connected = isConnected()
        tile.label = "PAPAHA VPN"
        tile.state = if (connected) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        tile.icon = Icon.createWithResource(this, R.drawable.ic_tile_papaha)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            tile.subtitle = if (connected) "Включён" else "Выключен"
        }
        tile.updateTile()
    }
}
