import 'dart:io' show Platform;
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
import '../../core/config/app_version.dart';
import '../../core/providers/user_provider.dart';
import '../../core/services/api_service.dart';
import '../../core/services/device_service.dart';
import '../../core/services/mock_service.dart';
import 'widgets/balance_card.dart';
import 'widgets/tariff_sheet.dart';

bool get _showApkUpdates => !kIsWeb && Platform.isAndroid;

class ProfileScreen extends ConsumerStatefulWidget {
  const ProfileScreen({super.key});

  @override
  ConsumerState<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends ConsumerState<ProfileScreen> {
  Map<String, dynamic>? _updateInfo;

  @override
  void initState() {
    super.initState();
    _checkUpdate();
  }

  Future<void> _checkUpdate() async {
    try {
      final api = ref.read(apiServiceProvider);
      final data = await api.checkVersion();
      final serverCode = (data['version_code'] as num?)?.toInt() ?? 0;
      if (serverCode > kAppVersionCode && mounted) {
        setState(() => _updateInfo = data);
      }
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final userAsync = ref.watch(userAsyncProvider);

    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: const Text('Профиль'),
        backgroundColor: Colors.black,
        elevation: 0,
      ),
      body: userAsync.when(
        data: (user) => ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 120),
          children: [
            // Баннер обновления
            if (_updateInfo != null && _showApkUpdates) ...[
              _UpdateBanner(
                version: _updateInfo!['version'] as String,
                downloadUrl: _updateInfo!['download_url'] as String,
                changelog: _updateInfo!['changelog'] as String? ?? '',
              ),
              const SizedBox(height: 12),
            ],

            // Balance card
            BalanceCard(
              balance: user.balance,
              daysRemaining: user.daysRemaining,
              onTopUp: () => _openTopUp(context, ref),
            ),
            const SizedBox(height: 12),

            // Вход через TG — перенос баланса
            _ActionButton(
              icon: Icons.telegram,
              title: 'Войти через Telegram',
              subtitle: 'Перенести баланс из TG бота',
              onTap: () => _showLinkTgDialog(context, ref),
            ),
            const SizedBox(height: 8),

            // Promocode
            _ActionButton(
              icon: Icons.confirmation_number_outlined,
              title: 'Ввести промокод',
              onTap: () => _showPromocodeDialog(context, ref),
            ),
            const SizedBox(height: 24),

            // TV section
            const _SectionTitle('Телевизор и компьютер'),
            const SizedBox(height: 4),
            const Text(
              'Подключите PAPAHA VPN к ТВ, ПК или MacOS',
              style: TextStyle(color: Color(0xFF888888), fontSize: 12, height: 1.4),
            ),
            const SizedBox(height: 10),
            _ActionButton(
              icon: Icons.tv_outlined,
              title: 'Подключить ТВ, PC, MacOS',
              onTap: () => _showTvDialog(context, user.shortId),
            ),
          ],
        ),
        loading: () => const Center(
          child: CircularProgressIndicator(color: Colors.white, strokeWidth: 1),
        ),
        error: (e, _) => Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('Нет соединения',
                  style: TextStyle(color: Color(0xFF555555))),
              const SizedBox(height: 16),
              TextButton(
                onPressed: () => refreshUser(ref),
                child: const Text('Повторить',
                    style: TextStyle(color: Colors.white)),
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _showLinkTgDialog(BuildContext context, WidgetRef ref) {
    final ctrl = TextEditingController();
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF111111),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Войти через Telegram',
            style: TextStyle(color: Colors.white, fontSize: 16)),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Введите ваш ID из личного кабинета в TG боте. Баланс будет перенесён на это устройство.',
              style: TextStyle(color: Color(0xFF666666), fontSize: 13, height: 1.5),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: ctrl,
              autofocus: true,
              style: const TextStyle(
                  color: Colors.white, fontSize: 18, letterSpacing: 2),
              textCapitalization: TextCapitalization.characters,
              decoration: InputDecoration(
                hintText: 'Ваш ID из TG бота',
                hintStyle: const TextStyle(color: Color(0xFF333333)),
                filled: true,
                fillColor: const Color(0xFF0A0A0A),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: Color(0xFF1E1E1E)),
                ),
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: Color(0xFF1E1E1E)),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: Color(0xFF333333)),
                ),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
            child: const Text('Отмена',
                style: TextStyle(color: Color(0xFF444444))),
          ),
          TextButton(
            onPressed: () async {
              final id = ctrl.text.trim().toUpperCase();
              Navigator.of(context, rootNavigator: true).pop();
              if (id.isEmpty) return;
              try {
                final api = ref.read(apiServiceProvider);
                final result = await api.linkTg(id);
                final transferred = (result['transferred'] as num).toDouble();
                refreshUser(ref);
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                    content: Text('Баланс перенесён: +${transferred.toStringAsFixed(0)} ₽'),
                    backgroundColor: const Color(0xFF1A2A1A),
                  ));
                }
              } catch (e) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                    content: Text('${e.toString().replaceAll('Exception:', '').replaceAll('DioException [bad response]:', '').trim()}'),
                    backgroundColor: const Color(0xFF2A1A1A),
                  ));
                }
              }
            },
            child: const Text('Перенести баланс',
                style: TextStyle(color: Colors.white)),
          ),
        ],
      ),
    );
  }

  void _openTopUp(BuildContext context, WidgetRef ref) {
    showModalBottomSheet(
      context: context,
      backgroundColor: Colors.transparent,
      isScrollControlled: true,
      useRootNavigator: true,
      builder: (_) => TariffSheet(
        onPay: (amount, name) async {
          if (kUseMock) {
            MockService.addBalance(amount);
            refreshUser(ref);
            if (context.mounted) {
              ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                content: Text('Баланс пополнен на ${amount.toStringAsFixed(0)} руб'),
                backgroundColor: const Color(0xFF1A2A1A),
              ));
            }
            return;
          }
          try {
            final api = ref.read(apiServiceProvider);
            final paymentUrl = await api.createPayment(
              amount: amount,
              tariffName: name,
            );
            final uri = Uri.parse(paymentUrl);
            if (await canLaunchUrl(uri)) {
              await launchUrl(uri, mode: LaunchMode.externalApplication);
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(
                    content: Text(
                      'Оплата в браузере (ЮKassa). После оплаты вернитесь в приложение — баланс обновится.',
                    ),
                    backgroundColor: Color(0xFF1A1A0A),
                    duration: Duration(seconds: 5),
                  ),
                );
              }
            }
          } catch (e) {
            if (context.mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(
                  content: Text('Ошибка: ${e.toString().replaceAll('Exception:', '').trim()}'),
                  backgroundColor: const Color(0xFF2A1A1A),
                ),
              );
            }
          }
        },
      ),
    );
  }

  void _showShareDialog(BuildContext context) {
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF111111),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Ваш ID',
            style: TextStyle(color: Colors.white, fontSize: 16)),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Отправьте этот ID другу для подключения к вашей подписке',
              style: TextStyle(color: Color(0xFF666666), fontSize: 13, height: 1.5),
            ),
            const SizedBox(height: 16),
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: const Color(0xFF0A0A0A),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: const Color(0xFF2A2A2A)),
              ),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Text(
                    DeviceService.shortId,
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 24,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 3,
                      fontFamily: 'monospace',
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () {
              Clipboard.setData(ClipboardData(text: DeviceService.shortId));
              Navigator.of(context, rootNavigator: true).pop();
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(
                  content: Text('ID скопирован'),
                  backgroundColor: Color(0xFF1A1A1A),
                ),
              );
            },
            child: const Text('Скопировать',
                style: TextStyle(color: Colors.white)),
          ),
          TextButton(
            onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
            child: const Text('Закрыть',
                style: TextStyle(color: Color(0xFF444444))),
          ),
        ],
      ),
    );
  }

  void _showJoinDialog(BuildContext context, WidgetRef ref) {
    final ctrl = TextEditingController();
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF111111),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Доступ по ID',
            style: TextStyle(color: Colors.white, fontSize: 16)),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Введите ID друга для подключения к его подписке',
              style: TextStyle(color: Color(0xFF666666), fontSize: 13, height: 1.5),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: ctrl,
              autofocus: true,
              style: const TextStyle(
                  color: Colors.white, fontSize: 18, letterSpacing: 2),
              textCapitalization: TextCapitalization.characters,
              decoration: InputDecoration(
                hintText: 'ID друга',
                hintStyle: const TextStyle(color: Color(0xFF333333)),
                filled: true,
                fillColor: const Color(0xFF0A0A0A),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: Color(0xFF1E1E1E)),
                ),
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: Color(0xFF1E1E1E)),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: Color(0xFF333333)),
                ),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
            child: const Text('Отмена',
                style: TextStyle(color: Color(0xFF444444))),
          ),
          TextButton(
            onPressed: () async {
              final id = ctrl.text.trim().toUpperCase();
              Navigator.of(context, rootNavigator: true).pop();
              if (id.isEmpty) return;
              try {
                if (kUseMock) {
                  await Future.delayed(const Duration(milliseconds: 500));
                  refreshUser(ref);
                  ScaffoldMessenger.of(context).showSnackBar(
                    const SnackBar(
                      content: Text('Подключено к подписке друга'),
                      backgroundColor: Color(0xFF1A2A1A),
                    ),
                  );
                } else {
                  final api = ref.read(apiServiceProvider);
                  await api.familyJoin(id);
                  refreshUser(ref);
                  if (context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(
                        content: Text('Подключено к подписке друга'),
                        backgroundColor: Color(0xFF1A2A1A),
                      ),
                    );
                  }
                }
              } catch (e) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(
                    SnackBar(
                      content: Text('Ошибка: ${e.toString().replaceAll('Exception:', '').trim()}'),
                      backgroundColor: const Color(0xFF2A1A1A),
                    ),
                  );
                }
              }
            },
            child: const Text('Подключиться',
                style: TextStyle(color: Colors.white)),
          ),
        ],
      ),
    );
  }

  void _showTvDialog(BuildContext context, String shortId) {
    final code = shortId.isNotEmpty ? shortId : DeviceService.shortId;
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF111111),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Подключить ТВ, PC, MacOS',
            style: TextStyle(color: Colors.white, fontSize: 16)),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Подключите PAPAHA VPN к телевизору или компьютеру. '
                'Эти устройства не входят в лимит доступа для друзей.',
                style: TextStyle(color: Color(0xFFAAAAAA), fontSize: 13, height: 1.5),
              ),
              const SizedBox(height: 16),
              // ID
              const Text('Ваш код подключения',
                  style: TextStyle(color: Color(0xFF888888), fontSize: 12)),
              const SizedBox(height: 6),
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: const Color(0xFF0A0A0A),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: const Color(0xFF2A2A2A)),
                ),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      code,
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 22,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 3,
                        fontFamily: 'monospace',
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 18),
              // Инструкция
              const _TvStep(
                num: '1',
                text: 'Откройте в браузере на ТВ или компьютере сайт '
                    'app.papaha.site и скачайте приложение PAPAHA VPN '
                    'для вашего устройства.',
              ),
              const _TvStep(
                num: '2',
                text: 'Установите и откройте приложение PAPAHA VPN.',
              ),
              const _TvStep(
                num: '3',
                text: 'Введите ваш код подключения, показанный выше.',
              ),
              const _TvStep(
                num: '4',
                text: 'Готово — VPN подключится автоматически.',
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () {
              Clipboard.setData(ClipboardData(text: code));
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(
                  content: Text('Код скопирован'),
                  backgroundColor: Color(0xFF1A1A1A),
                ),
              );
            },
            child: const Text('Скопировать код',
                style: TextStyle(color: Colors.white)),
          ),
          TextButton(
            onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
            child: const Text('Закрыть',
                style: TextStyle(color: Color(0xFF444444))),
          ),
        ],
      ),
    );
  }

  void _showPromocodeDialog(BuildContext context, WidgetRef ref) {
    final ctrl = TextEditingController();
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF111111),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Промокод',
            style: TextStyle(color: Colors.white, fontSize: 16)),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          style: const TextStyle(
              color: Colors.white, fontSize: 18, letterSpacing: 2),
          decoration: InputDecoration(
            hintText: 'Введите код',
            hintStyle: const TextStyle(color: Color(0xFF333333)),
            filled: true,
            fillColor: const Color(0xFF0A0A0A),
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: const BorderSide(color: Color(0xFF1E1E1E)),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: const BorderSide(color: Color(0xFF1E1E1E)),
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
            child: const Text('Отмена',
                style: TextStyle(color: Color(0xFF444444))),
          ),
          TextButton(
            onPressed: () async {
              final code = ctrl.text.trim().toUpperCase();
              Navigator.of(context, rootNavigator: true).pop();
              if (code.isEmpty) return;
              try {
                final api = ref.read(apiServiceProvider);
                final result = await api.applyPromocode(code);
                final amount = (result['amount'] as num).toDouble();
                refreshUser(ref);
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                    content: Text('+${amount.toStringAsFixed(0)} руб'),
                    backgroundColor: const Color(0xFF1A2A1A),
                  ));
                }
              } catch (e) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                    content: Text('Ошибка: ${e.toString().replaceAll('Exception:', '').trim()}'),
                    backgroundColor: const Color(0xFF2A1A1A),
                  ));
                }
              }
            },
            child: const Text('Применить',
                style: TextStyle(color: Colors.white)),
          ),
        ],
      ),
    );
  }
}

