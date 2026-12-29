import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'projection.dart';

/// Build a detached sketch. Only the host can request a Python proposal.
Future<Data?> recordPlan(BuildContext context, {Data? initial}) =>
    showDialog<Data>(
      context: context,
      barrierDismissible: false,
      builder: (_) => _RecordPlan(initial),
    );

const _types = {
  'str': 'Text',
  'int': 'Integer',
  'float': 'Decimal',
  'bool': 'Boolean',
};
final _namePattern = RegExp(r'^[A-Za-z][A-Za-z0-9_]*$');
final _keywords =
    ('False None True and as assert async await break class continue def del elif else except '
            'finally for from global if import in is lambda nonlocal not or pass raise return try while with yield')
        .split(' ')
        .toSet();

// Offer editable suggestions only. Never normalize a manually supplied name.
String _snake(String name) => name
    .replaceAllMapped(RegExp('([A-Z]+)([A-Z][a-z])'), (m) => '${m[1]}_${m[2]}')
    .replaceAllMapped(RegExp('([a-z0-9])([A-Z])'), (m) => '${m[1]}_${m[2]}')
    .toLowerCase();

String _plural(String name) {
  if (name.isEmpty) return '';
  if (RegExp(r'[^aeiou]y$').hasMatch(name))
    return '${name.substring(0, name.length - 1)}ies';
  if (RegExp(r'(s|x|z|ch|sh)$').hasMatch(name)) return '${name}es';
  return '${name}s';
}

class _Input {
  _Input(String text, {this.kind = 'str', this.unique})
    : controller = TextEditingController(text: text);
  final TextEditingController controller;
  final focus = FocusNode();
  String kind;
  String? unique;
  bool manual = false;
  String get value => controller.text.trim();
  void suggest(String text) {
    if (manual) return;
    controller.text = text;
  }

  void dispose() {
    controller.dispose();
    focus.dispose();
  }
}

class _RecordPlan extends StatefulWidget {
  const _RecordPlan(this.initial);
  final Data? initial;
  @override
  State<_RecordPlan> createState() => _RecordPlanState();
}

class _RecordPlanState extends State<_RecordPlan> {
  final record = _Input(''),
      reader = _Input(''),
      writer = _Input(''),
      parameter = _Input(''),
      path = _Input(''),
      stamp = _Input('timestamp');
  final fields = <_Input>[];
  bool timestamp = true, details = false, sqlite = false;
  _Input? invalid;
  String? problem;

  @override
  void initState() {
    super.initState();
    final initial = widget.initial;
    if (initial != null) {
      for (final entry in {
        'record': record,
        'reader': reader,
        'path': path,
        'writer': writer,
        'parameter': parameter,
      }.entries) {
        entry.value.controller.text = initial[entry.key] ?? '';
        entry.value.manual = true;
      }
      sqlite = initial['storage'] == 'sqlite';
      timestamp = initial['timestamp'] != null;
      if (timestamp) stamp.controller.text = initial['timestamp'];
      for (final field in initial['fields'] ?? const []) {
        fields.add(
          _Input(field['name'], kind: field['kind'], unique: field['unique']),
        );
      }
    }
    if (fields.isEmpty) fields.add(_Input('title'));
  }

  @override
  void dispose() {
    for (final field in [
      record,
      reader,
      writer,
      parameter,
      path,
      stamp,
      ...fields,
    ]) {
      field.dispose();
    }
    super.dispose();
  }

  void edit(_Input input) {
    input.manual = true;
    if (invalid != null || input == path) setState(() => invalid = null);
    if (input == record) {
      final name = _snake(record.value);
      parameter.suggest(name);
      writer.suggest(name.isEmpty ? '' : 'create_$name');
      reader.suggest(_plural(name));
    }
    if (input == record || input == reader) {
      path.suggest(reader.value.isEmpty ? '' : '${reader.value}.py');
      setState(() {});
    }
  }

