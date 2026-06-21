import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

class NotificationService {
  static final _plugin = FlutterLocalNotificationsPlugin();
  static bool _initialized = false;

  static Future<void> init() async {
    if (_initialized || kIsWeb) return;
    const android = AndroidInitializationSettings('@mipmap/ic_launcher');
    const ios = DarwinInitializationSettings();
    await _plugin.initialize(
      const InitializationSettings(android: android, iOS: ios),
    );
    _initialized = true;
  }

  /// Показывает уведомление о низком балансе
  static Future<void> showLowBalance(double balance) async {
    if (kIsWeb || !_initialized) return;
    final days = (balance / 4.97).floor();
    await _plugin.show(
      1001,
      '⚠️ Баланс скоро закончится',
      'Осталось ${balance.toStringAsFixed(0)} ₽ (~$days дн). Пополните чтобы пользоваться VPN.',
      const NotificationDetails(
        android: AndroidNotificationDetails(
          'papaha_balance', 'Баланс',
          channelDescription: 'Уведомления о балансе',
          importance: Importance.high,
          priority: Priority.high,
        ),
        iOS: DarwinNotificationDetails(),
      ),
    );
  }

  /// Уведомление о подключении друга
  static Future<void> showFriendConnected(String friendName) async {
    if (kIsWeb || !_initialized) return;
    await _plugin.show(
      1002,
      '👤 Новый друг подключился',
      '$friendName подключился к вашей подписке',
      const NotificationDetails(
        android: AndroidNotificationDetails(
          'papaha_social', 'Друзья',
          channelDescription: 'Уведомления о семейном доступе',
          importance: Importance.defaultImportance,
        ),
        iOS: DarwinNotificationDetails(),
      ),
    );
  }

  /// Проверяем баланс и показываем уведомление если мало
  static Future<void> checkBalance(double balance) async {
    if (balance > 0 && balance < 30) {
      // Меньше недели осталось
      await showLowBalance(balance);
    }
  }
}
