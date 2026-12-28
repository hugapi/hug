import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:material_ui/material_ui.dart';

import 'appearance.dart' show resolveAppearance, HugAppearance;
import 'projection.dart';
import 'reset_button.dart';
import 'visual_sources.dart';
import 'visual_rules.dart';
import 'visual_palette.dart';
import 'visual_preview.dart' show visualLayerName;
import 'visual_properties.dart' show VisualIconPicker;
part 'visual_variants.dart';

const _labels = {
  'accent': 'Accent',
  'font': 'Font',
  'scale': 'Text size',
  'spacing': 'Spacing',
  'radius': 'Corner radius',
  'density': 'Density',
  'emphasis': 'Emphasis',
  'interaction': 'Interaction outlines',
};
const _defaults = {
  'accent': '#225E98',
  'font': 'system',
  'scale': 100,
  'spacing': 'by role',
  'radius': 'by role',
  'density': 'standard',
  'emphasis': 'by role',
  'interaction': 'standard',
};
const _options = <String, List<Object>>{
  'accent': ['#225E98', '#00766A', '#6747A6', '#AC452B', '#865220'],
  'font': ['system', 'serif', 'mono'],
  'scale': [80, 90, 100, 110, 125, 150, 175, 200],
  'spacing': [0, 4, 8, 12, 18, 24, 32, 48, 64],
  'radius': [0, 4, 8, 12, 16, 24, 32, 48],
  'density': ['compact', 'standard', 'comfortable'],
  'emphasis': ['normal', 'bold'],
  'interaction': ['standard', 'strong'],
};

Set<String> _parts(String target) => targetParts(target);

String _target(Set<String> parts) => parts.isEmpty
    ? 'shared'
    : styleAxes.values
          .expand((options) => options.keys)
          .where(parts.contains)
          .join('+');

String _name(String target) => target == 'shared'
    ? 'Shared'
    : [
        for (final axis in styleAxes.values)
          for (final item in axis.entries)
            if (_parts(target).contains(item.key)) item.value,
      ].join(' + ');

String _value(String key, Object value) => switch (key) {
  'scale' => '$value%',
  'spacing' when value == 'by role' => 'By direction',
  'radius' when value == 'by role' => 'By control',
  'spacing' || 'radius' => '$value px',
  'accent' => value.toString(),
  _ => switch (value) {
    'mono' => 'Monospace',
    _ => '${value.toString()[0].toUpperCase()}${value.toString().substring(1)}',
  },
};

/// Inline style controls. Only explicit edits to the selected target leave
/// this widget. Ancestors and effective values never become local defaults.
class VisualStyle extends StatefulWidget {
  const VisualStyle({
    super.key,
    required this.rules,
    required this.onChange,
    required this.ancestors,
    required this.scope,
    this.site,
    this.controlOnly = false,
    this.originalStyle,
    this.block,
    this.input,
    this.tab = false,
    this.initiallyExpanded = false,
    this.onBlock,
  });
  final Data rules;
  final Data? block, input, site, originalStyle;
  final bool tab, controlOnly;
  final bool initiallyExpanded;
  final ValueChanged<Data>? onBlock;
  final ValueChanged<Data> onChange;
  final List<Data> ancestors;
  final String scope;

  @override
  State<VisualStyle> createState() => _VisualStyleState();
}

class _VisualStyleState extends State<VisualStyle> {
  String target = 'shared';
  Data get own => widget.rules[target] as Data? ?? {};
  Set<String> get parts => _parts(target);
  Data get effective => widget.originalStyle == null
      ? widget.rules
      : linkedRules(widget.originalStyle!['rules'], widget.rules);
  bool get full => effective.length >= 96 && !effective.containsKey(target);

