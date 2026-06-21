import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_v2ray_plus/flutter_v2ray.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'settings_provider.dart';
import '../services/widget_service.dart';
import '../services/bypass_service.dart';
import '../services/ultra_service.dart';
import '../services/api_service.dart';
import '../services/vpn_key_selector.dart';
import '../services/connectivity_probe.dart';
import '../../data/models/ultra_config.dart';

enum VpnStatus { disconnected, connecting, connected, error }

/// Активный канал: прямой VLESS или обход whitelist-bypass (VK/WB).
enum ConnectionChannel { none, direct, bypass }

class VpnState {
  final VpnStatus status;
  final int? pingMs;
  final String? errorMessage;
  final String? activeServer;
  final String? selectedKey;
  final Duration connectionDuration;
  final int uploadSpeed;
  final int downloadSpeed;
  final ConnectionChannel channel;
  final String? bypassPlatform;

  const VpnState({
    this.status = VpnStatus.disconnected,
    this.pingMs,
    this.errorMessage,
    this.activeServer,
    this.selectedKey,
    this.connectionDuration = Duration.zero,
    this.uploadSpeed = 0,
    this.downloadSpeed = 0,
    this.channel = ConnectionChannel.none,
    this.bypassPlatform,
  });

  bool get ultraEnabled => channel == ConnectionChannel.bypass;

  VpnState copyWith({
    VpnStatus? status,
    int? pingMs,
    String? errorMessage,
    String? activeServer,
    String? selectedKey,
    Duration? connectionDuration,
    int? uploadSpeed,
    int? downloadSpeed,
    ConnectionChannel? channel,
    String? bypassPlatform,
  }) =>
      VpnState(
        status: status ?? this.status,
        pingMs: pingMs ?? this.pingMs,
        errorMessage: errorMessage ?? this.errorMessage,
        activeServer: activeServer ?? this.activeServer,
        selectedKey: selectedKey ?? this.selectedKey,
        connectionDuration: connectionDuration ?? this.connectionDuration,
        uploadSpeed: uploadSpeed ?? this.uploadSpeed,
        downloadSpeed: downloadSpeed ?? this.downloadSpeed,
        channel: channel ?? this.channel,
        bypassPlatform: bypassPlatform ?? this.bypassPlatform,
      );
}

class VpnNotifier extends StateNotifier<VpnState> {
  final UltraService _ultra;
  final FlutterV2ray _v2ray = FlutterV2ray();
  Timer? _durationTimer;
  Timer? _pingTimer;
  DateTime? _connectedAt;
  Set<String> _excludedApps = {};
  List<String> _lastKeys = [];
  bool _routingEnabled = true;
  bool _autoRouting = true;
  UltraConfig? _activeUltra;
  bool _isSwitching = false;
  bool _userWantsOn = false;
  bool _connectInProgress = false;
  int _connectGeneration = 0;
  Completer<bool>? _connectCompleter;
  String? _selectedServer;

  VpnNotifier(ApiService api)
      : _ultra = UltraService(api),
        super(const VpnState()) {
    if (!kIsWeb && (Platform.isAndroid || Platform.isIOS)) {
      _initAndroid();
      if (Platform.isAndroid) {
        _ultra.fetchConfig();
      }
    }
  }

