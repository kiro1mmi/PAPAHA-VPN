import 'package:flutter/material.dart';

/// Большой вертикальный тумблер.
///
/// Использует НЕЯВНЫЕ анимации (AnimatedPositioned / TweenAnimationBuilder):
/// ползунок плавно перемещается вверх/вниз при смене состояния, а при повторном
/// заходе на экран сразу строится в нужном положении без проигрывания анимации.
class VerticalToggle extends StatelessWidget {
  final bool isConnected;
  final bool isConnecting;
  final bool canConnect;
  final VoidCallback? onTap;

  const VerticalToggle({
    super.key,
    required this.isConnected,
    required this.isConnecting,
    required this.canConnect,
    required this.onTap,
  });

  static const double _w = 94;
  static const double _h = 182;
  static const double _r = 46;
  static const double _thumbSize = 70;
  static const double _thumbLeft = 11;
  static const double _thumbTopOn = 10;
  static const double _thumbTopOff = 100;

  // «Поднят» когда подключено ИЛИ идёт подключение (переключение протокола
  // проходит через connecting, но ползунок остаётся наверху).
  bool get _isUp => isConnected || isConnecting;

  @override
  Widget build(BuildContext context) {
    final Color thumbColor = isConnected
        ? const Color(0xFF00E676)
        : canConnect
            ? Colors.white
            : const Color(0xFF444444);

    // Плавность: вверх (включение) быстрее, вниз (выключение) мягче
    final Duration slideDur = _isUp
        ? const Duration(milliseconds: 450)
        : const Duration(milliseconds: 700);

    return GestureDetector(
      onTap: (isConnecting || !canConnect) ? null : onTap,
      child: TweenAnimationBuilder<double>(
        // 1 = свечение включено, 0 = выключено. Анимируется плавно.
        tween: Tween(end: _isUp ? 1.0 : 0.0),
        duration: _isUp
            ? const Duration(milliseconds: 450)
            : const Duration(milliseconds: 700),
        curve: Curves.easeInOutCubic,
        builder: (context, glow, child) {
          final glowAlpha = (glow * 75).round();
          final glowAlpha2 = (glow * 45).round();
          return Container(
            width: _w,
            height: _h,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(_r),
              color: Colors.black,
              border: Border.all(color: Colors.white.withAlpha(60), width: 1.2),
              boxShadow: glow > 0.01
                  ? [
                      BoxShadow(
                        color: Colors.white.withAlpha(glowAlpha),
                        blurRadius: 25,
                        spreadRadius: 4,
                      ),
                      BoxShadow(
                        color: Colors.white.withAlpha(glowAlpha2),
                        blurRadius: 50,
                        spreadRadius: 10,
                      ),
                    ]
                  : const [],
            ),
            child: child,
          );
        },
        child: Stack(
          children: [
            AnimatedPositioned(
              duration: slideDur,
              curve: Curves.easeInOutCubic,
              left: _thumbLeft,
              top: _isUp ? _thumbTopOn : _thumbTopOff,
              width: _thumbSize,
              height: _thumbSize,
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 350),
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: thumbColor,
                ),
                child: Center(
                  child: AnimatedSwitcher(
                    duration: const Duration(milliseconds: 300),
                    transitionBuilder: (child, anim) =>
                        FadeTransition(opacity: anim, child: child),
                    child: isConnecting
                        ? const SizedBox(
                            key: ValueKey('spinner'),
                            width: 28,
                            height: 28,
                            child: CircularProgressIndicator(
                              strokeWidth: 2.5,
                              color: Color(0xFF555555),
                            ),
                          )
                        : Icon(
                            Icons.power_settings_new,
                            key: const ValueKey('icon'),
                            color: isConnected
                                ? Colors.white
                                : canConnect
                                    ? const Color(0xFF555555)
                                    : const Color(0xFF333333),
                            size: 32,
                          ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
