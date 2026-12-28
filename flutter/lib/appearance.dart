import 'package:flutter/foundation.dart' show kIsWeb, defaultTargetPlatform;
import 'package:material_ui/material_ui.dart';

import 'controls.dart';

typedef _Data = Map<String, dynamic>;

/// Ordered from general to specific within one validated scope. Studio
/// uses this same order to explain the declarations behind each property.
List<String> matchingAppearanceRules(Iterable<String> keys, Set<String> axes) {
  final matches = <({String key, int specificity})>[];
  for (final key in keys) {
    final parts = key == 'shared' ? <String>[] : key.split('+');
    if (parts.every(axes.contains)) {
      matches.add((key: key, specificity: parts.length));
    }
  }
  matches.sort((a, b) => a.specificity.compareTo(b.specificity));
  return [for (final match in matches) match.key];
}

/// Only validated presentation values. A narrow editor can show a wide app,
/// and a web editor can simulate a native target without changing logic.
Map<String, dynamic> resolveAppearance(
  List<Map<String, dynamic>> scopes,
  Set<String> axes,
) {
  final output = <String, dynamic>{};
  for (final layer in scopes) {
    final rules = layer['rules'] as Map;
    for (final key in matchingAppearanceRules(
      rules.keys.cast<String>(),
      axes,
    )) {
      output.addAll(rules[key] as _Data);
    }
  }
  return output;
}

class _Resolved extends InheritedWidget {
  const _Resolved(this.base, this.axes, this.tokens, {required super.child});
  final ThemeData base;
  final Set<String> axes;
  final _Data tokens;
  @override
  bool updateShouldNotify(_Resolved old) =>
      old.base != base || old.axes != axes || old.tokens != tokens;
}

// The site wraps a resolved page in a Theme. Keep its unscaled input and
// sparse declarations available to the next placement, even on a page that
// has no appearance layers of its own.
class _SiteStyle extends ThemeExtension<_SiteStyle> {
  const _SiteStyle(this.base, this.tokens);
  final ThemeData base;
  final _Data tokens;

  ThemeData attach(ThemeData theme) =>
      theme.copyWith(extensions: [...theme.extensions.values, this]);

