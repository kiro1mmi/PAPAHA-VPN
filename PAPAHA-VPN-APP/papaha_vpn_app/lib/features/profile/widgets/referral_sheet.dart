import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../core/services/api_service.dart';
import '../../../core/providers/user_provider.dart';

const Color _green = Color(0xFF00E676);
const String _kDownloadUrl = 'https://papaha.site';

/// Открывает модалку реферальной программы (как в личном кабинете TG бота).
void showReferralSheet(BuildContext context, WidgetRef ref) {
  showModalBottomSheet(
    context: context,
    backgroundColor: Colors.transparent,
    isScrollControlled: true,
    useRootNavigator: true,
    builder: (_) => const _ReferralSheet(),
  );
}

class _ReferralSheet extends ConsumerStatefulWidget {
  const _ReferralSheet();
  @override
  ConsumerState<_ReferralSheet> createState() => _ReferralSheetState();
}

class _ReferralSheetState extends ConsumerState<_ReferralSheet> {
  Map<String, dynamic>? _info;
  bool _loading = true;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final api = ref.read(apiServiceProvider);
      final data = await api.referralInfo();
      if (mounted) setState(() { _info = data; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = e.toString(); _loading = false; });
    }
  }

  Future<void> _activate() async {
    setState(() => _busy = true);
    try {
      final api = ref.read(apiServiceProvider);
      await api.referralActivate();
      await _load();
    } catch (_) {}
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _payout() async {
    final earned = (_info?['total_earned'] as num?)?.toDouble() ?? 0;
    final minPayout = (_info?['min_payout'] as num?)?.toDouble() ?? 100;
    if (earned < minPayout) {
      _snack('Минимальная сумма для выплаты — ${minPayout.toStringAsFixed(0)} ₽');
      return;
    }
    setState(() => _busy = true);
    try {
      final api = ref.read(apiServiceProvider);
      await api.referralPayout();
      _snack('Заявка на выплату отправлена');
    } catch (e) {
      _snack('Ошибка: ${e.toString().replaceAll('Exception:', '').trim()}');
    }
    if (mounted) setState(() => _busy = false);
  }

  void _snack(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
      content: Text(msg),
      backgroundColor: const Color(0xFF1A1A1A),
    ));
  }

  void _showApplyDialog() {
    final ctrl = TextEditingController();
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF111111),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Ввести код друга',
            style: TextStyle(color: Colors.white, fontSize: 16)),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Если вас пригласил друг — введите его ID. Это можно сделать один раз. Вы получите +50 ₽ при первом пополнении.',
              style: TextStyle(color: Color(0xFF888888), fontSize: 13, height: 1.5),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: ctrl,
              autofocus: true,
              keyboardType: TextInputType.number,
              style: const TextStyle(color: Colors.white, fontSize: 18, letterSpacing: 2),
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
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
            child: const Text('Отмена', style: TextStyle(color: Color(0xFF444444))),
          ),
          TextButton(
            onPressed: () async {
              final code = ctrl.text.trim();
              Navigator.of(context, rootNavigator: true).pop();
              if (code.isEmpty) return;
              try {
                final api = ref.read(apiServiceProvider);
                await api.referralApply(code);
                _snack('Код применён — +50 ₽ при первом пополнении');
                _load();
              } catch (e) {
                _snack('Ошибка: ${e.toString().replaceAll('Exception:', '').replaceAll('DioException [bad response]:', '').trim()}');
              }
            },
            child: const Text('Применить', style: TextStyle(color: _green)),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final h = MediaQuery.of(context).size.height;
    return Container(
      constraints: BoxConstraints(maxHeight: h * 0.85),
      decoration: const BoxDecoration(
        color: Color(0xFF0A0A0A),
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      child: _loading
          ? const Padding(
              padding: EdgeInsets.all(48),
              child: Center(child: CircularProgressIndicator(color: _green, strokeWidth: 2)),
            )
          : _error != null
              ? Padding(
                  padding: const EdgeInsets.all(32),
                  child: Center(
                    child: Text('Нет соединения',
                        style: const TextStyle(color: Color(0xFF666666))),
                  ),
                )
              : _buildContent(),
    );
  }

  Widget _buildContent() {
    final activated = _info?['activated'] == true;
    final code = _info?['code']?.toString() ?? '';
    final percent = (_info?['percent'] as num?)?.toInt() ?? 20;
    final invited = (_info?['total_invited'] as num?)?.toInt() ?? 0;
    final earned = (_info?['total_earned'] as num?)?.toDouble() ?? 0;
    final refs = (_info?['referrals'] as List?) ?? [];

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        // Шапка
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 12, 8),
          child: Row(
            children: [
              const Expanded(
                child: Text('Реферальная программа',
                    style: TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.w700)),
              ),
              if (activated)
                TextButton(
                  onPressed: _busy ? null : _payout,
                  child: const Text('Заказать выплату', style: TextStyle(color: _green, fontSize: 13)),
                ),
              IconButton(
                onPressed: () => Navigator.of(context, rootNavigator: true).pop(),
                icon: const Icon(Icons.close, color: Color(0xFF666666), size: 22),
              ),
            ],
          ),
        ),
        Flexible(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(20, 4, 20, 32),
            child: activated
                ? _activatedView(code, percent, invited, earned, refs)
                : _notActivatedView(percent),
          ),
        ),
      ],
    );
  }

  Widget _notActivatedView(int percent) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Icon(Icons.savings_outlined, color: _green, size: 48),
        const SizedBox(height: 16),
        Text(
          'Приглашайте друзей и получайте $percent% с каждой их оплаты — навсегда.',
          textAlign: TextAlign.center,
          style: const TextStyle(color: Colors.white, fontSize: 15, height: 1.5),
        ),
        const SizedBox(height: 10),
        const Text(
          'Поделитесь своим ID. Когда друг введёт его и оплатит подписку, вам начислится вознаграждение на баланс.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Color(0xFF888888), fontSize: 13, height: 1.5),
        ),
        const SizedBox(height: 24),
        GestureDetector(
          onTap: _busy ? null : _activate,
          child: Container(
            padding: const EdgeInsets.symmetric(vertical: 15),
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: _green,
              borderRadius: BorderRadius.circular(14),
            ),
            child: _busy
                ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(color: Colors.black, strokeWidth: 2))
                : const Text('Заработать',
                    style: TextStyle(color: Colors.black, fontWeight: FontWeight.w700, fontSize: 15)),
          ),
        ),
        const SizedBox(height: 12),
        TextButton(
          onPressed: _showApplyDialog,
          child: const Text('Меня пригласил друг — ввести код',
              style: TextStyle(color: Color(0xFF888888), fontSize: 13)),
        ),
      ],
    );
  }

  Widget _activatedView(String code, int percent, int invited, double earned, List refs) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Код
        const Text('Ваш реферальный ID',
            style: TextStyle(color: Color(0xFF888888), fontSize: 12)),
        const SizedBox(height: 8),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
          decoration: BoxDecoration(
            color: const Color(0xFF111111),
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: _green.withOpacity(0.3)),
          ),
          child: Row(
            children: [
              Expanded(
                child: Text(code,
                    style: const TextStyle(
                        color: Colors.white, fontSize: 22, fontWeight: FontWeight.w700,
                        letterSpacing: 3, fontFamily: 'monospace')),
              ),
              GestureDetector(
                onTap: () {
                  Clipboard.setData(ClipboardData(text: code));
                  _snack('ID скопирован');
                },
                child: const Icon(Icons.copy, color: _green, size: 20),
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        // Статистика
        Row(
          children: [
            Expanded(child: _statCard('$invited', 'Приглашено')),
            const SizedBox(width: 12),
            Expanded(child: _statCard('${earned.toStringAsFixed(0)} ₽', 'Заработано', accent: true)),
          ],
        ),
        const SizedBox(height: 8),
        Text('Вы получаете $percent% с каждой оплаты приглашённых.',
            style: const TextStyle(color: Color(0xFF666666), fontSize: 12)),
        const SizedBox(height: 20),
        const Text('Ваши рефералы',
            style: TextStyle(color: Colors.white, fontSize: 15, fontWeight: FontWeight.w600)),
        const SizedBox(height: 10),
        if (refs.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: Text('Пока никого. Поделитесь своим ID с друзьями.',
                style: TextStyle(color: Color(0xFF555555), fontSize: 13)),
          )
        else
          ...refs.map((r) => _refRow(r as Map)),
      ],
    );
  }

  Widget _statCard(String value, String label, {bool accent = false}) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 16),
      decoration: BoxDecoration(
        color: const Color(0xFF111111),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        children: [
          Text(value,
              style: TextStyle(
                  color: accent ? _green : Colors.white,
                  fontSize: 22, fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          Text(label, style: const TextStyle(color: Color(0xFF888888), fontSize: 12)),
        ],
      ),
    );
  }

  Widget _refRow(Map r) {
    final id = r['id']?.toString() ?? '';
    final earned = (r['earned'] as num?)?.toDouble() ?? 0;
    final active = r['active'] == true;
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: const Color(0xFF0E0E0E),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: const Color(0xFF1A1A1A)),
      ),
      child: Row(
        children: [
          Container(
            width: 8, height: 8,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: active ? _green : const Color(0xFF444444),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text('ID $id',
                style: const TextStyle(color: Colors.white, fontSize: 14, fontFamily: 'monospace')),
          ),
          Text('+${earned.toStringAsFixed(0)} ₽',
              style: TextStyle(
                  color: earned > 0 ? _green : const Color(0xFF555555),
                  fontSize: 14, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}
