import 'dart:convert';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../services/api_service.dart';
import '../services/mock_service.dart';
import '../services/device_service.dart';
import '../../data/models/user_model.dart';

// Switch: true = mock (dev without server), false = real API
const bool kUseMock = false;

final telegramIdProvider = StateProvider<int?>((ref) => null);

final userRefreshProvider = StateProvider<int>((ref) => 0);

final userAsyncProvider = FutureProvider<UserModel>((ref) async {
  ref.watch(userRefreshProvider);

  if (kUseMock) {
    MockService.applyDailyChargeIfNeeded();
    final data = MockService.getUser(DeviceService.deviceId);
    return UserModel.fromJson(data);
  }

  final api = ref.read(apiServiceProvider);

  try {
    final data = await api.getOrCreateUser();
    final user = UserModel.fromJson(data);

    // Кешируем баланс и ключи локально
    await _cacheUserData(data);

    return user;
  } catch (e) {
    // При ошибке сети — возвращаем кешированные данные
    final cached = await _getCachedUserData();
    if (cached != null) {
      return UserModel.fromJson(cached);
    }
    rethrow;
  }
});

/// Кешируем данные пользователя (баланс + ключи) в SharedPreferences
Future<void> _cacheUserData(Map<String, dynamic> data) async {
  try {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('cached_user_data', jsonEncode(data));
  } catch (_) {}
}

/// Получаем кешированные данные
Future<Map<String, dynamic>?> _getCachedUserData() async {
  try {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString('cached_user_data');
    if (raw != null) {
      return jsonDecode(raw) as Map<String, dynamic>;
    }
  } catch (_) {}
  return null;
}

void refreshUser(WidgetRef ref) {
  ref.read(userRefreshProvider.notifier).state++;
}

Future<void> saveTelegramId(int id) async {
  // Save to shared prefs or API
}