  Future<List<String>> _loadCachedKeys() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString('cached_user_data');
      if (raw == null) return [];
      final data = jsonDecode(raw) as Map<String, dynamic>;
      final keys = data['all_keys'];
      if (keys is List) return keys.cast<String>();
      return [];
    } catch (_) {
      return [];
    }
  }

  void _initAndroid() {
    _v2ray.initializeVless(
      notificationIconResourceType: 'mipmap',
      notificationIconResourceName: 'ic_notification',
    );

    _v2ray.onStatusChanged.listen((status) {
      switch (status.state) {
        case 'CONNECTED':
          _isSwitching = false;
          if (_connectCompleter != null && !_connectCompleter!.isCompleted) {
            _connectCompleter!.complete(true);
          }
          if (state.status != VpnStatus.connected) {
            _connectedAt = DateTime.now();
            _startDurationTimer();
            _startPingTimer();
            state = state.copyWith(status: VpnStatus.connected, errorMessage: null);
            WidgetService.updateVpnStatus(true);
          }
          break;
        case 'CONNECTING':
          state = state.copyWith(status: VpnStatus.connecting);
          break;
        case 'DISCONNECTED':
          if (_isSwitching) break;
          if (_connectCompleter != null && !_connectCompleter!.isCompleted) {
            _connectCompleter!.complete(false);
          }
          // Переподключаем только после успешного сеанса, не во время попытки connect()
          if (_userWantsOn && !_connectInProgress) {
            _autoReconnect();
            break;
          }
          _stopDurationTimer();
          _stopPingTimer();
          state = state.copyWith(
            status: VpnStatus.disconnected,
            pingMs: null,
            connectionDuration: Duration.zero,
            uploadSpeed: 0,
            downloadSpeed: 0,
          );
          WidgetService.updateVpnStatus(false);
          break;
      }
    });
  }

  void updateExcludedApps(Set<String> apps) {
    _excludedApps = apps;
  }

  void updateRouting(bool enabled) {
    _routingEnabled = enabled;
  }

  void updateAutoRouting(bool enabled) {
    _autoRouting = enabled;
  }

  /// Авто-обход: одна кнопка VPN, без ручного переключателя УЛЬТРА.
  Future<void> toggleUltra({required bool enabled, required List<String> keys}) async {
    if (keys.isNotEmpty) _lastKeys = keys;
    if (state.status == VpnStatus.connected ||
        state.status == VpnStatus.connecting) {
      _userWantsOn = true;
      _ultra.clearCache();
      _activeUltra = null;
      await _stopCurrentTunnel();
      await _connect(keys.isNotEmpty ? keys : _lastKeys);
    }
  }

  Future<bool> _connectViaUltra({
    Duration waitTimeout = const Duration(seconds: 20),
    int attempts = 2,
  }) async {
    var excludeId = 0;
    for (var attempt = 0; attempt < attempts; attempt++) {
      final cfg = await _ultra.fetchWithRetry(excludeLinkId: excludeId);
      if (cfg == null || !cfg.isValid || cfg.joinLink.isEmpty) {
        return false;
      }
      _activeUltra = cfg;

      await BypassService.start(
        joinLink: cfg.joinLink,
        platform: cfg.platform,
      );

      final connected = await BypassService.waitForConnection(timeout: waitTimeout);
      if (connected) return true;

      await BypassService.stop();
      if (cfg.linkId != null) {
        await _ultra.reportLinkFailure(cfg.linkId!);
        excludeId = cfg.linkId!;
      }
    }
    return false;
  }

  Future<void> _stopCurrentTunnel() async {
    if (kIsWeb || (!Platform.isAndroid && !Platform.isIOS)) return;
    _connectGeneration++;
    _connectCompleter?.complete(false);
    _connectCompleter = null;
    _isSwitching = true;
    try {
      await _v2ray.stopVless();
      if (Platform.isAndroid) await BypassService.stop();
    } catch (_) {}
    await Future.delayed(const Duration(milliseconds: 600));
    _isSwitching = false;
  }

  Future<bool> _awaitVpnConnected(Duration timeout) async {
    if (state.status == VpnStatus.connected) return true;
    _connectCompleter?.complete(false);
    _connectCompleter = Completer<bool>();
    try {
      return await _connectCompleter!.future.timeout(
        timeout,
        onTimeout: () => false,
      );
    } finally {
      _connectCompleter = null;
    }
  }

  void _startDurationTimer() {
    _durationTimer?.cancel();
    _connectedAt ??= DateTime.now();
    _durationTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      if (state.status == VpnStatus.connected && _connectedAt != null) {
        state = state.copyWith(
          connectionDuration: DateTime.now().difference(_connectedAt!),
        );
      }
    });
  }

  void _stopDurationTimer() {
    _durationTimer?.cancel();
    _durationTimer = null;
    _connectedAt = null;
  }

  void _startPingTimer() {
    _pingTimer?.cancel();
    _doPing();
    _pingTimer = Timer.periodic(const Duration(seconds: 10), (_) {
      if (!mounted) return;
      if (state.status == VpnStatus.connected) _doPing();
    });
  }

  void _stopPingTimer() {
    _pingTimer?.cancel();
    _pingTimer = null;
  }

  Future<void> _doPing() async {
    final int ping;
    if (state.channel == ConnectionChannel.bypass) {
      ping = await _pingHostPort('127.0.0.1:10808');
    } else {
      final key = _selectedServer ?? (_lastKeys.isNotEmpty ? _lastKeys.first : null);
      if (key == null) return;
      ping = await _tcpPing(key);
    }
    if (ping > 0 && mounted && state.status == VpnStatus.connected) {
      state = state.copyWith(pingMs: ping);
    }
  }

  Future<int> _pingHostPort(String hostPort) async {
    try {
      final parts = hostPort.split(':');
      if (parts.length < 2) return -1;
      final host = parts[0];
      final port = int.tryParse(parts[1]);
      if (host.isEmpty || port == null || port == 0) return -1;
      final sw = Stopwatch()..start();
      final socket = await Socket.connect(host, port,
          timeout: const Duration(seconds: 3));
      sw.stop();
      socket.destroy();
      return sw.elapsedMilliseconds;
    } catch (_) {
      return -1;
    }
  }

  Future<void> toggle({required List<String> keys}) async {
    if (keys.isNotEmpty) _lastKeys = keys;
    if (state.status == VpnStatus.connected || state.status == VpnStatus.connecting) {
      _userWantsOn = false;
      await _disconnect();
    } else {
      _userWantsOn = true;
      if (_selectedServer == null && keys.isNotEmpty) {
        _selectedServer = keys.first;
      }
      if (_selectedServer != null) {
        state = state.copyWith(selectedKey: _selectedServer);
      }
      await _connect(keys.isNotEmpty ? keys : _lastKeys);
    }
  }

  // Автопереподключение при спонтанном обрыве (пользователь хочет, чтобы VPN был включён)
  bool _reconnecting = false;
  Future<void> _autoReconnect() async {
    if (_reconnecting || !_userWantsOn) return;
    _reconnecting = true;
    state = state.copyWith(status: VpnStatus.connecting);
    try {
      final keys = _selectedServer != null ? [_selectedServer!] : _lastKeys;
      if (keys.isNotEmpty) {
        await Future.delayed(const Duration(milliseconds: 500));
        await _connect(keys);
      }
    } catch (_) {} finally {
      _reconnecting = false;
    }
  }

  Future<void> connectToServer(String key) async {
    _userWantsOn = true;
    _selectedServer = key;
    state = state.copyWith(
      status: VpnStatus.connecting,
      activeServer: _keyLabel(key),
      selectedKey: key,
      errorMessage: null,
    );

    try {
      await _stopCurrentTunnel();
      await _connect([key]);
    } catch (e) {
      state = state.copyWith(status: VpnStatus.error, errorMessage: e.toString());
    }
  }

  String _keyLabel(String key) {
    try {
      final i = key.indexOf('#');
      if (i >= 0 && i < key.length - 1) {
        return Uri.decodeComponent(key.substring(i + 1));
      }
    } catch (_) {}
    return 'Сервер';
  }

  Future<void> _connect(List<String> keys) async {
    if (keys.isEmpty) {
      state = state.copyWith(
        status: VpnStatus.error,
        errorMessage: 'Нет доступных серверов. Обновите конфигурацию.',
      );
      return;
    }

    state = state.copyWith(status: VpnStatus.connecting, errorMessage: null);
    _connectInProgress = true;
    final gen = ++_connectGeneration;

    try {
      if (kIsWeb) {
        await Future.delayed(const Duration(milliseconds: 600));
        _connectedAt = DateTime.now();
        _startDurationTimer();
        final bestKey = keys.first;
        final ping = await _tcpPing(bestKey);
        state = state.copyWith(
          status: VpnStatus.connected,
          pingMs: ping > 0 ? ping : 42,
          activeServer: bestKey,
        );
        _startPingTimer();
        WidgetService.updateVpnStatus(true);
        return;
      }

      if (!Platform.isAndroid && !Platform.isIOS) {
        state = state.copyWith(
          status: VpnStatus.error,
          errorMessage: 'VPN поддерживается только на Android и iOS',
        );
        return;
      }

      if (Platform.isAndroid) {
        final ok = await _connectAndroidSmart(keys, gen);
        if (ok) return;
        if (gen != _connectGeneration) return;
        state = state.copyWith(
          status: VpnStatus.error,
          errorMessage:
              'Не удалось подключиться. Попробуйте другой сервер или обновите протоколы.',
        );
        return;
      }

      final key = _selectedServer ?? keys.first;
      final ok = await _connectIosVless(key, gen: gen);
      if (ok) return;
      if (gen != _connectGeneration) return;
      state = state.copyWith(
        status: VpnStatus.error,
        errorMessage: state.errorMessage ?? 'Не удалось подключиться',
      );
    } catch (e) {
      if (gen != _connectGeneration) return;
      state = state.copyWith(
        status: VpnStatus.error,
        errorMessage: e.toString(),
      );
    } finally {
      if (gen == _connectGeneration) _connectInProgress = false;
    }
  }

  /// Android: умное подключение — VLESS напрямую или авто-обход whitelist-bypass.
  Future<bool> _connectAndroidSmart(List<String> keys, int gen) async {
    final sorted = VpnKeySelector.sortByPriority(keys);
    if (sorted.isEmpty) {
      state = state.copyWith(
        status: VpnStatus.connecting,
        errorMessage: 'Нет доступных серверов',
      );
      return false;
    }

    final foreignOk = await ConnectivityProbe.foreignReachable();
    if (gen != _connectGeneration) return false;

    if (!foreignOk) {
      final bypassOk = await _tryBypassChannel(sorted, gen);
      if (bypassOk) return true;
      if (gen != _connectGeneration) return false;
    }

    for (var i = 0; i < sorted.length && i < 3; i++) {
      final key = sorted[i];
      if (gen != _connectGeneration) return false;
      final label = _keyLabel(key);
      state = state.copyWith(
        status: VpnStatus.connecting,
        activeServer: label,
        channel: ConnectionChannel.none,
        errorMessage: null,
      );
      await _saveLastVless(key);
      _selectedServer = key;

      if (await _tryDirectVless(key, gen: gen)) {
        state = state.copyWith(channel: ConnectionChannel.direct);
        return true;
      }
      if (gen != _connectGeneration) return false;
      await _stopCurrentTunnel();
    }

    final bypassOk = await _tryBypassChannel(sorted, gen);
    if (bypassOk) return true;
    if (gen != _connectGeneration) return false;

    return false;
  }

  Future<bool> _tryDirectVless(String key, {required int gen}) async {
    final parser = FlutterV2ray.parseFromURL(key);
    final rawConfig = parser.getFullConfiguration();
    if (rawConfig.isEmpty) return false;
    return _startTunnel(
      _optimizeConfig(rawConfig),
      gen: gen,
      tunnelTimeout: const Duration(seconds: 18),
    );
  }

  Future<bool> _tryBypassChannel(List<String> keys, int gen) async {
    final label = _keyLabel(keys.first);
    state = state.copyWith(
      status: VpnStatus.connecting,
      activeServer: label,
      channel: ConnectionChannel.none,
      errorMessage: null,
    );

    final ultraOk = await _connectViaUltra(
      waitTimeout: const Duration(seconds: 20),
      attempts: 2,
    );
    if (gen != _connectGeneration) return false;
    if (!ultraOk || _activeUltra == null) return false;

    final u = _activeUltra!;
    final auth = await BypassService.getSocksAuth();
    if (auth == null) return false;

    final config = BypassService.buildSocksXrayConfig(
      socksHost: auth['host'] as String? ?? '127.0.0.1',
      socksPort: (auth['port'] as num?)?.toInt() ?? 10808,
      socksUser: auth['user'] as String? ?? '',
      socksPass: auth['pass'] as String? ?? '',
    );
    state = state.copyWith(
      channel: ConnectionChannel.bypass,
      bypassPlatform: u.platformLabel,
    );
    final ok = await _startTunnel(
      config,
      gen: gen,
      tunnelTimeout: const Duration(seconds: 25),
    );
    if (!ok) {
      _activeUltra = null;
      state = state.copyWith(
        channel: ConnectionChannel.none,
        bypassPlatform: null,
      );
      try {
        await BypassService.stop();
      } catch (_) {}
    }
    return ok;
  }

  /// iOS: прямой VLESS по выбранному ключу.
  Future<bool> _connectIosVless(String key, {required int gen}) async {
    state = state.copyWith(
      status: VpnStatus.connecting,
      activeServer: _keyLabel(key),
      errorMessage: null,
      channel: ConnectionChannel.direct,
    );

    final parser = FlutterV2ray.parseFromURL(key);
    final rawConfig = parser.getFullConfiguration();
    if (rawConfig.isEmpty) {
      state = state.copyWith(
        status: VpnStatus.connecting,
        errorMessage: 'Не удалось разобрать VPN-ключ',
      );
      return false;
    }
    return _startTunnel(_optimizeConfig(rawConfig), gen: gen);
  }

  Future<bool> _startTunnel(
    String config, {
    required int gen,
    Duration tunnelTimeout = const Duration(seconds: 35),
  }) async {
    final allowed = await _v2ray.requestPermission();
    if (!allowed && Platform.isAndroid) {
      state = state.copyWith(
        status: VpnStatus.connecting,
        errorMessage: 'Разрешение на VPN отклонено',
      );
      return false;
    }

    try {
      await _v2ray.startVless(
        remark: 'PAPAHA VPN',
        config: config,
        blockedApps: Platform.isAndroid && _excludedApps.isNotEmpty
            ? _excludedApps.toList()
            : null,
        bypassSubnets: (Platform.isIOS && _routingEnabled) ? _ruSubnets : null,
        dnsServers: const ['8.8.8.8', '1.1.1.1'],
        proxyOnly: Platform.isIOS,
        showNotificationDisconnectButton: true,
        notificationDisconnectButtonName: 'Отключить',
      );
    } catch (e) {
      state = state.copyWith(
        status: VpnStatus.connecting,
        errorMessage: e.toString(),
      );
      return false;
    }

    if (gen != _connectGeneration) return false;

    final connected = await _awaitVpnConnected(tunnelTimeout);
    if (gen != _connectGeneration) return false;
    if (!connected) {
      state = state.copyWith(
        status: VpnStatus.connecting,
        errorMessage: 'Таймаут подключения VPN',
      );
      return false;
    }
    return true;
  }

  Future<void> _disconnect() async {
    _userWantsOn = false;
    try {
      if (!kIsWeb && Platform.isAndroid) {
        await _v2ray.stopVless();
        await BypassService.stop();
      }
    } catch (_) {}
    _stopDurationTimer();
    _stopPingTimer();
    _activeUltra = null;
    WidgetService.updateVpnStatus(false);
    state = state.copyWith(
      status: VpnStatus.disconnected,
      pingMs: null,
      connectionDuration: Duration.zero,
      uploadSpeed: 0,
      downloadSpeed: 0,
      channel: ConnectionChannel.none,
      bypassPlatform: null,
    );
  }

  Future<int> _tcpPing(String key) async {
    try {
      final uri = Uri.tryParse(key.split('#').first);
      if (uri == null) return -1;
      final host = uri.host;
      final port = uri.port;
      if (host.isEmpty || port == 0) return -1;
      final sw = Stopwatch()..start();
      final socket = await Socket.connect(host, port,
          timeout: const Duration(seconds: 3));
      sw.stop();
      socket.destroy();
      return sw.elapsedMilliseconds;
    } catch (_) {
      return -1;
    }
  }

  Future<void> _saveLastVless(String key) async {
    if (kIsWeb) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('widget_last_vless', key);
    } catch (_) {}
  }

  /// Оптимизирует xray конфиг как в Happ: tcpFastOpen, hybrid matcher, bufferSize
  String _optimizeConfig(String rawConfig) {
    try {
      final Map<String, dynamic> cfg = jsonDecode(rawConfig);

      // 1. domainMatcher = hybrid (быстрее обычного linear)
      if (cfg.containsKey('routing')) {
        (cfg['routing'] as Map)['domainMatcher'] = 'hybrid';
        (cfg['routing'] as Map)['domainStrategy'] = 'IPIfNonMatch';
      }

      // 1b. АВТО-маршрутизация: российский трафик напрямую (geoip/geosite),
      // всё остальное — через VPN. Использует geoip.dat/geosite.dat из ядра.
      if (_autoRouting) {
        final routing = (cfg['routing'] as Map?) ?? <String, dynamic>{};
        routing['domainStrategy'] = 'IPIfNonMatch';
        routing['domainMatcher'] = 'hybrid';
        final rules = (routing['rules'] as List?) ?? <dynamic>[];
        // RU домены и IP — напрямую (direct/freedom).
        // Гео-файлы проекта: geosite-теги category-ru/private, geoip-теги direct/private.
        rules.insert(0, {
          'type': 'field',
          'outboundTag': 'direct',
          'domain': ['geosite:category-ru', 'geosite:private'],
        });
        rules.insert(1, {
          'type': 'field',
          'outboundTag': 'direct',
          'ip': ['geoip:direct', 'geoip:private'],
        });
        routing['rules'] = rules;
        cfg['routing'] = routing;
      }

      // 2. policy: bufferSize = 512 KB (как в Happ MuxBean.bufferSize)
      cfg['policy'] = {
        'levels': {
          '8': {
            'handshake': 4,
            'connIdle': 300,
            'uplinkOnly': 1,
            'downlinkOnly': 1,
            'bufferSize': 512,
          }
        },
        'system': {
          'statsOutboundUplink': true,
          'statsOutboundDownlink': false,
        }
      };

      // 3. Добавляем sockopt с tcpFastOpen во все outbounds
      if (cfg.containsKey('outbounds')) {
        final outbounds = cfg['outbounds'] as List;
        for (final ob in outbounds) {
          if (ob is Map && ob['tag'] == 'proxy') {
            final ss = ob['streamSettings'] as Map? ?? {};
            final sockopt = ss['sockopt'] as Map? ?? {};
            sockopt['tcpFastOpen'] = true;
            sockopt['tcpNoDelay'] = true;
            sockopt['domainStrategy'] = 'UseIPv4';
            ss['sockopt'] = sockopt;
            ob['streamSettings'] = ss;

            // userLevel = 8 для применения policy
            final settings = ob['settings'] as Map? ?? {};
            final vnext = settings['vnext'] as List? ?? [];
            for (final server in vnext) {
              if (server is Map) {
                final users = server['users'] as List? ?? [];
                for (final user in users) {
                  if (user is Map) user['level'] = 8;
                }
              }
            }
          }
        }
      }

      // 4. DNS: добавляем DoH для скорости
      cfg['dns'] = {
        'servers': ['8.8.8.8', '1.1.1.1'],
        'queryStrategy': 'UseIPv4',
      };

      return jsonEncode(cfg);
    } catch (e) {
      // Если не удалось — возвращаем оригинал
      return rawConfig;
    }
  }

  @override
  void dispose() {
    _durationTimer?.cancel();
    _pingTimer?.cancel();
    super.dispose();
  }

  // Основные российские IP подсети для bypass (маршрутизация)
  static const List<String> _ruSubnets = [
    '5.8.0.0/13', '5.16.0.0/13', '5.24.0.0/14', '5.44.0.0/14',
    '31.13.0.0/16', '31.148.0.0/16', '37.9.0.0/16', '37.18.0.0/15',
    '45.8.0.0/16', '45.9.0.0/16', '45.10.0.0/15', '45.12.0.0/14',
    '45.80.0.0/14', '77.37.0.0/16', '77.72.0.0/13', '78.24.0.0/13',
    '79.96.0.0/11', '80.64.0.0/11', '81.0.0.0/9', '82.96.0.0/11',
    '83.0.0.0/10', '84.0.0.0/9', '85.0.0.0/9', '87.224.0.0/11',
    '88.0.0.0/9', '89.0.0.0/9', '90.0.0.0/9', '91.0.0.0/9',
    '92.39.0.0/16', '92.40.0.0/13', '93.100.0.0/14', '93.153.0.0/16',
    '94.25.0.0/16', '94.100.0.0/14', '95.24.0.0/13', '176.0.0.0/9',
    '178.0.0.0/9', '185.0.0.0/9', '188.0.0.0/8', '193.0.0.0/8',
    '194.0.0.0/8', '195.0.0.0/8', '213.0.0.0/8',
    // localhost и private
    '127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16',
  ];
}

final vpnProvider = StateNotifierProvider<VpnNotifier, VpnState>((ref) {
  final notifier = VpnNotifier(ref.read(apiServiceProvider));
  ref.listen<SettingsState>(settingsProvider, (_, next) {
    notifier.updateExcludedApps(next.excludedPackages);
    notifier.updateRouting(next.routingEnabled);
    notifier.updateAutoRouting(next.autoRouting);
  }, fireImmediately: true);
  return notifier;
});
