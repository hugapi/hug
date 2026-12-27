import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import 'projection.dart';
import 'visual_palette.dart';
import 'visual_success.dart';
import 'visual_style.dart';
import 'visual_properties.dart';

export 'visual_field.dart';

const _widths = {'shared': 'Shared', 'narrow': 'Narrow', 'wide': 'Wide'};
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
  'json': 'JSON',
};

/// Edits one placement in the parent's reversible draft. The projection is
/// already public. Neither sample records nor a request channel are needed.
class VisualInspector extends StatelessWidget {
  const VisualInspector({
    super.key,
    required this.block,
    this.ancestors = const [],
    this.field,
    this.onEditField,
    this.onUndoField,
    this.reviewLayoutFirst = false,
    this.redoField = false,
    required this.onChange,
    required this.onEditFunction,
    required this.onRemove,
    required this.onDuplicate,
  });

  final Data block;
  final List<Data> ancestors;
  final String? field;
  final VoidCallback? onEditField, onUndoField;
  final bool reviewLayoutFirst, redoField;
  final ValueChanged<Data> onChange;
  final VoidCallback? onEditFunction, onDuplicate;
  final VoidCallback onRemove;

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
                    'icon' => 'Describe what this icon means. A label can also name a tab.',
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
          if (result != null)
            _Result(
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
                      scope: block['id'],
                      ancestors: ancestors,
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
                  if (!tool)
                    TextButton.icon(
                      onPressed: onDuplicate,
                      icon: const Icon(Icons.copy_outlined, size: 18),
                      label: const Text('Duplicate'),
                    ),
                  if (!tool && onDuplicate == null)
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
                  if (ungroup)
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
  const _Result({required this.result, required this.changed});
  final Data result;
  final ValueChanged<Data> changed;
  @override
  State<_Result> createState() => _ResultState();
}

class _ResultState extends State<_Result> {
  String width = 'shared';
  Data get presentation => widget.result['presentation'] as Data? ?? const {};
  Data get base => width == 'shared'
      ? const {}
      : presentation['shared'] as Data? ?? const {};
  Data get local => presentation[width] as Data? ?? const {};
  Data get view => {...base, ...local};

  // A variant requires its renderer. Keep the other inherited properties
  // live by storing only the individual mappings the author changed.
  void change(String key, dynamic value) {
    final next = {...local};
    if (value == null) {
      next.remove(key);
    } else {
      next[key] = value;
    }
    if (key == 'kind') {
      cleanRoles(next, value ?? base['kind']);
    }
    if (next.isNotEmpty) next.putIfAbsent('kind', () => base['kind'] ?? 'auto');
    setView(next.isEmpty ? null : next);
  }

  void cleanRoles(Data next, String? type) {
    if (!{'timeline', 'calendar'}.contains(type)) next.remove('time');
    if (!{'chart', 'summary'}.contains(type)) next.remove('metric');
  }

  void setView(Data? choice) {
    final next = {...presentation};
    if (choice == null) {
      next.remove(width);
    } else {
      next[width] = choice;
    }
    widget.changed(next);
  }