class _SectionTitle extends StatelessWidget {
  final String text;
  const _SectionTitle(this.text);
  @override
  Widget build(BuildContext context) => Text(
        text,
        style: const TextStyle(
            color: Colors.white, fontSize: 15, fontWeight: FontWeight.w600),
      );
}

class _TvStep extends StatelessWidget {
  final String num;
  final String text;
  const _TvStep({required this.num, required this.text});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 22,
            height: 22,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: const Color(0xFF00E676).withOpacity(0.15),
            ),
            child: Text(num,
                style: const TextStyle(
                    color: Color(0xFF00E676),
                    fontSize: 11,
                    fontWeight: FontWeight.w700)),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Text(text,
                style: const TextStyle(
                    color: Color(0xFFCCCCCC), fontSize: 12, height: 1.45)),
          ),
        ],
      ),
    );
  }
}

class _ActionButton extends StatelessWidget {
  final IconData icon;
  final String title;
  final String? subtitle;
  final VoidCallback onTap;

  const _ActionButton({
    required this.icon,
    required this.title,
    this.subtitle,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        decoration: BoxDecoration(
          color: Colors.black.withAlpha(200),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: Colors.white.withAlpha(55), width: 0.8),
        ),
        child: Row(
          children: [
            Icon(icon, color: Colors.white70, size: 18),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title,
                      style: const TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.w500)),
                  if (subtitle != null)
                    Text(subtitle!,
                        style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const Icon(Icons.arrow_forward_ios,
                color: Colors.white38, size: 13),
          ],
        ),
      ),
    );
  }
}