  @override
  void didUpdateWidget(VisualStyle oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.scope != widget.scope) target = 'shared';
  }

  void select(String value) => setState(() => target = value);

  void change(String key, Object? value) {
    final local = {...own};
    if (value == null) {
      local.remove(key);
    } else {
      if (full || local[key] == value || conflict(key) != null) return;
      local[key] = value;
    }
    final next = {...widget.rules};
    if (local.isEmpty) {
      next.remove(target);
    } else {
      next[target] = local;
    }
    widget.onChange(next);
  }

  // Equal-size rules on compatible axes can both match the same device.
  // Offer their intersection instead of silently relying on insertion order.
  String? conflict(String property, [Data? source]) {
    for (final entry in (source ?? effective).entries) {
      if ((entry.value as Data).containsKey(property) &&
          tiedTargets(target, entry.key))
        return entry.key;
    }
    return null;
  }

  Map<String, ({Object value, String owner})> inherited() {
    // Keep source and value together through the very same cascade used by
    // the renderer. Resetting an override would reveal exactly this layer.
    final inherited = traceSources([
      ...widget.ancestors,
      {
        'scope': widget.scope,
        'rules': {...widget.rules}..remove(target),
        if (widget.originalStyle != null) 'original': widget.originalStyle,
      },
    ], parts);
    return {
      for (final entry in _defaults.entries)
        entry.key: switch (inherited[entry.key]?.current) {
          final Declaration declaration => (
            value: declaration.value,
            owner: '${declaration.owner} · ${_name(declaration.rule)}',
          ),
          null => (value: entry.value, owner: 'Automatic'),
        },
    };
  }

  Widget selector(
    String label,
    String value,
    Map<String, String> options,
    ValueChanged<String> update,
  ) => DropdownButtonFormField<String>(
    key: ValueKey('style:$label'),
    initialValue: value,
    isExpanded: true,
    decoration: InputDecoration(labelText: label, isDense: true),
    items: [
      for (final entry in options.entries)
        DropdownMenuItem(
          value: entry.key,
          child: Text(
            entry.value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
        ),
    ],
    onChanged: (v) {
      if (v != null) update(v);
    },
  );

  Future<void> custom(String key, Object initial) async {
    final oldTarget = target, oldScope = widget.scope;
    final form = GlobalKey<FormState>();
    var text = initial.toString();
    final range = switch (key) {
      'scale' => (80, 200),
      'spacing' => (0, 64),
      'radius' => (0, 48),
      _ => null,
    };
    final answer = await showDialog<Object>(
      context: context,
      builder: (dialog) {
        void apply() {
          if (form.currentState!.validate()) {
            Navigator.pop(
              dialog,
              range == null ? text.toUpperCase() : int.parse(text, radix: 10),
            );
          }
        }

        final prompt = range == null
            ? 'Use #RRGGBB, for example #225E98.'
            : 'Enter a whole number from ${range.$1} to ${range.$2}.';
        return AlertDialog(
          scrollable: true,
          title: Text('Custom ${_labels[key]!.toLowerCase()}'),
          content: Form(
            key: form,
            child: TextFormField(
              initialValue: text,
              autofocus: true,
              keyboardType: range == null
                  ? TextInputType.text
                  : TextInputType.number,
              textInputAction: TextInputAction.done,
              decoration: InputDecoration(
                labelText: _labels[key],
                helperText: prompt,
                helperMaxLines: 3,
                errorMaxLines: 3,
                suffixText: range == null
                    ? null
                    : key == 'scale'
                    ? '%'
                    : 'px',
              ),
              onChanged: (raw) => text = raw.trim(),
              validator: (_) {
                if (range == null)
                  return RegExp(r'^#[A-Fa-f0-9]{6}$').hasMatch(text)
                      ? null
                      : prompt;
                final number = int.tryParse(text, radix: 10);
                return number == null || number < range.$1 || number > range.$2
                    ? prompt
                    : null;
              },
              onFieldSubmitted: (_) => apply(),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog),
              child: const Text('Cancel'),
            ),
            FilledButton(onPressed: apply, child: const Text('Apply')),
          ],
        );
      },
    );
    if (mounted &&
        answer != null &&
        target == oldTarget &&
        widget.scope == oldScope)
      change(key, answer);
  }

  Widget choice(String key, Object value) {
    final text = Text(
      _value(key, value),
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
    );
    if (key != 'accent') return text;
    final rgb = int.tryParse(value.toString().replaceFirst('#', ''), radix: 16);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (rgb != null) ...[
          Icon(Icons.circle, size: 16, color: Color(0xff000000 | rgb)),
          const SizedBox(width: 6),
        ],
        Flexible(child: text),
      ],
    );
  }

  Widget property(String key, ({Object value, String owner}) inherited) {
    final here = own.containsKey(key);
    final current = own[key] ?? inherited.value;
    final label = _labels[key]!;
    final tie = conflict(key);
    final siteValue = siteOverrides(widget.site)[key];
    final inheritedText =
        '${_value(key, inherited.value)} from ${inherited.owner}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: InputDecorator(
                decoration: InputDecoration(
                  labelText: label,
                  enabled: !full && tie == null,
                  isDense: true,
                ),
                child: DropdownButtonHideUnderline(
                  child: DropdownButton<Object>(
                    key: ValueKey('style:$key'),
                    value: current,
                    isExpanded: true,
                    isDense: true,
                    items: [
                      for (final value in {..._options[key]!, current})
                        DropdownMenuItem<Object>(
                          value: value,
                          child: Semantics(
                            label: label,
                            child: choice(key, value),
                          ),
                        ),
                      if (key == 'accent' || _options[key]!.first is int)
                        DropdownMenuItem<Object>(
                          value: 'custom',
                          child: Text('Custom ${label.toLowerCase()}'),
                        ),
                    ],
                    onChanged: full || tie != null
                        ? null
                        : (value) {
                            if (value == 'custom') {
                              custom(key, current == 'by role' ? '' : current);
                            } else if (value == 'by role') {
                              if (here) change(key, null);
                            } else if (value != null) {
                              change(key, value);
                            }
                          },
                  ),
                ),
              ),
            ),
            resetButton(
              tooltip: 'Reset ${label.toLowerCase()}',
              size: 20,
              onPressed: here ? () => change(key, null) : null,
            ),
          ],
        ),
        Text(
          here
              ? 'Set by ${widget.scope} · ${_name(target)}\nInherits $inheritedText'
              : 'Inherits $inheritedText',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        if (!here && key == 'radius' && inherited.value == 'by role')
          const Text('Cards use 18 px. Inputs and filled buttons use 10 px.'),
        if (!here &&
            key == 'spacing' &&
            inherited.value == 'by role' &&
            siteValue == null)
          const Text(
            'Automatic layouts use 20 px between columns and 18 px between rows. A group gap overrides both.',
          ),
        if (siteValue != null)
          Text(
            'hug.site sets $label to ${sourceValue(key, siteValue)} across this module.'
            '${key == 'accent' ? ' High contrast can override this color.' : ''}',
          ),
        if (key == 'font' && widget.site?['font'] == 'serif-headings')
          const Text(
            'hug.site sets headings to serif. This choice still applies to body text.',
          ),
        if (tie != null) ...[
          Text(
            '${_name(tie)} already sets ${label.toLowerCase()}. Both targets can match the same screen.',
          ),
          TextButton(
            onPressed: () => select(_target(parts.union(_parts(tie)))),
            child: Text('Use ${_name(_target(parts.union(_parts(tie))))}'),
          ),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final values = inherited();
    final scoped = widget.block != null && widget.block!['kind'] != 'reuse';
    final choices = {
      if (widget.input == null) ...effective.keys,
      if (scoped) ...variants.keys,
    };
    return ExpansionTile(
      initiallyExpanded: widget.initiallyExpanded,
      title: Text(widget.input == null ? 'Style' : 'Field style'),
      subtitle: Text(
        target == 'shared'
            ? '${widget.scope} · All platforms'
            : '${widget.scope} · Override · ${_name(target)}',
      ),
      tilePadding: EdgeInsets.zero,
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text(
          'Shared styles apply to all platforms. Changing the preview never changes what you edit. Use Target filters to override a style.',
        ),
        const SizedBox(height: 10),
        if (choices.isNotEmpty || target != 'shared')
          selector('Style target', target, {
            for (final key in {'shared', ...choices, target}) key: _name(key),
          }, select),
        ExpansionTile(
          title: const Text('Target filters'),
          tilePadding: EdgeInsets.zero,
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (final axis in styleAxes.entries)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: selector(
                  axis.key,
                  parts.where(axis.value.containsKey).firstOrNull ?? '',
                  {'': 'Any', ...axis.value},
                  (value) {
                    final next = parts..removeWhere(axis.value.containsKey);
                    if (value.isNotEmpty) next.add(value);
                    select(_target(next));
                  },
                ),
              ),
          ],
        ),
        if (parts.contains('terminal'))
          const Text(
            'Terminal preview uses accent and emphasis. Narrow means fewer than 60 columns. Other graphical properties may have no effect.',
          ),
        if (scoped && target != 'shared') placement(),
        if (widget.input != null && target == 'shared')
          const Text(
            'Edit field sets the shared label and hint. Choose a target filter here to override them for this placement.',
          )
        else if (scoped && target == 'shared')
          const Text(
            'Choose a target filter to change content, size, padding and proportions for that screen.',
          ),
        if (widget.input == null) ...[
          if (full)
            const Text(
              'This scope has 96 targets. Reset one to add a new target.',
            ),
          TextButton.icon(
            onPressed: own.isNotEmpty
                ? () => widget.onChange({...widget.rules}..remove(target))
                : null,
            icon: const Icon(Icons.restart_alt, size: 18),
            label: const Text('Reset target'),
          ),
          const SizedBox(height: 8),
          for (final key in _labels.keys)
            if (!widget.controlOnly || key != 'spacing')
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: property(key, values[key]!),
              ),
          const Text(
            'Strong outlines highlight focused inputs and filled buttons on focus, hover and press. System high contrast takes precedence.',
          ),
          _OutlineSample({
            for (final key in ['interaction', 'radius', 'accent'])
              if (own.containsKey(key) || values[key]!.owner != 'Automatic')
                key: own[key] ?? values[key]!.value,
          }),
          const Text(
            'The accent seeds the Material palette. Flutter adjusts colors for contrast.',
          ),
        ],
      ],
    );
  }
}