  Widget _role(
    String label,
    String value,
    List<String> options,
    ValueChanged<String> pick,
  ) {
    return DropdownButtonFormField<String>(
      isExpanded: true,
      initialValue: value,
      decoration: InputDecoration(labelText: label),
      items: [
        for (final name in options)
          DropdownMenuItem(
            value: name,
            child: Text(
              name.isEmpty ? 'None' : name,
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
        ? 'Shared · ${_kinds[base['kind']] ?? 'Check mapping'}'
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
      'cards',
      'list',
      'grid',
      'timeline',
      'calendar',
      'selection',
      'chart',
    }.contains(kind);
    final fields =
        (choice['fields'] as List?)?.cast<String>() ?? columns.toList();
    final visible = fields.toSet();
    final available = columns.difference(visible);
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
    final time = dated ? choice['time'] as String? : null;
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
    final stale =
        dated && !dates.contains(time) ||
        numeric &&
            (metric != null || kind == 'chart') &&
            !metrics.contains(metric) ||
        kind == 'selection' && title == null ||
        !_kinds.containsKey(kind) ||
        fields.isEmpty ||
        visible.length != fields.length ||
        !columns.containsAll(visible) ||
        title != null && !visible.contains(title) ||
        subtitle != null && (!visible.contains(subtitle) || subtitle == title);
    final mapped = !stale && kind != 'auto';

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
        'selection' => (
          'title',
          titles,
          'Choose a title field',
          'Selection displays local details without submitting anything.',
        ),
        _ => ('', const <String>[], '', ''),
      };
      if (role.isEmpty || options.contains(choice[role])) {
        change('kind', type);
        return;
      }
      // The renderer and its date must become valid together. Never infer
      // a date role from a column's name or render an unconfirmed mapping.
      final date = await showDialog<String>(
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
      if (mounted && date != null) {
        final updated = <String, dynamic>{...local, 'kind': type, role: date};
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
        'time' => dates.contains(value),
        'metric' => kind != 'chart' || metrics.contains(value),
        'title' => kind != 'selection' || titles.contains(value),
        'kind' =>
          local.length == 1 ||
              kind != (value ?? 'auto') &&
                  (!{'timeline', 'calendar'}.contains(value) ||
                      dates.contains(base['time'])) &&
                  (value != 'chart' || metrics.contains(base['metric'])) &&
                  (value != 'selection' || titles.contains(base['title'])),
        _ => true,
      };
      final fallback = switch (key) {
        'kind' => inherit,
        'fields' =>
          value == null
              ? 'Declared order'
              : columns.containsAll(value)
              ? 'Shared · ${value.join(' → ')}'
              : 'Check Shared',
        _ =>
          value == null
              ? 'None'
              : columns.contains(value)
              ? 'Shared · $value'
              : 'Check Shared',
      };
      return Row(
        children: [
          Expanded(
            child: Text(
              local.containsKey(key)
                  ? '${_widths[width]} override · $label\nInherited · $fallback'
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
                        onSelected: (_) => setState(() => width = option.key),
                      ),
                  ],
                ),
                Text(switch (width) {
                  'narrow' => 'Under 600 px',
                  'wide' => '600 px and above',
                  _ => 'Applies to both widths unless overridden.',
                }, style: theme.textTheme.bodySmall),
                _Gallery(
                  selected: kind,
                  choose: stale ? null : select,
                  timeline: dates.isNotEmpty,
                  chart: metrics.isNotEmpty,
                  selection: titles.isNotEmpty,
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
                      label: Text('Reset ${_widths[width]}'),
                    ),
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
                    'The app chooses how to show the ${columns.length} public ${columns.length == 1 ? 'field' : 'fields'}.',
                  ),
                if (mapped && time != null) ...[
                  _role(
                    'Date field',
                    time,
                    dates,
                    (name) => change('time', name),
                  ),
                  origin('time', 'Date field'),
                  const Text(
                    'Entries keep their original order and group by day.',
                  ),
                ],
                if (mapped && numeric) ...[
                  if (metrics.isNotEmpty) ...[
                    _role('Numeric field', metric ?? '', [
                      if (kind == 'summary' && base['metric'] == null) '',
                      ...metrics,
                    ], (name) => change('metric', name.isEmpty ? null : name)),
                    origin('metric', 'Numeric field'),
                  ],
                  Text(
                    kind == 'summary'
                        ? 'Count records on this page. A numeric field also shows its sum.'
                        : 'One bar per record on this page.',
                  ),
                ],
                if (mapped && kind == 'json')
                  const Text(
                    'JSON uses public field names and displayed text.',
                  ),
                if (mapped && kind == 'selection')
                  const Text(
                    'Selecting a record shows its details locally. No action runs.',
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
                            !(kind == 'selection' && role == 'title'))
                          '',
                        for (final name in fields)
                          if (name != time &&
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
                if (mapped) ...[
                  Text(switch (kind) {
                    'cards' => 'Card fields',
                    'list' => 'List fields',
                    'grid' => 'Grid fields',
                    'timeline' => 'Timeline fields',
                    _ => 'Columns',
                  }, style: theme.textTheme.titleSmall),
                  origin('fields', 'Field order'),
                  const Text(
                    'Drag or use the arrows to set the reading order.',
                  ),
                ],
              ],
            ),
          ),
          if (mapped)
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
                    ? 'date'
                    : name == metric
                    ? 'numeric'
                    : null;
                return _Field(
                  key: ValueKey(name),
                  name: name,
                  index: i,
                  shape: hints[name],
                  why: fields.length == 1
                      ? 'Keep at least one field'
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
  });
  final bool timeline, chart, selection;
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
              (key != 'selection' || selection);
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
