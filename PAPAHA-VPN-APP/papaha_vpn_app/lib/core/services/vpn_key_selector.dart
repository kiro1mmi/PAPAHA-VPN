/// Выбор и сортировка VLESS-ключей: приоритет «белых» / RU-инбаундов для обхода.
class VpnKeySelector {
  static const _whitelistHints = [
    'белый',
    'whitelist',
    'white',
    'max.ru',
    'max',
    'ru-',
    'ru ',
    'обход',
    'rkn',
    'userapi',
    'yandex',
    'ozon',
    'sber',
  ];

  static const _deprioritize = [
    'germany',
    'deutsch',
    'auto',
    'usa',
    'nl',
  ];

  static int score(String key) {
    final label = _label(key).toLowerCase();
    var s = 0;
    for (final h in _whitelistHints) {
      if (label.contains(h)) s += 100;
    }
    for (final d in _deprioritize) {
      if (label.contains(d)) s -= 20;
    }
    return s;
  }

  static String _label(String key) {
    try {
      final i = key.indexOf('#');
      if (i >= 0 && i < key.length - 1) {
        return Uri.decodeComponent(key.substring(i + 1));
      }
    } catch (_) {}
    return key;
  }

  /// Ключи от лучшего к худшему для подключения в РФ.
  static List<String> sortByPriority(List<String> keys) {
    final copy = List<String>.from(keys);
    copy.sort((a, b) => score(b).compareTo(score(a)));
    return copy;
  }

  static String? bestKey(List<String> keys, {String? preferred}) {
    if (keys.isEmpty) return null;
    if (preferred != null && keys.contains(preferred)) return preferred;
    return sortByPriority(keys).first;
  }
}
