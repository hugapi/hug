import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import 'appearance.dart' show resolveAppearance;
import 'projection.dart';
import 'visual_palette.dart';
import 'visual_success.dart';
import 'visual_style.dart';
import 'visual_properties.dart';

export 'visual_field.dart';

const _widths = {'shared': 'Shared', 'narrow': 'Narrow', 'wide': 'Wide'};
const _clockModes = {
  'absolute': 'Absolute',
  'relative': 'Relative',
  'elapsed': 'Elapsed',
  'upcoming': 'Upcoming',
};
const _clockKinds = {'auto', 'table', 'cards', 'grid', 'list', 'timeline'};
const _custom = {
  'badge': 'Badge field',
  'group': 'Group by',
  'icon': 'Icon',
  'format': 'Title format',
  'companion': 'Companion view',
};
const _options = {
  'icon': {
    'note': 'Note',
    'event': 'Event',
    'person': 'Person',
    'place': 'Place',
    'task': 'Task',
  },
  'format': {
    'plain': 'Plain',
    'uppercase': 'Uppercase',
    'lowercase': 'Lowercase',
  },
  'companion': {'table': 'Table', 'cards': 'Cards', 'list': 'List'},
};
const _kinds = {
  'auto': 'Automatic',
  'table': 'Table',
  'cards': 'Cards',
  'list': 'List',
  'grid': 'Grid',
  'timeline': 'Timeline',
  'calendar': 'Calendar',
  'chart': 'Chart',
  'summary': 'Summary',
  'selection': 'Selection',
  'custom': 'Custom',
  'json': 'JSON',
};

Data _resultRules(Data presentation) => {
  for (final key in _widths.keys)
    if (presentation.containsKey(key)) key: presentation[key],
  ...?presentation['targets'] as Data?,
};

/// A pane is a viewing context. Only an explicit edit action changes the
/// inspector scope, even when the same result is selected in both panes.
class ResultScope extends StatelessWidget {
  const ResultScope({
    super.key,
    required this.result,
    required this.width,
    required this.axes,
    required this.editing,
    required this.select,
  });

  final Data result;
  final String width, editing;
  final Set<String> axes;
  final VoidCallback select;

