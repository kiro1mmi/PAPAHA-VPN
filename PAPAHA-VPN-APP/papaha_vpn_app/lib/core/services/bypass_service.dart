import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import '../config/bypass_defaults.dart';

/// Flutter bridge to whitelist-bypass headless joiner (librelay.so).
class BypassService {
  static const _channel = MethodChannel('com.papaha.vpn/bypass');
  static const _logChannel = EventChannel('com.papaha.vpn/bypass_logs');

  static StreamSubscription<dynamic>? _logSub;
  static final _logController = StreamController<String>.broadcast();

  static Stream<String> get logs => _logController.stream;

  static Future<void> ensureLogListener() async {
    if (kIsWeb || !Platform.isAndroid) return;
    if (_logSub != null) return;
    _logSub = _logChannel.receiveBroadcastStream().listen((event) {
      if (event is String) _logController.add(event);
    });
  }

  static Future<bool> start({
    required String joinLink,
    String platform = 'vk',
    int socksPort = BypassDefaults.localSocksPort,
    String displayName = BypassDefaults.displayName,
  }) async {
    if (kIsWeb || !Platform.isAndroid) return false;
    await ensureLogListener();
    final ok = await _channel.invokeMethod<bool>('start', {
      'joinLink': joinLink,
      'platform': platform,
      'socksPort': socksPort,
      'displayName': displayName,
    });
    return ok == true;
  }

  static Future<void> stop() async {
    if (kIsWeb || !Platform.isAndroid) return;
    try {
      await _channel.invokeMethod('stop');
    } catch (_) {}
  }

  static Future<bool> isRunning() async {
    if (kIsWeb || !Platform.isAndroid) return false;
    try {
      return await _channel.invokeMethod<bool>('isRunning') ?? false;
    } catch (_) {
      return false;
    }
  }

  static Future<Map<String, dynamic>?> getSocksAuth() async {
    if (kIsWeb || !Platform.isAndroid) return null;
    try {
      final raw = await _channel.invokeMethod<Map>('getSocksAuth');
      if (raw == null) return null;
      return Map<String, dynamic>.from(raw);
    } catch (_) {
      return null;
    }
  }

  /// Ждёт WebRTC-туннель (TUNNEL_CONNECTED) от librelay.
  static Future<bool> waitForConnection({
    Duration timeout = const Duration(seconds: 20),
  }) async {
    if (kIsWeb || !Platform.isAndroid) return false;
    await ensureLogListener();
    final completer = Completer<bool>();
    late StreamSubscription<String> sub;
    final timer = Timer(timeout, () {
      if (!completer.isCompleted) completer.complete(false);
    });

    sub = logs.listen((line) {
      if (line == '__CONNECTED__' ||
          line.contains('TUNNEL_CONNECTED')) {
        if (!completer.isCompleted) completer.complete(true);
      }
    });

    final result = await completer.future;
    timer.cancel();
    await sub.cancel();
    return result;
  }

  /// Xray JSON: TUN → локальный SOCKS5 whitelist-bypass joiner.
  static String buildSocksXrayConfig({
    required String socksHost,
    required int socksPort,
    required String socksUser,
    required String socksPass,
  }) {
    final cfg = {
      'log': {'loglevel': 'warning'},
      'dns': {
        'servers': ['8.8.8.8', '1.1.1.1'],
        'queryStrategy': 'UseIPv4',
      },
      'inbounds': [
        {
          'tag': 'tun-in',
          'protocol': 'tun',
          'settings': {
            'mtu': 1280,
            'stack': 'system',
          },
          'sniffing': {
            'enabled': true,
            'destOverride': ['http', 'tls', 'quic'],
          },
        },
      ],
      'outbounds': [
        {
          'tag': 'proxy',
          'protocol': 'socks',
          'settings': {
            'servers': [
              {
                'address': socksHost,
                'port': socksPort,
                'users': [
                  {'user': socksUser, 'pass': socksPass},
                ],
              }
            ],
          },
        },
        {
          'tag': 'direct',
          'protocol': 'freedom',
          'settings': {'domainStrategy': 'UseIPv4'},
        },
      ],
      'routing': {
        'domainStrategy': 'IPIfNonMatch',
        'domainMatcher': 'hybrid',
        'rules': [
          {
            'type': 'field',
            'outboundTag': 'direct',
            'domain': ['geosite:category-ru', 'geosite:private'],
          },
          {
            'type': 'field',
            'outboundTag': 'direct',
            'ip': ['geoip:direct', 'geoip:private'],
          },
        ],
      },
    };
    return jsonEncode(cfg);
  }
}
