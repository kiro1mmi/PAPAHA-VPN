import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../providers/user_provider.dart';

/// Обновляет профиль/баланс при возврате в приложение (после оплаты в браузере).
class AppLifecycleRefresh extends ConsumerStatefulWidget {
  final Widget child;
  const AppLifecycleRefresh({super.key, required this.child});

  @override
  ConsumerState<AppLifecycleRefresh> createState() => _AppLifecycleRefreshState();
}

class _AppLifecycleRefreshState extends ConsumerState<AppLifecycleRefresh>
    with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      refreshUser(ref);
    }
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