  @override
  Widget build(BuildContext context) {
    final rules = _resultRules(result['presentation'] as Data? ?? const {});
    final source =
        resolveAppearance([
              {
                'rules': {
                  for (final entry in rules.entries)
                    if (entry.value['kind'] != null)
                      entry.key: <String, dynamic>{'owner': entry.key},
                },
              },
            ], axes)['owner']
            as String?;
    final display = source == null
        ? 'Automatic by default'
        : '${_kinds[rules[source]['kind']]} · ${OutputTarget.label(source)}';
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 8),
      child: Row(
        children: [
          Expanded(
            child: Tooltip(
              message: display,
              excludeFromSemantics: true,
              child: Text(
                display,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
          ),
          Flexible(
            flex: 2,
            child: TextButton(
              onPressed: select,
              child: Text(
                editing == width
                    ? 'Editing ${_widths[width]}'
                    : 'Edit ${_widths[width]} result',
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Edits one placement in the parent's reversible draft. The projection is
/// already public. Neither sample records nor a request channel are needed.
class VisualInspector extends StatelessWidget {
  const VisualInspector({
    super.key,
    required this.block,
    this.connections,
    this.initialResultTarget = 'shared',
    this.onResultTarget,
    this.tab = false,
    this.ancestors = const [],
    this.originalStyle,
    this.field,
    this.onEditField,
    this.onUndoField,
    this.reviewLayoutFirst = false,
    this.stagedField = false,
    this.redoField = false,
    required this.onChange,
    required this.onEditFunction,
    this.onRemove,
    required this.onDuplicate,
  });

  final String initialResultTarget;
  final ValueChanged<String>? onResultTarget;
  final Widget? connections;
  final Data block;
  final bool tab;
  final List<Data> ancestors;
  final Data? originalStyle;
  final String? field;
  final VoidCallback? onEditField, onUndoField;
  final bool reviewLayoutFirst, redoField, stagedField;
  final ValueChanged<Data> onChange;
  final VoidCallback? onEditFunction, onDuplicate;
  final VoidCallback? onRemove;

  @override
  Widget build(BuildContext context) {
    final result = block['result'] as Data?;
    final form = block['form'] as Data?;
    final kind = block['kind'];
    final input = (form?['fields'] as List? ?? [])
        .whereType<Data>()
        .where((f) => f['name'] == field)
        .firstOrNull;
    final tool = kind == 'tool';
    final container = visualContainers.contains(kind);
    final ungroup =
        container && ((block['children'] as List?)?.isNotEmpty ?? false);
    final name = tool
        ? (result != null
              ? 'Result'
              : form != null
              ? 'Form'
              : 'Tool')
        : kind == 'reuse'
        ? 'Linked group'
        : kind == 'draft'
        ? 'Unbound form'
        : visualItems[kind]?.$1 ?? 'Content';
    final textLabel = const {
      'heading': 'Heading text',
      'text': 'Paragraph',
      'label': 'Label text',
      'help': 'Help text',
    }[kind];
    return Material(
      color: Theme.of(context).colorScheme.surface,
      child: CustomScrollView(
        key: ValueKey(block['id']),
        primary: false,
        slivers: [
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(14, 14, 14, 10),
            sliver: SliverToBoxAdapter(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 6,
                children: [
                  Semantics(
                    header: true,
                    child: Text(
                      name,
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  if (tool) ...[
                    if (block['target'] != null)
                      SelectableText(
                        block['target'],
                        style: Theme.of(context).textTheme.bodyMedium
                            ?.copyWith(fontFamily: 'monospace'),
                      ),
                    if (form?['title'] != null) Text(form!['title']),
                    if (input != null) ...[
                      const Divider(),
                      Text(
                        input['label'] ?? field!,
                        style: Theme.of(context).textTheme.titleSmall,
                      ),
                      Text(
                        [
                          field!,
                          input['type'] ?? input['kind'],
                          if (input['required'] == true) 'required',
                        ].join(' · '),
                      ),
                      if (input['reference'] == true)
                        const Text(
                          'Reference choices load only in the running app.',
                        ),
                      if (input['available_if'] != null)
                        Text(
                          "Available when ${input['available_if']['field']} is positive.",
                        ),
                      if (input['hint']?.isNotEmpty == true)
                        Text(input['hint']),
                      if (onEditField != null) ...[
                        if (stagedField)
                          const Text(
                            'Shared field in draft · Review with layout',
                          ),
                        if (reviewLayoutFirst)
                          const Text(
                            'Save the layout before editing field presentation.',
                          ),
                        FilledButton.tonalIcon(
                          icon: const Icon(Icons.edit_outlined, size: 18),
                          label: Text(
                            reviewLayoutFirst
                                ? 'Review layout first'
                                : 'Edit field',
                          ),
                          onPressed: onEditField,
                        ),
                      ],
                      if (onUndoField != null)
                        TextButton.icon(
                          icon: Icon(
                            redoField ? Icons.redo : Icons.undo,
                            size: 18,
                          ),
                          label: Text(
                            redoField
                                ? 'Redo field change'
                                : 'Undo field change',
                          ),
                          onPressed: onUndoField,
                        ),
                    ],
                    if (onEditFunction != null)
                      OutlinedButton.icon(
                        icon: const Icon(Icons.tune, size: 18),
                        label: const Text('Edit function'),
                        onPressed: onEditFunction,
                      ),
                  ],
                  if (textLabel != null)
                    _Content(
                      label: textLabel,
                      text: block['text'] ?? '',
                      multiline: kind == 'text' || kind == 'help',
                      change: (text) => onChange({...block, 'text': text}),
                    ),
                  if (kind == 'icon')
                    VisualIconPicker(
                      token: block['icon'],
                      choose: (name) => onChange({...block, 'icon': name}),
                    ),
                  _Content(
                    label: 'Label (optional)',
                    text: block['label'] ?? '',
                    multiline: false,
                    optional: true,
                    change: (label) => onChange(
                      label.isEmpty
                          ? ({...block}..remove('label'))
                          : {...block, 'label': label},
                    ),
                  ),
                  Text(switch (kind) {
                    'tabs' => 'Set the label on each child to name its tab.',
                    'stack' => 'Layer decorative content here. Keep tools outside a stack.',
                    'icon' => 'Screen readers announce this label. Leave it blank for a decorative icon. Inside Tabs it also names the tab.',
                    'divider' || 'spacer' => 'Names this layer in studio and its tab inside Tabs. The app does not read the divider or space aloud.',
                    _ => 'Also used as the tab name inside Tabs.',
                  }, style: Theme.of(context).textTheme.bodySmall),
                  if (kind == 'spacer')
                    const Text(
                      'Leaves space between items in the reading order.',
                    ),
                ],
              ),
            ),
          ),
          if (connections != null)
            SliverPadding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              sliver: SliverToBoxAdapter(child: connections),
            ),
          if (result != null && result['view_source'] == null)
            _Result(
              initialTarget: initialResultTarget,
              onTarget: onResultTarget,
              result: result,
              changed: (presentation) => onChange({
                ...block,
                'result': {...result, 'presentation': presentation},
              }),
            ),
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 24),
            sliver: SliverToBoxAdapter(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (form != null && block['options'] != null)
                    VisualSuccess(
                      form: form,
                      options: block['options'],
                      onChange: (value) =>
                          onChange({...block, 'options': value}),
                    ),
                  if (ancestors.isNotEmpty)
                    VisualStyle(
                      tab: tab,
                      input: input,
                      block: block,
                      onBlock: onChange,
                      scope: block['id'],
                      ancestors: ancestors,
                      originalStyle: originalStyle,
                      rules: block['style'] ?? <String, dynamic>{},
                      onChange: (value) {
                        final next = {...block};
                        if (value.isEmpty) {
                          next.remove('style');
                        } else {
                          next['style'] = value;
                        }
                        onChange(next);
                      },
                    ),
                  VisualProperties(block: block, onChange: onChange),
                  if (!tool && kind != 'draft')
                    TextButton.icon(
                      onPressed: onDuplicate,
                      icon: const Icon(Icons.copy_outlined, size: 18),
                      label: const Text('Duplicate'),
                    ),
                  if (container && onDuplicate == null)
                    const Text(
                      'Move tools outside this container before duplicating it.',
                    ),
                  TextButton.icon(
                    onPressed: onRemove,
                    icon: Icon(
                      tool
                          ? Icons.visibility_off_outlined
                          : ungroup
                          ? Icons.unarchive_outlined
                          : Icons.delete_outline,
                      size: 18,
                    ),
                    label: Text(
                      tool
                          ? 'Exclude tool'
                          : ungroup
                          ? 'Ungroup'
                          : container
                          ? 'Remove container'
                          : 'Remove',
                    ),
                  ),
                  if (ungroup && onRemove != null)
                    const Text(
                      'Ungroup keeps the children here in the same order.',
                    ),
                  if (tool)
                    const Text(
                      'Excluding a tool hides it from this layout. Its permissions stay the same.',
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Content extends StatefulWidget {
  const _Content({
    required this.label,
    required this.text,
    required this.multiline,
    required this.change,
    this.optional = false,
  });
  final String label, text;
  final bool multiline, optional;
  final ValueChanged<String> change;
  @override
  State<_Content> createState() => _ContentState();
}

class _ContentState extends State<_Content> {
  late final controller = TextEditingController(text: widget.text);
  @override
  void didUpdateWidget(_Content old) {
    super.didUpdateWidget(old);
    if (controller.text != widget.text) {
      // External undo can replace the text while the caret is in this box.
      final end = controller.selection.extentOffset;
      controller.value = TextEditingValue(
        text: widget.text,
        selection: TextSelection.collapsed(
          offset: end.clamp(0, widget.text.length),
        ),
      );
    }
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  String? get error {
    if (widget.optional && widget.text.isEmpty) return null;
    if (widget.text.trim().isEmpty)
      return widget.optional
          ? 'Enter a label or clear it.'
          : 'Add text before saving.';
    final limit = widget.optional ? 256 : 4096;
    if (utf8.encode(widget.text).length > limit)
      return 'Limit this to $limit UTF-8 bytes.';
    return null;
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 10),
    child: TextField(
      controller: controller,
      minLines: widget.multiline ? 3 : 1,
      maxLines: widget.multiline ? 10 : 1,
      decoration: InputDecoration(
        labelText: widget.label,
        errorText: error,
        errorMaxLines: 3,
      ),
      onChanged: widget.change,
    ),
  );
}

class _Result extends StatefulWidget {
  const _Result({
    required this.result,
    required this.changed,
    required this.initialTarget,
    this.onTarget,
  });
  final String initialTarget;
  final ValueChanged<String>? onTarget;
  final Data result;
  final ValueChanged<Data> changed;
  @override
  State<_Result> createState() => _ResultState();
}

const _decimalViews = {'auto', 'table', 'list', 'grid', 'cards'};

class _ResultState extends State<_Result> {
  late String width = widget.initialTarget;
  void selectTarget(String target) {
    setState(() => width = target);
    widget.onTarget?.call(target);
  }

  Data get presentation => widget.result['presentation'] as Data? ?? const {};
  Data get rules => _resultRules(presentation);

  @override
  void didUpdateWidget(_Result oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialTarget != widget.initialTarget)
      width = widget.initialTarget;
  }

  List<String> get parents => OutputTarget.ancestors(rules, width);
  String owner(String property) => OutputTarget.label(
    parents.reversed
            .where((key) => rules[key].containsKey(property))
            .firstOrNull ??
        'shared',
  );
  Data get base {
    final available = rules;
    return {for (final parent in parents) ...available[parent] as Data};
  }

  Data get local => rules[width] as Data? ?? const {};
  Data get view => {...base, ...local};

  // Field and role edits must keep following the inherited renderer.
  void change(String key, dynamic value) {
    final next = {...local};
    if (value == null) {
      next.remove(key);
    } else {
      next[key] = value;
    }
    if (key == 'kind' || key == 'clock') {
      cleanRoles(next, next['kind'] ?? base['kind'] ?? 'auto');
    }
    setView(next.isEmpty ? null : next);
  }

  void cleanRoles(Data next, String type) {
    if (type == 'summary') next.remove('search');
    if (!_decimalViews.contains(type)) next.remove('decimals');
    // Drop unused roles only if removing them cannot resurrect a
    // conflicting inherited mapping.
    if (const {'table', 'summary', 'json'}.contains(type) &&
        base['title'] == null) {
      next.remove('title');
    }
    if (const {'table', 'summary', 'json', 'chart'}.contains(type) &&
        base['subtitle'] == null) {
      next.remove('subtitle');
    }
    if (type != 'custom')
      next.removeWhere((key, _) => _custom.containsKey(key));
    if (!_clockKinds.contains(type)) {
      // A width inherits each shared property independently, even when its
      // renderer changes. Mask a live clock that this view cannot display.
      if ((base['clock'] ?? 'absolute') != 'absolute') {
        next['clock'] = 'absolute';
      } else {
        next.remove('clock');
      }
    }
    final mode = next['clock'] ?? base['clock'] ?? 'absolute';
    if (mode != 'elapsed') next.remove('end');
    if (!{'timeline', 'calendar'}.contains(type) && mode == 'absolute')
      next.remove('time');
    if (!{'chart', 'summary'}.contains(type)) next.remove('metric');
  }

  int rejected = 0;
  void setView(Data? choice) {
    // Same-specificity rules can intersect when changing independent properties.
    final clash = OutputTarget.tie(rules, width, choice ?? const {});
    if (clash != null) {
      setState(() => rejected++);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'No change. ${OutputTarget.label(clash.target)} already sets ${clash.property}. Combine the two filters or reset that property first.',
          ),
        ),
      );
      return;
    }
    final next = {...presentation};
    if (!_widths.containsKey(width)) {
      final extra = <String, dynamic>{...?next['targets'] as Data?};
      if (choice == null) {
        extra.remove(width);
      } else {
        extra[width] = choice;
      }
      if (extra.isEmpty) {
        next.remove('targets');
      } else {
        next['targets'] = extra;
      }
    } else if (choice == null) {
      next.remove(width);
    } else {
      next[width] = choice;
    }
    widget.changed(next);
  }

  Future<void> reuse() async {
    final destination = await showDialog<String>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: const Text('Reuse view'),
        scrollable: true,
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              'Copy the ${OutputTarget.label(width)} custom view. This replaces the selected mapping. A Shared mapping also changes inherited settings.',
            ),
            for (final item in _widths.entries)
              if (item.key != width)
                TextButton.icon(
                  onPressed: () => Navigator.pop(dialog, item.key),
                  icon: const Icon(Icons.content_copy),
                  label: Text('Copy to ${item.value}'),
                ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog),
            child: const Text('Cancel'),
          ),
        ],
      ),
    );
    if (!mounted || destination == null) return;
    // A different shared renderer may supply clock or metric properties.
    // Copy only effective custom mappings, never the underlying row data.
    final source = view;
    final copy = <String, dynamic>{
      'kind': 'custom',
      for (final key in ['title', 'subtitle', 'search', ..._custom.keys])
        if (source[key] != null) key: source[key],
      if (source['fields'] != null)
        'fields': List<String>.from(source['fields']),
      if (destination != 'shared' &&
          (presentation['shared']?['clock'] ?? 'absolute') != 'absolute')
        'clock': 'absolute',
    };
    selectTarget(destination);
    setView(copy);
  }

  Widget _role(
    String label,
    String value,
    List<String> options,
    ValueChanged<String> pick, {
    Map<String, String> labels = const {},
  }) {
    return DropdownButtonFormField<String>(
      isExpanded: true,
      initialValue: value,
      decoration: InputDecoration(labelText: label),
      items: [
        for (final name in options)
          DropdownMenuItem(
            value: name,
            child: Text(
              labels[name] ?? (name.isEmpty ? 'None' : name),
              overflow: TextOverflow.ellipsis,
            ),
          ),
      ],
      onChanged: (value) {
        if (value != null) pick(value);
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final shared = width == 'shared';
    final fromShared = base.containsKey('kind');
    final inherit = fromShared
        ? '${owner('kind')} · ${_kinds[base['kind']] ?? 'Check mapping'}'
        : 'Automatic';
    final columns = (widget.result['columns'] as List? ?? const [])
        .whereType<String>()
        .where(
          (name) => name
              .split('.')
              .every((part) => part.isNotEmpty && !part.startsWith('_')),
        )
        .toSet();
    final hints = {
      for (final f
          in (widget.result['fields'] as List? ?? const []).whereType<Data>())
        if (columns.contains(f['name']) && f['kind'] is String)
          f['name']: f['kind'] as String,
    };
    final choice = view;
    final kind = choice['kind'] ?? 'auto';
    final mappedRows = const {
      'auto',
      'cards',
      'list',
      'grid',
      'timeline',
      'calendar',
      'selection',
      'custom',
      'chart',
    }.contains(kind);
    final fields =
        (choice['fields'] as List?)?.cast<String>() ?? columns.toList();
    final visible = fields.toSet();
    final available = columns.difference(visible);
    final supportsDecimals = _decimalViews.contains(kind);
    final numbers = fields
        .where((field) => {'int', 'float'}.contains(hints[field]))
        .toSet();
    final decimals = supportsDecimals
        ? choice['decimals'] as Data? ?? const <String, dynamic>{}
        : const <String, dynamic>{};
    final inheritedDecimals =
        base['decimals'] as Data? ?? const <String, dynamic>{};
    bool fits(Data settings) => settings.entries.every(
      (e) =>
          numbers.contains(e.key) &&
          e.value is int &&
          e.value >= 0 &&
          e.value <= 6,
    );
    void setPlaces(String field, String value) {
      final settings = {...decimals};
      if (value.isEmpty) {
        settings.remove(field);
      } else {
        settings[field] = int.parse(value);
      }
      change(
        'decimals',
        settings.isEmpty && inheritedDecimals.isEmpty ? null : settings,
      );
    }

    final title = choice['title'] as String?;
    final subtitle = choice['subtitle'] as String?;
    final dates = fields
        .where(
          (name) =>
              columns.contains(name) &&
              const {'date', 'datetime'}.contains(hints[name]) &&
              name != title &&
              name != subtitle,
        )
        .toList();
    final dated = {'timeline', 'calendar'}.contains(kind);
    final supportsClock = _clockKinds.contains(kind);
    final clock = choice['clock'] ?? 'absolute';
    final running = clock != 'absolute';
    final instants = dates.where((name) => hints[name] == 'datetime').toList();
    final elapsed = clock == 'elapsed';
    final end = elapsed ? choice['end'] as String? : null;
    final starts = instants.where((name) => name != choice['end']).toList();
    final canStart =
        starts.isNotEmpty &&
        (choice['end'] == null || instants.contains(choice['end']));
    final times = elapsed
        ? starts
        : running
        ? instants
        : dates;
    final time = dated || running ? choice['time'] as String? : null;
    final ends = instants.where((name) => name != time).toList();
    final timeLabel = elapsed
        ? 'Start field'
        : dated
        ? 'Date field'
        : 'Clock field';
    final clockConflict =
        running &&
        (!supportsClock ||
            !_clockModes.containsKey(clock) ||
            !times.contains(time) ||
            elapsed && !canStart);
    final metrics = fields
        .where(
          (name) =>
              {'int', 'float'}.contains(hints[name]) &&
              name != title &&
              name != subtitle,
        )
        .toList();
    final numeric = {'chart', 'summary'}.contains(kind);
    final metric = numeric ? choice['metric'] as String? : null;
    final titles = fields.where((name) => name != subtitle).toList();
    final custom = kind == 'custom';
    final needsTitle = custom || kind == 'selection';
    final validCustom = _custom.keys.every((key) {
      final value = choice[key];
      return value == null ||
          (_options[key]?.containsKey(value) ?? visible.contains(value));
    });
    final stale =
        !fits(decimals) ||
        custom && !validCustom ||
        clockConflict ||
        dated && !times.contains(time) ||
        numeric &&
            (metric != null || kind == 'chart') &&
            !metrics.contains(metric) ||
        needsTitle && title == null ||
        !_kinds.containsKey(kind) ||
        fields.isEmpty ||
        visible.length != fields.length ||
        !columns.containsAll(visible) ||
        title != null && !visible.contains(title) ||
        subtitle != null && (!visible.contains(subtitle) || subtitle == title);
    final mapped = !stale;
    final ordered = mapped && !numeric;

    Future<String?> chooseField(
      List<String> options,
      String heading,
      String note,
    ) => showDialog<String>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: Text(heading),
        scrollable: true,
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(note),
            for (final name in options)
              TextButton.icon(
                icon: const Icon(Icons.view_column_outlined),
                label: Text(name),
                onPressed: () => Navigator.pop(dialog, name),
              ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog),
            child: const Text('Cancel'),
          ),
        ],
      ),
    );

    Future<void> chooseClock(String? mode) async {
      if (mode == null || mode == clock) return;
      final availableTimes = mode == 'elapsed' ? starts : instants;
      if (mode == 'absolute' || availableTimes.contains(choice['time'])) {
        change('clock', mode);
        return;
      }
      final field = await chooseField(
        availableTimes,
        mode == 'elapsed' ? 'Choose a start field' : 'Choose a clock field',
        'Select a datetime. Values without a time zone keep their original text.',
      );
      if (mounted && field != null) {
        final next = <String, dynamic>{...local, 'clock': mode, 'time': field};
        cleanRoles(next, kind);
        setView(next);
      }
    }

    Future<void> select(String type) async {
      if (local['kind'] == type) return;
      final (role, options, heading, note) = switch (type) {
        'timeline' || 'calendar' => (
          'time',
          dates,
          'Group entries by date',
          'Choose a date field. Entries retain their original order within each day.',
        ),
        'chart' => (
          'metric',
          metrics,
          'Choose a numeric field',
          'Plot one bar per visible record.',
        ),
        'custom' || 'selection' => (
          'title',
          titles,
          'Choose a title field',
          type == 'custom'
              ? 'Choose the main text for each record. You can then add an icon, badge and groups.'
              : 'Selection displays local details without submitting anything.',
        ),
        _ => ('', const <String>[], '', ''),
      };
      if (role.isEmpty || options.contains(choice[role])) {
        change('kind', type);
        return;
      }
      // Commit the renderer and its required role together.
      final field = await chooseField(options, heading, note);
      if (mounted && field != null) {
        final updated = <String, dynamic>{...local, 'kind': type, role: field};
        cleanRoles(updated, type);
        setView(updated);
      }
    }

    void updateFields(List<String> order) => change('fields', order);
    void move(int old, int next) {
      if (old == next) return;
      final ordered = [...fields];
      ordered.insert(next, ordered.removeAt(old));
      updateFields(ordered);
    }

    Widget origin(String key, String label) {
      final value = base[key];
      final resettable = switch (key) {
        'time' => times.contains(value),
        'end' => value == null || ends.contains(value),
        'clock' =>
          value == null ||
              value == 'absolute' ||
              supportsClock &&
                  instants.contains(choice['time']) &&
                  (value != 'elapsed' ||
                      canStart && starts.contains(choice['time'])),
        'decimals' => fits(inheritedDecimals),
        'fields' =>
          value == null || decimals.keys.every((name) => value.contains(name)),
        'metric' => kind != 'chart' || metrics.contains(value),
        'title' => !needsTitle || titles.contains(value),
        'badge' || 'group' => value == null || visible.contains(value),
        'kind' =>
          local.length == 1 ||
              kind == (value ?? 'auto') ||
              (!{'timeline', 'calendar'}.contains(value) ||
                      dates.contains(base['time'])) &&
                  (value != 'chart' || metrics.contains(base['metric'])) &&
                  (value != 'custom' || validCustom) &&
                  (!{'selection', 'custom'}.contains(value) ||
                      titles.contains(base['title'])),
        _ => true,
      };
      final fallback = switch (key) {
        'kind' => inherit,
        'search' =>
          value == null
              ? 'Off by default'
              : '${owner(key)} · ${value == true ? 'On' : 'Off'}',
        'clock' =>
          value == null
              ? 'Absolute'
              : '${owner(key)} · ${_clockModes[value] ?? 'Check mapping'}',
        'icon' || 'format' || 'companion' =>
          value == null
              ? 'Default'
              : '${owner(key)} · ${_options[key]?[value] ?? 'Check mapping'}',
        'decimals' =>
          value == null
              ? 'Original numbers'
              : !fits(inheritedDecimals)
              ? 'Check inherited fields'
              : '${owner(key)} · ${inheritedDecimals.isEmpty ? 'Original numbers' : inheritedDecimals.entries.map((e) => '${e.key} (${e.value})').join(', ')}',
        'fields' =>
          value == null
              ? 'Declared order'
              : columns.containsAll(value)
              ? '${owner(key)} · ${value.join(' → ')}'
              : 'Check Shared',
        _ =>
          value == null
              ? 'None'
              : columns.contains(value)
              ? '${owner(key)} · $value'
              : 'Check Shared',
      };
      return Row(
        children: [
          Expanded(
            child: Text(
              local.containsKey(key)
                  ? '${OutputTarget.label(width)} override · $label\nInherited · $fallback'
                  : key == 'kind' && shared
                  ? 'Automatic by default'
                  : 'Inherited · $fallback',
              style: theme.textTheme.bodySmall,
            ),
          ),
          if (local.containsKey(key) && resettable)
            IconButton(
              tooltip: 'Reset $key',
              icon: const Icon(Icons.restart_alt, size: 18),
              onPressed: () => change(key, null),
            ),
        ],
      );
    }

    return SliverPadding(
      key: ValueKey(rejected),
      padding: const EdgeInsets.symmetric(horizontal: 14),
      sliver: SliverMainAxisGroup(
        slivers: [
          SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 10,
              children: [
                const Divider(),
                Text('Display width', style: theme.textTheme.titleSmall),
                Wrap(
                  spacing: 5,
                  runSpacing: 4,
                  children: [
                    for (final option in _widths.entries)
                      ChoiceChip(
                        selected: width == option.key,
                        showCheckmark: false,
                        label: Text(option.value),
                        labelPadding: const EdgeInsets.symmetric(horizontal: 6),
                        padding: const EdgeInsets.all(4),
                        onSelected: (_) => selectTarget(option.key),
                      ),
                  ],
                ),
                Text(switch (width) {
                  'narrow' => 'Under 600 px',
                  'wide' => '600 px and above',
                  _ => 'Applies to both widths unless overridden.',
                }, style: theme.textTheme.bodySmall),
                OutputTarget(target: width, rules: rules, select: selectTarget),
                ...[
                  _Gallery(
                    selected: kind,
                    choose: stale ? null : select,
                    timeline: dates.isNotEmpty,
                    chart: metrics.isNotEmpty,
                    selection: titles.isNotEmpty,
                    custom: titles.isNotEmpty && validCustom,
                  ),
                  if (!stale && !validCustom)
                    Text(
                      'Restore the shared badge and grouping fields before switching to Custom.',
                      style: theme.textTheme.bodySmall,
                    ),
                  if (!stale && metrics.isEmpty)
                    Text(
                      'Chart needs an integer or decimal field separate from title and subtitle.',
                      style: theme.textTheme.bodySmall,
                    ),
                  if (!stale && dates.isEmpty)
                    Text(
                      'Timeline needs a visible date or datetime separate from the title and subtitle.',
                      style: theme.textTheme.bodySmall,
                    ),
                  Semantics(
                    liveRegion: true,
                    child: origin('kind', _kinds[kind] ?? 'Check mapping'),
                  ),
                  if (local.isNotEmpty)
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        onPressed: () => setView(null),
                        icon: const Icon(Icons.restart_alt, size: 18),
                        label: Text('Reset ${OutputTarget.label(width)}'),
                      ),
                    ),
                  if (!fits(decimals))
                    TextButton.icon(
                      onPressed: () => change(
                        'decimals',
                        inheritedDecimals.isEmpty ? null : <String, dynamic>{},
                      ),
                      icon: const Icon(Icons.restart_alt),
                      label: const Text('Use original numbers'),
                    ),
                  if (clockConflict)
                    TextButton.icon(
                      onPressed: () => change('clock', 'absolute'),
                      icon: const Icon(Icons.schedule),
                      label: const Text('Use absolute time'),
                    ),
                  if (stale)
                    Semantics(
                      liveRegion: true,
                      child: Text(
                        columns.isEmpty
                            ? 'No public fields available. Check the result definition.'
                            : local.isEmpty
                            ? 'This mapping no longer fits the public fields. Check Shared.'
                            : 'This mapping no longer fits the public fields. Reset this width to use its inherited view.',
                        style: TextStyle(color: theme.colorScheme.error),
                      ),
                    ),
                  if (!stale && kind == 'auto')
                    Text(
                      'Showing ${fields.length} of ${columns.length} public fields. The app uses cards in compact spaces and a table when there is room.',
                    ),
                  if (!stale && kind != 'summary') ...[
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Search this page'),
                      subtitle: Text(
                        kind == 'chart'
                            ? 'Match chart labels and values on this page only.'
                            : 'Search displayed fields in loaded records without another request.',
                      ),
                      value: choice['search'] == true,
                      onChanged: (v) => change('search', v),
                    ),
                    origin('search', 'Page search'),
                  ],
                  if (!stale && supportsClock && instants.isNotEmpty) ...[
                    InputDecorator(
                      decoration: const InputDecoration(
                        labelText: 'Time display',
                      ),
                      child: DropdownButtonHideUnderline(
                        child: DropdownButton<String>(
                          value: clock,
                          isExpanded: true,
                          isDense: true,
                          items: [
                            for (final mode in _clockModes.entries)
                              DropdownMenuItem(
                                value: mode.key,
                                enabled: mode.key != 'elapsed' || canStart,
                                child: Text(mode.value),
                              ),
                          ],
                          onChanged: chooseClock,
                        ),
                      ),
                    ),
                    if (!canStart && !elapsed)
                      const Text(
                        'Restore the inherited end field and a distinct start field to use elapsed time.',
                      ),
                    if (local.containsKey('clock') || base.containsKey('clock'))
                      origin('clock', 'Time display'),
                    if (running)
                      Text(switch (clock) {
                        'elapsed' =>
                          end == null
                              ? 'Show time since the start, or time until it begins.'
                              : 'An end time fixes the total. Rows with no end keep counting.',
                        'upcoming' =>
                          'Show time until due or how long overdue.',
                        _ => 'Show how long ago or how far ahead.',
                      }),
                    if (running)
                      Text(
                        end == null
                            ? 'Updates every minute while visible. Datetimes without a time zone stay unchanged.'
                            : 'Use timestamps with time zones. Only running intervals update each minute.',
                        style: theme.textTheme.bodySmall,
                      ),
                  ] else if (!stale &&
                      supportsClock &&
                      hints.containsValue('datetime'))
                    Text(
                      'A live clock needs a visible datetime separate from the title and subtitle.',
                      style: theme.textTheme.bodySmall,
                    ),
                  if (!stale && time != null) ...[
                    _role(
                      timeLabel,
                      time,
                      times,
                      (name) => change('time', name),
                    ),
                    origin('time', timeLabel),
                    if (elapsed && ends.isNotEmpty) ...[
                      _role(
                        'End field',
                        end ?? '',
                        [if (base['end'] == null) '', ...ends],
                        (name) => change('end', name.isEmpty ? null : name),
                        labels: const {'': 'Until now'},
                      ),
                      if (end != null) origin('end', 'End field'),
                    ] else if (elapsed)
                      const Text(
                        'A second visible datetime lets you show completed intervals.',
                      ),
                    if (dated)
                      const Text(
                        'Entries keep their original order and group by day.',
                      ),
                  ],
                  if (mapped && numeric) ...[
                    if (metrics.isNotEmpty) ...[
                      _role(
                        'Numeric field',
                        metric ?? '',
                        [
                          if (kind == 'summary' && base['metric'] == null) '',
                          ...metrics,
                        ],
                        (name) => change('metric', name.isEmpty ? null : name),
                      ),
                      origin('metric', 'Numeric field'),
                    ],
                    Text(
                      kind == 'summary'
                          ? 'Count records on this page. A numeric field also shows its sum.'
                          : 'One bar per record on this page. The title and numeric field determine what appears.',
                    ),
                    if (available.isNotEmpty)
                      const Text(
                        'Restore hidden fields below to make them available for mapping.',
                      ),
                    if (local.containsKey('fields') ||
                        base.containsKey('fields'))
                      origin('fields', 'Available fields'),
                  ],
                  if (mapped && kind == 'json')
                    const Text(
                      'JSON uses public field names and displayed text.',
                    ),
                  if (mapped && kind == 'selection')
                    const Text(
                      'Selecting a record shows its details locally. No action runs.',
                    ),
                  if (mapped)
                    for (final role in [
                      if (!mappedRows) 'title',
                      if (!mappedRows || kind == 'chart') 'subtitle',
                    ])
                      if (choice[role] != null)
                        Text(
                          local.containsKey(role)
                              ? 'The $role field ${choice[role]} is still mapped. Switch to Cards to edit it.'
                              : 'The $role field ${choice[role]} comes from ${owner(role)}. Change it there before hiding the field.',
                        ),
                  if (mapped && mappedRows) ...[
                    for (final role in [
                      'title',
                      if (kind != 'chart') 'subtitle',
                    ]) ...[
                      _role(
                        role == 'title' ? 'Title field' : 'Subtitle field',
                        choice[role] ?? '',
                        [
                          if (base[role] == null &&
                              !(needsTitle && role == 'title'))
                            '',
                          for (final name in fields)
                            if (name != time &&
                                name != end &&
                                name != metric &&
                                name != (role == 'title' ? subtitle : title))
                              name,
                        ],
                        (name) => change(role, name.isEmpty ? null : name),
                      ),
                      if (local.containsKey(role) || base.containsKey(role))
                        origin(role, role),
                    ],
                  ],
                  if (mapped && custom) ...[
                    for (final role in _custom.entries) ...[
                      _role(
                        role.value,
                        choice[role.key] ?? '',
                        [
                          if (base[role.key] == null) '',
                          ...?_options[role.key]?.keys,
                          if (!_options.containsKey(role.key)) ...fields,
                        ],
                        (value) =>
                            change(role.key, value.isEmpty ? null : value),
                        labels: {
                          if (role.key == 'format') '': 'Plain (default)',
                          ...?_options[role.key],
                        },
                      ),
                      if (local.containsKey(role.key) ||
                          base.containsKey(role.key))
                        origin(role.key, role.value),
                    ],
                    const Text(
                      'Formatting affects the title only. The companion shows the same records without another read.',
                    ),
                    OutlinedButton.icon(
                      onPressed: reuse,
                      icon: const Icon(Icons.content_copy),
                      label: const Text('Reuse view'),
                    ),
                  ],
                  if (mapped && supportsDecimals && numbers.isNotEmpty) ...[
                    Text('Number display', style: theme.textTheme.titleSmall),
                    for (final name in numbers)
                      _role(
                        'Decimal places · $name',
                        decimals[name]?.toString() ?? '',
                        ['', for (var n = 0; n <= 6; n++) '$n'],
                        (value) => setPlaces(name, value),
                        labels: const {'': 'Original'},
                      ),
                    if (local.containsKey('decimals') ||
                        inheritedDecimals.isNotEmpty) ...[
                      origin('decimals', 'Number display'),
                      const Text(
                        'Search matches the displayed numbers. Rounding leaves the original values unchanged. Each override replaces the entire number display setting.',
                      ),
                    ],
                  ],
                  if (ordered) ...[
                    Text(switch (kind) {
                      'cards' => 'Card fields',
                      'list' => 'List fields',
                      'grid' => 'Grid fields',
                      'timeline' => 'Timeline fields',
                      'custom' => 'Custom fields',
                      _ => 'Columns',
                    }, style: theme.textTheme.titleSmall),
                    origin('fields', 'Field order'),
                    const Text(
                      'Drag or use the arrows to set the reading order.',
                    ),
                  ],
                ],
              ],
            ),
          ),
          if (ordered)
            SliverReorderableList(
              itemCount: fields.length,
              onReorderItem: move,
              itemBuilder: (context, i) {
                final name = fields[i];
                final role = name == title
                    ? 'title'
                    : name == subtitle
                    ? 'subtitle'
                    : name == time
                    ? running
                          ? 'clock'
                          : 'date'
                    : name == end
                    ? 'end'
                    : name == metric
                    ? 'numeric'
                    : custom && name == choice['badge']
                    ? 'badge'
                    : custom && name == choice['group']
                    ? 'grouping'
                    : null;
                return _Field(
                  key: ValueKey(name),
                  name: name,
                  index: i,
                  shape: hints[name],
                  why: fields.length == 1
                      ? 'Keep at least one field'
                      : decimals.containsKey(name)
                      ? 'Choose Original for $name first'
                      : role == null
                      ? null
                      : 'Change the $role field first',
                  up: i == 0 ? null : () => move(i, i - 1),
                  down: i == fields.length - 1 ? null : () => move(i, i + 1),
                  hide: () => updateFields([...fields]..removeAt(i)),
                );
              },
            ),
          if (mapped)
            SliverToBoxAdapter(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 6,
                children: [
                  if (available.isNotEmpty) ...[
                    Text('Hidden fields', style: theme.textTheme.titleSmall),
                    Wrap(
                      spacing: 6,
                      children: [
                        for (final name in available)
                          ActionChip(
                            avatar: const Icon(Icons.add, size: 16),
                            label: Text(name),
                            onPressed: () => updateFields([...fields, name]),
                          ),
                      ],
                    ),
                  ],
                  Text(
                    'Only the display changes. Hidden fields remain in the result.',
                    style: theme.textTheme.bodySmall,
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _Field extends StatelessWidget {
  const _Field({
    super.key,
    this.shape,
    required this.name,
    required this.index,
    required this.up,
    required this.down,
    required this.hide,
    required this.why,
  });
  final String name;
  final String? shape;
  final int index;
  final VoidCallback? up, down;
  final VoidCallback hide;
  final String? why;
  @override
  Widget build(BuildContext context) {
    Widget arrow(bool first) => IconButton(
      tooltip: 'Move $name ${first ? 'up' : 'down'}',
      visualDensity: VisualDensity.compact,
      onPressed: first ? up : down,
      icon: Icon(first ? Icons.arrow_upward : Icons.arrow_downward, size: 18),
    );
    return Material(
      color: Theme.of(context).colorScheme.surface,
      child: Row(
        children: [
          ReorderableDragStartListener(
            index: index,
            child: Tooltip(
              message: 'Drag $name',
              child: const SizedBox(
                width: 24,
                height: 46,
                child: Icon(Icons.drag_indicator, size: 18),
              ),
            ),
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(name),
                if (shape != null)
                  Text(shape!, style: Theme.of(context).textTheme.bodySmall),
              ],
            ),
          ),
          arrow(true),
          arrow(false),
          IconButton(
            tooltip: why ?? 'Hide $name',
            onPressed: why == null ? hide : null,
            visualDensity: VisualDensity.compact,
            icon: Icon(
              why == null ? Icons.visibility_off_outlined : Icons.lock_outline,
              size: 18,
            ),
          ),
        ],
      ),
    );
  }
}

class _Gallery extends StatelessWidget {
  const _Gallery({
    required this.selected,
    required this.choose,
    required this.timeline,
    required this.chart,
    required this.selection,
    required this.custom,
  });
  final bool timeline, chart, selection, custom;
  final String selected;
  final ValueChanged<String>? choose;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context), colors = theme.colorScheme;
    return LayoutBuilder(
      builder: (context, box) {
        final compact =
            box.maxWidth < 225 ||
            MediaQuery.textScalerOf(context).scale(12) > 14;
        Widget tile(String key, String label) {
          final chosen = key == selected;
          final enabled =
              choose != null &&
              (!{'timeline', 'calendar'}.contains(key) || timeline) &&
              (key != 'chart' || chart) &&
              (key != 'selection' || selection) &&
              (key != 'custom' || custom);
          final shade = chosen ? colors.primaryContainer : colors.surface;
          final tone = !enabled
              ? theme.disabledColor
              : chosen
              ? colors.onPrimaryContainer
              : colors.onSurfaceVariant;
          final drawing = Icon(
            switch (key) {
              'table' => Icons.table_chart_outlined,
              'cards' => Icons.view_agenda_outlined,
              'list' => Icons.view_list_outlined,
              'grid' => Icons.grid_view_outlined,
              'timeline' => Icons.timeline,
              'calendar' => Icons.calendar_month_outlined,
              'summary' => Icons.functions,
              'chart' => Icons.bar_chart,
              'selection' => Icons.list_alt,
              'json' => Icons.data_object,
              'custom' => Icons.dashboard_customize_outlined,
              _ => Icons.auto_awesome_mosaic_outlined,
            },
            size: 24,
            color: tone,
          );
          final title = Text(
            label,
            style: theme.textTheme.labelMedium?.copyWith(color: tone),
          );
          return Semantics(
            selected: chosen,
            button: true,
            enabled: enabled,
            child: Material(
              color: shade,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
                side: BorderSide(
                  color: chosen ? colors.primary : colors.outlineVariant,
                  width: chosen ? 1.5 : 1,
                ),
              ),
              clipBehavior: Clip.antiAlias,
              child: InkWell(
                onTap: enabled ? () => choose!(key) : null,
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    vertical: 10,
                    horizontal: 4,
                  ),
                  child: compact
                      ? Row(
                          children: [
                            const SizedBox(width: 8),
                            drawing,
                            const SizedBox(width: 12),
                            Expanded(child: title),
                          ],
                        )
                      : Column(spacing: 6, children: [drawing, title]),
                ),
              ),
            ),
          );
        }

        return compact
            ? Column(
                spacing: 6,
                children: [
                  for (final item in _kinds.entries) tile(item.key, item.value),
                ],
              )
            : Column(
                spacing: 6,
                children: [
                  for (var i = 0; i < _kinds.length; i += 3)
                    Row(
                      spacing: 6,
                      children: [
                        for (final item in _kinds.entries.skip(i).take(3))
                          Expanded(child: tile(item.key, item.value)),
                      ],
                    ),
                ],
              );
      },
    );
  }
}