/// Exercise local interaction states with no form, action or request.
class _OutlineSample extends StatefulWidget {
  const _OutlineSample(this.tokens);
  final Data tokens;
  @override
  State<_OutlineSample> createState() => _OutlineSampleState();
}

class _OutlineSampleState extends State<_OutlineSample> {
  bool error = false;
  @override
  Widget build(BuildContext context) => ExpansionTile(
    title: const Text('Try outlines'),
    tilePadding: EdgeInsets.zero,
    children: [
      HugAppearance(
        layers: [
          {
            'rules': {'shared': widget.tokens},
          },
        ],
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 10),
            InputDecorator(
              isFocused: true,
              decoration: InputDecoration(
                labelText: 'Focused input',
                errorText: error ? 'Example error' : null,
              ),
              child: const Text('Sample'),
            ),
            const SizedBox(height: 8),
            FilledButton(
              onPressed: () => setState(() => error = !error),
              child: Text(error ? 'Clear example error' : 'Show example error'),
            ),
            const Text('Style sample only. No data is submitted.'),
          ],
        ),
      ),
    ],
  );
}

/// Width can be the sole selector, or one part of a more specific rule.
class OutputTarget extends StatelessWidget {
  const OutputTarget({
    super.key,
    required this.target,
    required this.rules,
    required this.select,
  });
  final String target;
  final Data rules;
  final ValueChanged<String> select;

