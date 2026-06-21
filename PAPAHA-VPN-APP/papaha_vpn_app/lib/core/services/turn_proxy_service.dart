import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import '../config/turn_defaults.dart';

class TurnProxyService {
  static const _channel = MethodChannel('com.papaha.vpn/turn');
  static const _logChannel = EventChannel('com.papaha.vpn/turn_logs');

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
    required String peer,
    required String vkLink,
    String listen = TurnDefaults.localListen,
    int threads = TurnDefaults.defaultThreads,
    bool useUdp = true,
  }) async {
    if (kIsWeb || !Platform.isAndroid) return false;
    await ensureLogListener();
    final ok = await _channel.invokeMethod<bool>('start', {
      'peer': peer,
      'vkLink': vkLink,
      'listen': listen,
      'threads': threads,
      'useUdp': useUdp,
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

  /// Ждёт DTLS-соединение от vk-turn-proxy (до [timeout])
  static Future<bool> waitForConnection({
    Duration timeout = const Duration(seconds: 12),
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
          line.toLowerCase().contains('established dtls connection')) {
        if (!completer.isCompleted) completer.complete(true);
      }
    });

    final result = await completer.future;
    timer.cancel();
    await sub.cancel();
    return result;
  }

  /// Xray JSON: TUN через WireGuard outbound → локальный vk-turn-proxy
  static String buildWireGuardXrayConfig({
    String? clientPrivateKey,
    String? serverPublicKey,
    String? clientIp,
    String endpoint = TurnDefaults.localListen,
  }) {
    final priv = clientPrivateKey ?? TurnDefaults.wgClientPrivateKey;
    final pub = serverPublicKey ?? TurnDefaults.wgServerPublicKey;
    final ip = clientIp ?? TurnDefaults.wgClientIp;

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
          'protocol': 'wireguard',
          'settings': {
            'secretKey': priv,
            'address': [ip],
            'peers': [
              {
                'publicKey': pub,
                'endpoint': endpoint,
                'keepAlive': 25,
              }
            ],
            'mtu': 1280,
            'domainStrategy': 'ForceIPv4',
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
          {
            'type': 'field',
            'outboundTag': 'direct',
            'ip': ['geoip:private'],
          },
        ],
      },
    };
    return jsonEncode(cfg);
  }
}
