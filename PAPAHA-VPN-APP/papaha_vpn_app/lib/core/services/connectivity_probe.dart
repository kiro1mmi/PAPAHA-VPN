import 'dart:io';

/// Быстрая проверка: доступен ли прямой выход (не режим белых списков).
class ConnectivityProbe {
  /// true — прямой TCP к зарубежному IP проходит (обычный интернет).
  static Future<bool> foreignReachable({
    Duration timeout = const Duration(seconds: 2),
  }) async {
    try {
      final socket = await Socket.connect(
        '1.1.1.1',
        443,
        timeout: timeout,
      );
      socket.destroy();
      return true;
    } catch (_) {
      return false;
    }
  }
}