  void focus(_Input input) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      input.focus.requestFocus();
      final target = input.focus.context;
      if (target != null) Scrollable.ensureVisible(target, alignment: .3);
    });
  }

  void finish() {
    // Immediate spelling feedback. The Rust planner still validates names,
    // shape, imports, effects and the destination against the current project.
    void reject(_Input field, String reason) {
      setState(() {
        invalid = field;
        problem = reason;
        if ([path, writer, parameter].contains(field)) details = true;
      });
      focus(field);
    }

    final identifiers = <String>{}, inputs = <String>{};
    for (final field in [
      record,
      reader,
      ...fields,
      if (timestamp) stamp,
      path,
      writer,
      parameter,
    ]) {
      final name = field.value;
      if (field == path && !name.endsWith('.py'))
        return reject(field, 'Use a new .py file in this folder.');
      final id = field == path ? name.substring(0, name.length - 3) : name;
      if (!_namePattern.hasMatch(id) || _keywords.contains(id)) {
        return reject(
          field,
          field == path
              ? 'Use a module name such as entries.py.'
              : 'Use a public Python name starting with a letter.',
        );
      }
      if ((field == record || field == writer || field == reader) &&
          !identifiers.add(name)) {
        return reject(
          field,
          'Use different names for the record and each function.',
        );
      }
      if ((field == stamp || fields.contains(field)) && !inputs.add(name)) {
        return reject(field, 'Each field needs a different name.');
      }
      if (field.unique != null && (!sqlite || field.kind != 'str')) {
        return reject(
          field,
          'Turn off uniqueness here or choose Text and SQLite.',
        );
      }
      if (!_types.containsKey(field.kind))
        return reject(field, 'Choose a supported field type.');
    }
    Navigator.pop<Data>(context, {
      if (sqlite) 'storage': 'sqlite',
      'path': path.value,
      'record': record.value,
      'reader': reader.value,
      'writer': writer.value,
      'parameter': parameter.value,
      'fields': [
        for (final input in fields)
          {
            'name': input.value,
            'kind': input.kind,
            if (input.unique != null) 'unique': input.unique,
          },
      ],
      'timestamp': timestamp ? stamp.value : null,
    });
  }

  void reorder(int from, int to) {
    final field = fields[from];
    setState(() => fields.insert(to, fields.removeAt(from)));
    focus(field);
  }

  Widget name(_Input field, String label, {String? hint}) => TextField(
    key: ObjectKey(field.controller),
    controller: field.controller,
    focusNode: field.focus,
    autofocus: field == record,
    decoration: InputDecoration(
      labelText: label,
      hintText: hint,
      errorText: field == invalid ? problem : null,
      errorMaxLines: 3,
    ),
    enableSuggestions: false,
    autocorrect: false,
    textInputAction: TextInputAction.next,
    onChanged: (_) => edit(field),
  );

  Widget row(int i, bool compact) {
    final input = fields[i];
    final n = i + 1;
    final actions = Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        IconButton(
          tooltip: 'Move field $n up',
          icon: const Icon(Icons.arrow_upward),
          onPressed: i == 0 ? null : () => reorder(i, i - 1),
        ),
        IconButton(
          tooltip: 'Move field $n down',
          icon: const Icon(Icons.arrow_downward),
          onPressed: n == fields.length ? null : () => reorder(i, i + 1),
        ),
        IconButton(
          tooltip: 'Remove field $n',
          icon: const Icon(Icons.remove_circle_outline),
          onPressed: fields.length == 1
              ? null
              : () {
                  setState(() {
                    fields.removeAt(i);
                    invalid = null;
                  });
                  focus(fields[i < fields.length ? i : i - 1]);
                  input.dispose();
                },
        ),
      ],
    );
    final type = DropdownButtonFormField<String>(
      initialValue: _types.containsKey(input.kind) ? input.kind : null,
      decoration: InputDecoration(labelText: 'Field $n type'),
      isExpanded: true,
      items: [
        for (final entry in _types.entries)
          DropdownMenuItem(
            value: entry.key,
            child: Text(
              '${entry.value} · ${entry.key}',
              overflow: TextOverflow.ellipsis,
            ),
          ),
      ],
      onChanged: (value) {
        if (value != null)
          setState(() {
            input.kind = value;
            invalid = null;
          });
      },
    );
    final drag = ReorderableDragStartListener(
      index: i,
      child: const MouseRegion(
        cursor: SystemMouseCursors.grab,
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: 12),
          child: Icon(Icons.drag_indicator),
        ),
      ),
    );
    return CallbackShortcuts(
      key: ObjectKey(input),
      bindings: {
        if (i > 0)
          const SingleActivator(LogicalKeyboardKey.arrowUp, alt: true): () =>
              reorder(i, i - 1),
        if (i + 1 < fields.length)
          const SingleActivator(LogicalKeyboardKey.arrowDown, alt: true): () =>
              reorder(i, i + 1),
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 7),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 10,
          children: [
            Row(
              spacing: 8,
              children: [
                drag,
                Expanded(child: name(input, 'Field $n name')),
                if (!compact) ...[SizedBox(width: 176, child: type), actions],
              ],
            ),
            if (compact) ...[
              type,
              Align(alignment: Alignment.centerRight, child: actions),
            ],
            if ((sqlite && input.kind == 'str') || input.unique != null)
              CheckboxListTile(
                title: Text('Unique field $n'),
                subtitle: Text(
                  sqlite && input.kind == 'str'
                      ? 'Prevent duplicate values in this collection, including empty text.'
                      : 'Use Text and SQLite or turn off this rule.',
                ),
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: input.unique != null,
                onChanged: (yes) => setState(() {
                  input.unique = yes == true ? 'exact' : null;
                  invalid = null;
                }),
              ),
            if (input.unique != null)
              CheckboxListTile(
                title: Text('Ignore case for field $n'),
                subtitle: Text(
                  input.unique == 'folded'
                      ? 'Reading and reading conflict. Spaces still count.'
                      : 'Reading and reading are distinct.',
                ),
                contentPadding: const EdgeInsetsDirectional.only(start: 20),
                controlAffinity: ListTileControlAffinity.leading,
                value: input.unique == 'folded',
                onChanged: (yes) => setState(
                  () => input.unique = yes == true ? 'folded' : 'exact',
                ),
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final texts = Theme.of(context).textTheme;
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): () =>
            Navigator.pop(context),
      },
      child: Dialog(
        insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 16),
        constraints: const BoxConstraints(maxWidth: 680, maxHeight: 760),
        child: LayoutBuilder(
          builder: (context, box) {
            final compact =
                box.maxWidth < 560 ||
                MediaQuery.textScalerOf(context).scale(16) > 20;
            final padding = compact ? 16.0 : 24.0;
            return Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Flexible(
                  child: SingleChildScrollView(
                    padding: EdgeInsets.all(padding),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      spacing: 14,
                      children: [
                        Semantics(
                          header: true,
                          child: Text(
                            'Record collection',
                            style: texts.headlineSmall,
                          ),
                        ),
                        const Text(
                          'Design a form and a list of records. Review the Python before saving.',
                        ),
                        if (compact) ...[
                          name(record, 'Record name', hint: 'Inspection'),
                          name(reader, 'Collection name', hint: 'inspections'),
                        ] else
                          Row(
                            spacing: 12,
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Expanded(
                                child: name(
                                  record,
                                  'Record name',
                                  hint: 'Inspection',
                                ),
                              ),
                              Expanded(
                                child: name(
                                  reader,
                                  'Collection name',
                                  hint: 'inspections',
                                ),
                              ),
                            ],
                          ),
                        Text('Fields', style: texts.titleMedium),
                        ReorderableListView.builder(
                          shrinkWrap: true,
                          primary: false,
                          physics: const NeverScrollableScrollPhysics(),
                          buildDefaultDragHandles: false,
                          onReorderItem: reorder,
                          itemBuilder: (_, i) => row(i, compact),
                          itemCount: fields.length,
                        ),
                        Align(
                          alignment: Alignment.centerLeft,
                          child: OutlinedButton.icon(
                            icon: const Icon(Icons.add),
                            label: const Text('Add field'),
                            onPressed: () {
                              final input = _Input('');
                              setState(() => fields.add(input));
                              focus(input);
                            },
                          ),
                        ),
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          title: const Text('Generated timestamp'),
                          subtitle: const Text(
                            'Show the time on each new record. The form never asks for it.',
                          ),
                          value: timestamp,
                          onChanged: (next) => setState(() {
                            timestamp = next == true;
                            invalid = null;
                          }),
                        ),
                        if (timestamp) name(stamp, 'Timestamp field'),
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          title: const Text('Keep records in SQLite'),
                          subtitle: Text(
                            sqlite
                                ? 'Generate a working save action and recent history. The running app uses ${path.value.endsWith('.py') ? path.value.replaceFirst(RegExp(r'\.py$'), '.sqlite3') : 'a local database'} in its working folder. No sign-in or device sync.'
                                : 'Start with a Python list and a writer to implement. Records disappear when the app closes.',
                          ),
                          value: sqlite,
                          onChanged: (next) =>
                              setState(() => sqlite = next == true),
                        ),
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          title: const Text('Python names'),
                          subtitle: path.value.isEmpty
                              ? null
                              : Text(
                                  '${path.value} · ${writer.value}(${parameter.value}) · ${reader.value}()',
                                ),
                          trailing: Icon(
                            details ? Icons.expand_less : Icons.expand_more,
                          ),
                          onTap: () => setState(() => details = !details),
                        ),
                        if (details) ...[
                          name(path, 'New Python file', hint: 'inspections.py'),
                          name(
                            writer,
                            'Create function',
                            hint: 'create_inspection',
                          ),
                          name(parameter, 'Parameter name', hint: 'inspection'),
                        ],
                      ],
                    ),
                  ),
                ),
                const Divider(height: 1),
                Padding(
                  padding: EdgeInsets.symmetric(
                    horizontal: padding,
                    vertical: 10,
                  ),
                  child: OverflowBar(
                    alignment: MainAxisAlignment.end,
                    spacing: 12,
                    overflowSpacing: 6,
                    children: [
                      TextButton(
                        onPressed: () => Navigator.pop(context),
                        child: const Text('Cancel'),
                      ),
                      FilledButton(
                        onPressed: finish,
                        child: Text(
                          widget.initial == null
                              ? 'Open canvas'
                              : 'Update canvas',
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}
