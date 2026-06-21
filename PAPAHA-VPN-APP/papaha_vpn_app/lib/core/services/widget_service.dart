import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Сохранение статуса VPN (для будущих виджетов).
class WidgetService {
  static const String _statusKey = 'widget_vpn_status';

  static Future<void> updateVpnStatus(bool isConnected) async {
    if (kIsWeb) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_statusKey, isConnected ? 'connected' : 'disconnected');
    } catch (e) {
      debugPrint('WidgetService: $e');
    }
  }
}
