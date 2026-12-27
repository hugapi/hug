import 'package:flutter/foundation.dart' show kIsWeb, defaultTargetPlatform;
import 'package:material_ui/material_ui.dart';

import 'controls.dart';

typedef _Data = Map<String, dynamic>;

/// Only validated presentation values. A narrow editor can show a wide app,
/// and a web editor can simulate a native target without changing logic.
Map<String, dynamic> resolveAppearance(
  List<Map<String, dynamic>> scopes,
  Set<String> axes,
) {
  final output = <_Entry>[];
  final properties = <_Entry>[];
  for (final layer in scopes) {
    final rules = layer['rules'] as Map;
    properties.clear();
    for (final key in rules.keys.cast<String>()) {
      final parts = key == 'shared' ? <String>[] : key.split('+');
      if (!parts.every(axes.contains)) continue;
      properties.add((specificity: parts.length, style: rules[key] as _Data));
    }
    properties.sort((a, b) => a.specificity.compareTo(b.specificity));
    output.addAll(properties);
  }
  return {for (final e in output) ...e.style};
}

typedef _Entry = ({int specificity, _Data style});

class _Resolved extends InheritedWidget {
  const _Resolved(this.base, this.axes, this.tokens, {required super.child});
  final ThemeData base;
  final Set<String> axes;
  final _Data tokens;
  @override
  bool updateShouldNotify(_Resolved old) =>
      old.base != base || old.axes != axes || old.tokens != tokens;
}

class HugAppearance extends StatelessWidget {
  const HugAppearance({
    super.key,
    required this.layers,
    required this.child,
    this.renderer,
    this.platform,
  });
  final List<dynamic>? layers;
  final String? renderer, platform;
  final Widget child;
  static Set<String> targets(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_Resolved>()?.axes ??
      {
        kIsWeb ? 'web' : 'native',
        defaultTargetPlatform.name.toLowerCase(),
        Theme.of(context).brightness.name,
        MediaQuery.sizeOf(context).width < 600 ? 'narrow' : 'wide',
      };

  static double spacing(BuildContext context, double fallback) =>
      (context
                  .dependOnInheritedWidgetOfExactType<_Resolved>()
                  ?.tokens['spacing']
              as num?)
          ?.toDouble() ??
      fallback;

  @override
  Widget build(BuildContext context) {
    final outer = context.dependOnInheritedWidgetOfExactType<_Resolved>();
    final base = outer?.base ?? Theme.of(context);
    final axes =
        outer?.axes ??
        {
          renderer ?? (kIsWeb ? 'web' : 'native'),
          platform ?? defaultTargetPlatform.name.toLowerCase(),
          base.brightness.name,
          MediaQuery.sizeOf(context).width < 600 ? 'narrow' : 'wide',
        };
    final tokens = <String, dynamic>{
      ...?outer?.tokens,
      ...resolveAppearance((layers ?? const []).cast<_Data>(), axes),
    };
    final hex = tokens['accent'] as String?;
    final theme = hex == null || MediaQuery.highContrastOf(context)
        ? base
        : hugTheme(
            base.brightness,
            accent: Color(0xff000000 | int.parse(hex.substring(1), radix: 16)),
          );
    final family = switch (tokens['font']) {
      'serif' => 'serif',
      'mono' => 'monospace',
      _ => null,
    };
    final density = switch (tokens['density']) {
      'comfortable' => const VisualDensity(horizontal: 1, vertical: 1),
      'compact' => VisualDensity.compact,
      'standard' => VisualDensity.standard,
      _ => theme.visualDensity,
    };
    final factor = (tokens['scale'] ?? 100) / 100.0;
    var text = theme.textTheme.apply(
      fontFamily: family,
      fontSizeFactor: factor,
    );
    if (tokens['emphasis'] == 'bold') {
      const weight = FontWeight.bold;
      text = text.copyWith(
        bodyMedium: text.bodyMedium?.copyWith(fontWeight: weight),
        bodyLarge: text.bodyLarge?.copyWith(fontWeight: weight),
        titleMedium: text.titleMedium?.copyWith(fontWeight: weight),
        labelLarge: text.labelLarge?.copyWith(fontWeight: weight),
      );
    }

    final r = (tokens['radius'] as num?)?.toDouble();
    final border = r == null ? null : BorderRadius.circular(r);
    final shape = border == null
        ? null
        : RoundedRectangleBorder(borderRadius: border);
    final resolved = tokens.isEmpty
        ? base
        : theme.copyWith(
            textTheme: text,
            visualDensity: density,
            cardTheme: shape == null
                ? null
                : theme.cardTheme.copyWith(
                    shape: shape.copyWith(
                      side: BorderSide(color: theme.colorScheme.outlineVariant),
                    ),
                  ),
            filledButtonTheme: FilledButtonThemeData(
              style: theme.filledButtonTheme.style?.copyWith(
                shape: shape == null ? null : WidgetStatePropertyAll(shape),
                textStyle: WidgetStatePropertyAll(text.titleSmall),
              ),
            ),
            inputDecorationTheme: border == null
                ? null
                : theme.inputDecorationTheme.copyWith(
                    border: OutlineInputBorder(borderRadius: border),
                  ),
          );
    return _Resolved(
      base,
      axes,
      tokens,
      child: Theme(
        data: resolved,
        child: DefaultTextStyle.merge(
          style: resolved.textTheme.bodyMedium,
          child: child,
        ),
      ),
    );
  }
}