// ─── Update banner ───────────────────────────────────────────────────────────

class _UpdateBanner extends StatelessWidget {
  final String version;
  final String downloadUrl;
  final String changelog;

  const _UpdateBanner({
    required this.version,
    required this.downloadUrl,
    required this.changelog,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: const Color(0xFF0D1A0D),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFF4CAF50).withAlpha(100)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.system_update, color: Color(0xFF4CAF50), size: 20),
              const SizedBox(width: 10),
              Text(
                'Доступно обновление $version',
                style: const TextStyle(
                    color: Colors.white, fontSize: 14, fontWeight: FontWeight.w600),
              ),
            ],
          ),
          if (changelog.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(changelog,
                style: const TextStyle(color: Color(0xFF666666), fontSize: 12)),
          ],
          const SizedBox(height: 12),
          GestureDetector(
            onTap: () async {
              final uri = Uri.parse(downloadUrl);
              if (await canLaunchUrl(uri)) {
                await launchUrl(uri, mode: LaunchMode.externalApplication);
              }
            },
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              decoration: BoxDecoration(
                color: const Color(0xFF4CAF50),
                borderRadius: BorderRadius.circular(10),
              ),
              child: const Text(
                'Обновить',
                style: TextStyle(color: Colors.white, fontWeight: FontWeight.w600, fontSize: 13),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