  @override
  _SiteStyle copyWith() => this;
  @override
  _SiteStyle lerp(_SiteStyle? other, double t) =>
      other == null || t < .5 ? this : other;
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
    final theme = Theme.of(context);
    final site = theme.extension<_SiteStyle>();
    final base = outer?.base ?? site?.base ?? theme;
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
      ...?site?.tokens,
    };
    final resolved = _resolveTheme(context, base, tokens);
    return _Resolved(
      base,
      axes,
      tokens,
      child: Theme(
        data: site?.attach(resolved) ?? resolved,
        child: DefaultTextStyle.merge(
          style: resolved.textTheme.bodyMedium,
          child: child,
        ),
      ),
    );
  }

  /// Authored site settings take precedence over page and control rules.
  static ThemeData siteTheme(BuildContext context, Map<String, dynamic> style) {
    final current = Theme.of(context);
    final tokens = <String, dynamic>{
      if (style['accent'] is String) 'accent': style['accent'],
      if (const {'system', 'mono', 'serif'}.contains(style['font']))
        'font': style['font'],
      if (style['font'] == 'serif-headings') 'serifHeadings': true,
    };
    if (tokens.isEmpty) return current;
    final outer = context.dependOnInheritedWidgetOfExactType<_Resolved>();
    final base =
        outer?.base ?? current.extension<_SiteStyle>()?.base ?? current;
    final theme = _resolveTheme(context, base, {...?outer?.tokens, ...tokens});
    return _SiteStyle(base, tokens).attach(theme);
  }

  static ThemeData _resolveTheme(
    BuildContext context,
    ThemeData base,
    _Data tokens,
  ) {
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
    // A fresh accent theme has colors but no localized font sizes yet.
    // Use the unscaled geometry, including when a site replaces a layer's accent.
    final category =
        Localizations.of<MaterialLocalizations>(
          context,
          MaterialLocalizations,
        )?.scriptCategory ??
        ScriptCategory.englishLike;
    final geometry = theme.typography.geometryThemeFor(category);
    // Keep TextStyle.inherit stable when a resize crosses 100% scale.
    final sized = ThemeData.localize(theme, geometry);
    var text = sized.textTheme.apply(
      fontFamily: family,
      fontSizeFactor: factor,
    );
    if (tokens['serifHeadings'] == true) {
      text = text.copyWith(
        headlineMedium: text.headlineMedium?.copyWith(fontFamily: 'serif'),
        headlineSmall: text.headlineSmall?.copyWith(fontFamily: 'serif'),
      );
    }
    // Unset retains the role-specific weights in hugTheme (including bold
    // headings). An explicit normal also cancels a parent's bold setting.
    if (tokens['emphasis'] case final String emphasis) {
      final weight = emphasis == 'bold' ? FontWeight.bold : FontWeight.normal;
      text = text.copyWith(
        displayLarge: text.displayLarge?.copyWith(fontWeight: weight),
        displayMedium: text.displayMedium?.copyWith(fontWeight: weight),
        displaySmall: text.displaySmall?.copyWith(fontWeight: weight),
        headlineLarge: text.headlineLarge?.copyWith(fontWeight: weight),
        headlineMedium: text.headlineMedium?.copyWith(fontWeight: weight),
        headlineSmall: text.headlineSmall?.copyWith(fontWeight: weight),
        titleLarge: text.titleLarge?.copyWith(fontWeight: weight),
        titleMedium: text.titleMedium?.copyWith(fontWeight: weight),
        titleSmall: text.titleSmall?.copyWith(fontWeight: weight),
        bodyLarge: text.bodyLarge?.copyWith(fontWeight: weight),
        bodyMedium: text.bodyMedium?.copyWith(fontWeight: weight),
        bodySmall: text.bodySmall?.copyWith(fontWeight: weight),
        labelLarge: text.labelLarge?.copyWith(fontWeight: weight),
        labelMedium: text.labelMedium?.copyWith(fontWeight: weight),
        labelSmall: text.labelSmall?.copyWith(fontWeight: weight),
      );
    }

    final r = (tokens['radius'] as num?)?.toDouble();
    final border = r == null ? null : BorderRadius.circular(r);
    final shape = border == null
        ? null
        : RoundedRectangleBorder(borderRadius: border);
    // Preserve platform high-contrast behavior and the normal disabled
    // state. Change only the painted edge, never the size or tap target.
    final strong =
        tokens['interaction'] == 'strong' &&
        !MediaQuery.highContrastOf(context);
    final input = theme.inputDecorationTheme;
    final outline = border == null
        ? input.border
        : OutlineInputBorder(borderRadius: border);
    OutlineInputBorder? focused(Color color) =>
        strong && outline is OutlineInputBorder
        ? outline.copyWith(borderSide: BorderSide(color: color, width: 3))
        : null;
    return tokens.isEmpty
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
                side: strong
                    ? WidgetStateProperty.resolveWith<BorderSide?>((states) {
                        if (states.contains(WidgetState.disabled)) return null;
                        final width = states.contains(WidgetState.pressed)
                            ? 4.0
                            : states.contains(WidgetState.focused)
                            ? 3.0
                            : states.contains(WidgetState.hovered)
                            ? 1.5
                            : null;
                        return width == null
                            ? null
                            : BorderSide(
                                color: theme.colorScheme.onPrimary,
                                width: width,
                              );
                      })
                    : null,
                textStyle: WidgetStatePropertyAll(text.titleSmall),
              ),
            ),
            inputDecorationTheme: border == null && !strong
                ? null
                : input.copyWith(
                    border: outline,
                    focusedBorder: focused(theme.colorScheme.primary),
                    focusedErrorBorder: focused(theme.colorScheme.error),
                  ),
          );
  }
}
