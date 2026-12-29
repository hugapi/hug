part of 'main.dart';

/// The portable subset of the existing web token vocabulary. Unrecognized
/// CSS keeps the platform theme, so older web-only styles still load.
class SurfaceStyle {
  const SurfaceStyle(this.tokens);
  final Node tokens;

  double? pixels(String key) => double.tryParse(
    (tokens[key] as String? ?? '').replaceFirst(RegExp(r'px$'), ''),
  );

  List<String> get fonts => [
    if (tokens['fontFile'] != null) 'Custom',
    for (final name in (tokens['font'] as String? ?? '').split(','))
      if (name.trim().isNotEmpty) name.trim(),
  ];

  Duration? duration(bool reduced) {
    if (reduced) return Duration.zero;
    final match = RegExp(r'^(\d{1,4})ms$').firstMatch(tokens['duration'] ?? '');
    return match == null ? null : Duration(milliseconds: int.parse(match[1]!));
  }

  BoxDecoration backdrop(Size size) {
    final String? image = tokens['backgroundImage'];
    if (image != null) {
      return BoxDecoration(
        image: DecorationImage(image: AssetImage(image), fit: BoxFit.cover),
      );
    }
    final match = RegExp(
      r'^linear-gradient\(\s*(-?\d{1,3})deg,\s*(#[\da-fA-F]{6}),\s*(#[\da-fA-F]{6})\s*\)$',
    ).firstMatch(tokens['gradient'] ?? '');
    if (match == null || size.isEmpty || !size.isFinite) {
      return const BoxDecoration();
    }
    final radians = double.parse(match[1]!) * math.pi / 180;
    final x = math.sin(radians), y = -math.cos(radians);
    final length = size.width * x.abs() + size.height * y.abs();
    final end = Alignment(x * length / size.width, y * length / size.height);
    return BoxDecoration(
      gradient: LinearGradient(
        begin: -end,
        end: end,
        colors: [color(match[2]!), color(match[3]!)],
      ),
    );
  }

  BoxShadow? get shadow {
    final match = RegExp(
      r'^(-?\d{1,3})px\s+(-?\d{1,3})px\s+(\d{1,3})px\s+(#[\da-fA-F]{6})$',
    ).firstMatch(tokens['shadow'] ?? '');
    if (match == null) return null;
    return BoxShadow(
      offset: Offset(double.parse(match[1]!), double.parse(match[2]!)),
      blurRadius: double.parse(match[3]!),
      color: color(match[4]!),
    );
  }

  ThemeData decorate(ThemeData base, bool reduced) {
    if (!reduced &&
        !{
          'radius',
          'border',
          'shadow',
          'hover',
          'focus',
          'duration',
        }.any(tokens.containsKey)) {
      return base;
    }
    final radius = pixels('radius'), width = pixels('border');
    final focus = tokens['focus'] == null ? null : color(tokens['focus']);
    final hover = tokens['hover'] == null ? null : color(tokens['hover']);
    final ink = base.colorScheme.onSurface;
    final shade = shadow;
    final shape = radius == null
        ? null
        : RoundedRectangleBorder(borderRadius: BorderRadius.circular(radius));
    final style = ButtonStyle(
      animationDuration: duration(reduced),
      shape: shape == null ? null : WidgetStatePropertyAll(shape),
      side: WidgetStateProperty.resolveWith((states) {
        if (states.contains(WidgetState.focused) && focus != null) {
          return BorderSide(color: focus, width: math.max(2, width ?? 0));
        }
        if (width == null) return null;
        return width == 0
            ? BorderSide.none
            : BorderSide(width: width, color: ink.withValues(alpha: .5));
      }),
      backgroundColor: WidgetStateProperty.resolveWith(
        (states) =>
            states.contains(WidgetState.hovered) &&
                !states.contains(WidgetState.disabled)
            ? hover
            : null,
      ),
      foregroundColor: WidgetStateProperty.resolveWith((states) {
        if (hover == null ||
            !states.contains(WidgetState.hovered) ||
            states.contains(WidgetState.disabled)) {
          return null;
        }
        return hover.computeLuminance() > .179 ? Colors.black : Colors.white;
      }),
    );
    final filled = shade == null
        ? style
        : style.copyWith(
            shadowColor: WidgetStatePropertyAll(shade.color),
            elevation: WidgetStateProperty.resolveWith(
              (states) => states.contains(WidgetState.disabled)
                  ? 0.0
                  : shade.blurRadius / 2,
            ),
          );
    OutlineInputBorder outline(Color stroke, double weight) =>
        OutlineInputBorder(
          borderRadius: BorderRadius.circular(radius ?? 8),
          borderSide: weight == 0
              ? BorderSide.none
              : BorderSide(color: stroke, width: weight),
        );
    return base.copyWith(
      hoverColor: hover?.withValues(alpha: .16),
      focusColor: focus?.withValues(alpha: .18),
      filledButtonTheme: FilledButtonThemeData(style: filled),
      outlinedButtonTheme: OutlinedButtonThemeData(style: style),
      textButtonTheme: TextButtonThemeData(style: style),
      inputDecorationTheme: base.inputDecorationTheme.copyWith(
        errorBorder: width == null && radius == null && focus == null
            ? null
            : outline(base.colorScheme.error, math.max(1, width ?? 0)),
        focusedErrorBorder: width == null && radius == null && focus == null
            ? null
            : outline(base.colorScheme.error, math.max(2, width ?? 0)),
        disabledBorder: width == null && radius == null
            ? null
            : outline(ink.withValues(alpha: .32), width ?? 1),
        enabledBorder: width == null && radius == null
            ? null
            : outline(ink.withValues(alpha: .6), width ?? 1),
        focusedBorder: width == null && radius == null && focus == null
            ? null
            : outline(
                focus ?? base.colorScheme.primary,
                math.max(2, width ?? 0),
              ),
      ),
    );
  }
}
