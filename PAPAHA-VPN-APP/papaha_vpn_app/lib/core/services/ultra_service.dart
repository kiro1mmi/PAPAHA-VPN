import '../../data/models/ultra_config.dart';
import 'api_service.dart';

class UltraService {
  UltraService(this._api);

  final ApiService _api;
  UltraConfig? _cached;

  UltraConfig? get cached => _cached;

  Future<UltraConfig?> fetchConfig({bool forceRefresh = false}) async {
    if (!forceRefresh && _cached != null && _cached!.isValid) {
      return _cached;
    }

    try {
      final data = await _api.getUltraConfig();
      final cfg = UltraConfig.fromJson(data);
      if (cfg.isValid) {
        _cached = cfg;
        return cfg;
      }
    } catch (_) {}

    return null;
  }

  Future<UltraConfig?> fetchWithRetry({int excludeLinkId = 0}) async {
    for (var attempt = 0; attempt < 3; attempt++) {
      try {
        final data = await _api.getUltraConfig(excludeLinkId: excludeLinkId);
        final cfg = UltraConfig.fromJson(data);
        if (cfg.isValid) {
          _cached = cfg;
          return cfg;
        }
      } catch (_) {}
    }
    return null;
  }

  Future<void> reportLinkFailure(int linkId) async {
    try {
      await _api.reportUltraLinkFailure(linkId);
    } catch (_) {}
    if (_cached?.linkId == linkId) _cached = null;
  }

  void clearCache() => _cached = null;
}