  static String label(String target) => _name(target);
  static List<String> ancestors(Data rules, String target) {
    final parts = _parts(target);
    return rules.keys
        .where((key) => key != target && parts.containsAll(_parts(key)))
        .toList()
      ..sort((a, b) => _parts(a).length.compareTo(_parts(b).length));
  }

  static ({String target, String property})? tie(
    Data rules,
    String target,
    Data choice,
  ) {
    final parts = _parts(target);
    for (final key in rules.keys) {
      final other = _parts(key);
      if (key == target || parts.length != other.length) continue;
      final all = parts.union(other);
      if (styleAxes.values.every(
        (axis) => all.where(axis.containsKey).length <= 1,
      )) {
        for (final property in choice.keys) {
          if ((rules[key] as Data).containsKey(property))
            return (target: key, property: property);
        }
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final parts = _parts(target);
    return ExpansionTile(
      title: const Text('Result target'),
      subtitle: Text(_name(target)),
      tilePadding: EdgeInsets.zero,
      children: [
        for (final axis in styleAxes.entries)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: DropdownButtonFormField<String>(
              key: ValueKey('result:${axis.key}:$target'),
              isExpanded: true,
              initialValue:
                  parts.where(axis.value.containsKey).firstOrNull ?? '',
              decoration: InputDecoration(
                labelText: 'Result ${axis.key.toLowerCase()}',
              ),
              items: [
                const DropdownMenuItem(value: '', child: Text('Any')),
                for (final item in axis.value.entries)
                  DropdownMenuItem(value: item.key, child: Text(item.value)),
              ],
              onChanged: (value) {
                if (value == null) return;
                final next = _parts(target)
                  ..removeWhere(axis.value.containsKey);
                if (value.isNotEmpty) next.add(value);
                select(_target(next));
              },
            ),
          ),
        for (final key in rules.keys.where(
          (key) => !{'shared', 'narrow', 'wide'}.contains(key),
        ))
          TextButton(
            onPressed: () => select(key),
            child: Text('Edit ${_name(key)}'),
          ),
      ],
    );
  }
}
