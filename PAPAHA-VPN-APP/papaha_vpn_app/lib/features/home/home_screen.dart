import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/providers/vpn_provider.dart';
import '../../core/providers/user_provider.dart';
import '../../core/services/notification_service.dart';
import '../../data/models/user_model.dart';
import 'widgets/hills_background.dart';
import 'widgets/vertical_toggle.dart';
import 'widgets/connection_stats.dart';
import 'widgets/menu_button.dart';
import 'widgets/server_selector.dart';

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen>
    with WidgetsBindingObserver {
  static bool _hintEverShown = false;
  bool _showHint = false;
  Timer? _keysPollingTimer; // опрашиваем сервер пока ключи не появятся

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) refreshUser(ref);
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _keysPollingTimer?.cancel();
    super.dispose();
  }

  bool _wasInBackground = false;

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Обновляем только при возврате из ФОНА (не при навигации внутри приложения)
    if (state == AppLifecycleState.resumed && _wasInBackground) {
      _wasInBackground = false;
      if (mounted) refreshUser(ref);
    }
    if (state == AppLifecycleState.paused) {
      _wasInBackground = true;
    }
  }

  // Запускаем polling каждые 5 сек пока баланс есть но ключей нет
  void _startPollingIfNeeded(UserModel user) {
    if (user.canConnect && user.allKeys.isEmpty) {
      if (_keysPollingTimer == null || !_keysPollingTimer!.isActive) {
        _keysPollingTimer = Timer.periodic(const Duration(seconds: 5), (_) {
          if (!mounted) {
            _keysPollingTimer?.cancel();
            return;
          }
          final current = ref.read(userAsyncProvider).valueOrNull;
          if (current != null && current.allKeys.isNotEmpty) {
            // Ключи появились — останавливаем polling
            _keysPollingTimer?.cancel();
            _keysPollingTimer = null;
          } else {
            refreshUser(ref);
          }
        });
      }
    } else {
      _keysPollingTimer?.cancel();
      _keysPollingTimer = null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final vpnState = ref.watch(vpnProvider);
    final userAsync = ref.watch(userAsyncProvider);
    final isConnected = vpnState.status == VpnStatus.connected;
    final isConnecting = vpnState.status == VpnStatus.connecting;

    if (isConnected && !_hintEverShown && !_showHint) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && !_hintEverShown) setState(() => _showHint = true);
      });
    }

    return Scaffold(
      backgroundColor: Colors.black,
      body: Stack(
        clipBehavior: Clip.none,
        children: [
          // Фон — жидкая сетка
          const Positioned.fill(child: HillsBackground()),

          SafeArea(
            child: Column(
              children: [
                // ── Логотип по центру, большой ────────────────────────────
                Stack(
                  children: [
                    SizedBox(
                      width: double.infinity,
                      height: 150,
                      child: Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Image.asset(
                          'assets/images/logov2.jpeg',
                          fit: BoxFit.contain,
                          errorBuilder: (_, __, ___) => Container(
                            color: Colors.black,
                            child: const Center(
                              child: Text(
                                'PAPAHA VPN',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontSize: 28,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: 4,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                    // Баланс + меню — поверх логотипа, справа сверху, в одну строку
                    Positioned(
                      top: 12,
                      right: 12,
                      child: userAsync.when(
                        data: (user) => Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (user.balance > 0) ...[
                              Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 10, vertical: 5),
                                decoration: BoxDecoration(
                                  color: Colors.black.withAlpha(120),
                                  borderRadius: BorderRadius.circular(8),
                                  border: Border.all(
                                      color: Colors.white.withAlpha(40)),
                                ),
                                child: Text(
                                  '${user.balance.toStringAsFixed(0)} ₽',
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontSize: 13,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 8),
                            ],
                            const MenuButton(),
                          ],
                        ),
                        loading: () => const MenuButton(),
                        error: (_, __) => const MenuButton(),
                      ),
                    ),
                  ],
                ),

                // ── Статистика (всегда видна; подсказка — inline, без overlay) ──
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
                  child: ConnectionStats(
                    isConnected: isConnected,
                    duration: vpnState.connectionDuration,
                    uploadSpeed: vpnState.uploadSpeed,
                    downloadSpeed: vpnState.downloadSpeed,
                    pingMs: vpnState.pingMs,
                    onPingTap: () {
                      if (_showHint) {
                        _hintEverShown = true;
                        setState(() => _showHint = false);
                      }
                      final user = userAsync.valueOrNull;
                      if (user != null) {
                        showServerSelector(context, ref, user.allKeys);
                      }
                    },
                    highlightPing: _showHint,
                    showHint: _showHint,
                    onDismissHint: () {
                      _hintEverShown = true;
                      setState(() => _showHint = false);
                    },
                    channel: isConnected ? vpnState.channel : null,
                    bypassPlatform: vpnState.bypassPlatform,
                  ),
                ),

                // ── Тумблер (центр) ────────────────────────────────────────
                Expanded(
                  child: Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        userAsync.when(
                          skipLoadingOnRefresh: true,
                          skipLoadingOnReload: true,
                          data: (user) {
                            // Запускаем polling если баланс есть но ключей нет
                            WidgetsBinding.instance.addPostFrameCallback((_) {
                              _startPollingIfNeeded(user);
                              NotificationService.checkBalance(user.balance);
                            });
                            return VerticalToggle(
                              isConnected: isConnected,
                              isConnecting: isConnecting,
                              canConnect: user.canConnect,
                              onTap: () {
                                if (!user.canConnect) return;
                                ref
                                    .read(vpnProvider.notifier)
                                    .toggle(keys: user.allKeys);
                              },
                            );
                          },
                          loading: () => VerticalToggle(
                            isConnected: isConnected,
                            isConnecting: isConnecting,
                            canConnect: true,
                            onTap: null,
                          ),
                          error: (_, __) => VerticalToggle(
                            isConnected: isConnected,
                            isConnecting: isConnecting,
                            canConnect: false,
                            onTap: null,
                          ),
                        ),
                        const SizedBox(height: 28),
                        _StatusLabel(
                          status: vpnState.status,
                          channel: vpnState.channel,
                          canConnect:
                              userAsync.valueOrNull?.canConnect ?? false,
                          errorMessage: vpnState.errorMessage,
                        ),
                      ],
                    ),
                  ),
                ),

                const SizedBox(height: 32),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _StatusLabel extends StatelessWidget {
  final VpnStatus status;
  final ConnectionChannel channel;
  final bool canConnect;
  final String? errorMessage;

  const _StatusLabel({
    required this.status,
    required this.channel,
    required this.canConnect,
    this.errorMessage,
  });

  @override
  Widget build(BuildContext context) {
    if (!canConnect) {
      return const Text(
        'ПОПОЛНИТЕ БАЛАНС',
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w500,
          color: Color(0xFF444444),
          letterSpacing: 1.5,
        ),
      );
    }

    if (status == VpnStatus.error && errorMessage != null) {
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 32),
        child: Text(
          errorMessage!,
          textAlign: TextAlign.center,
          style: const TextStyle(
            fontSize: 11,
            color: Color(0xFFFF5252),
            letterSpacing: 0.5,
          ),
        ),
      );
    }

    final (text, color) = switch (status) {
      VpnStatus.connected when channel == ConnectionChannel.bypass =>
        ('ЗАЩИЩЕНО · ОБХОД', const Color(0xFFFFD740)),
      VpnStatus.connected => ('ЗАЩИЩЕНО', const Color(0xFF4CAF50)),
      VpnStatus.connecting => ('ПОДКЛЮЧЕНИЕ', const Color(0xFF888888)),
      VpnStatus.error => ('ОШИБКА', const Color(0xFFFF5252)),
      VpnStatus.disconnected =>
        ('НАЖМИТЕ ДЛЯ ПОДКЛЮЧЕНИЯ', const Color(0xFF444444)),
    };

    return Text(
      text,
      style: TextStyle(
        fontSize: 11,
        fontWeight: FontWeight.w500,
        color: color,
        letterSpacing: 1.5,
      ),
    );
  }
}
