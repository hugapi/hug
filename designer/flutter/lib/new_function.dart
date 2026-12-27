import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import 'projection.dart';

/// Only the editor service generates Python and owns the save.
Future<int?> newFunction(
  BuildContext context,
  Request call, {
  bool fromSketch = false,
  Data? initial,
  ValueChanged<Data>? onSavedSignature,
}) async {
  int? saved;
  await showDialog<void>(
    context: context,
    builder: (_) => _NewFunction(
      call,
      created: (target, signature) {
        saved = target;
        onSavedSignature?.call(signature);
      },
      fromSketch: fromSketch,
      initial: initial,
    ),
  );
  return saved;
}

/// Validate a draft with the same planner as a real stub. Return only editable
/// signature data. Generating Python later requires a new review and approval.
Future<Data?> sketchSignature(
  BuildContext context,
  Request call, {
  Data? initial,
}) => showDialog<Data>(
  context: context,
  builder: (_) => _NewFunction(call, initial: initial),
);

const _types = ['str', 'int', 'float', 'bool'];
const _noResult = 'No annotation';

class _Input {
  _Input();

  // Sketches hold signatures created by this dialog. Rebuild the controls
  // without sharing mutable fields or converting numeric default strings.
  _Input.fromSignature(Data field) {
    name = field['name'];
    type = field['kind'];
    if (field['choices'] case final List options) {
      type = 'Choices';
      choices = options.join('\n');
    }
    final initial = field['initial'];
    optional = initial['kind'] == 'value';
    if (optional) {
      if (type == 'bool') {
        flag = initial['value'];
      } else {
        value = initial['value'];
      }
    }
  }

  final focus = FocusNode();
  String name = '', type = 'str', value = '', choices = '', flag = 'false';
  bool optional = false;

  Data signature() => {
    'name': name.trim(),
    'kind': type == 'Choices' ? 'str' : type,
    'nullable': false,
    if (type == 'Choices') 'choices': const LineSplitter().convert(choices),
    'initial': optional
        ? {'kind': 'value', 'value': type == 'bool' ? flag : value}
        : {'kind': 'required'},
  };
}

class _NewFunction extends StatefulWidget {
  const _NewFunction(
    this.call, {
    this.created,
    this.fromSketch = false,
    this.initial,
  });
  final Data? initial;
  bool get sketchOnly => created == null;
  final bool fromSketch;

  final Request call;
  final void Function(int, Data)? created;

  @override
  State<_NewFunction> createState() => _NewFunctionState();
}

class _NewFunctionState extends State<_NewFunction> {
  final fields = <_Input>[];
  String file = 'actions.py', name = '', result = _noResult;
  String? problem;
  Data? review;
  Data? signature;
  bool busy = false, acknowledged = false, saved = false;

  @override
  void initState() {
    super.initState();
    final initial = widget.initial;
    if (initial == null) {
      fields.add(_Input());
      return;
    }
    file = initial['path'];
    name = initial['name'];
    result = initial['result'] ?? _noResult;
    fields.addAll(
      (initial['fields'] as List).cast<Data>().map(_Input.fromSignature),
    );
  }

  @override
  void dispose() {
    for (final field in fields) {
      field.focus.dispose();
    }
    super.dispose();
  }

  void edit() {
    signature = review = null;
    acknowledged = false;
    problem = null;
  }

  Future<void> submit() async {
    if (busy || saved || (review != null && !acknowledged)) return;
    final saving = !widget.sketchOnly && review != null;
    final proposal =
        signature ??
        {
          'path': file.trim(),
          'name': name.trim(),
          if (result != _noResult) 'result': result,
          'fields': [for (final input in fields) input.signature()],
        };
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      if (widget.sketchOnly) {
        final check = await widget.call({
          'op': 'sketch_signature',
          'signature': proposal,
        });
        if (!mounted) return;
        if (check['valid'] != true) {
          throw const FormatException('Could not verify the sketched inputs.');
        }
        Navigator.pop(context, proposal);
        return;
      }
      final response = await widget.call({
        'op': 'stub',
        'mode': saving ? 'save' : 'review',
        'signature': proposal,
        if (saving) ...{'digest': review!['digest'], 'acknowledged': true},
      });
      if (!mounted) return;
      if (saving) {
        final target = response['target'] as int;
        saved = true;
        widget.created!(target, proposal);
      } else {
        final source = response['source'];
        final digest = response['digest'];
        final line = response['body_line'];
        final warnings = response['review'];
        if (source is! String ||
            source.isEmpty ||
            digest is! String ||
            digest.isEmpty ||
            line is! int ||
            line <= 0 ||
            warnings is! List ||
            warnings.isEmpty ||
            warnings.any((w) => w is! String)) {
          throw const FormatException('Could not verify the proposed Python.');
        }
        signature = proposal;
        review = response;
      }
    } catch (error) {
      if (saved) rethrow;
      if (!mounted) return;
      edit();
      problem = error is FormatException
          ? error.message
          : 'Check the project on disk before trying again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget menu(
    String label,
    String value,
    List<String> values,
    ValueChanged<String> choose,
  ) => DropdownButtonFormField<String>(
    decoration: InputDecoration(labelText: label),
    initialValue: value,
    isExpanded: true,
    items: [
      for (final item in values)
        DropdownMenuItem(value: item, child: Text(item)),
    ],
    onChanged: (next) {
      if (next != null) setState(() => choose(next));
    },
  );

  Widget input(_Input field, int index) {
    final label = 'Input $index';
    return Column(
      key: ObjectKey(field),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        const Divider(),
        Row(
          children: [
            Expanded(
              child: TextFormField(
                focusNode: field.focus,
                initialValue: field.name,
                decoration: InputDecoration(labelText: '$label name'),
                onChanged: (s) => field.name = s,
              ),
            ),
            IconButton(
              tooltip: 'Remove input $index',
              icon: const Icon(Icons.remove_circle_outline),
              onPressed: () {
                setState(() => fields.remove(field));
                field.focus.dispose();
              },
            ),
          ],
        ),
        menu('$label type', field.type, [
          ..._types,
          'Choices',
        ], (type) => field.type = type),
        if (field.type == 'Choices')
          TextFormField(
            key: const ValueKey('choices'),
            initialValue: field.choices,
            minLines: 2,
            maxLines: 4,
            decoration: InputDecoration(
              labelText: '$label choices',
              helperText: 'One distinct text value per line.',
            ),
            onChanged: (s) => field.choices = s,
          ),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: Text('Optional input $index'),
          value: field.optional,
          onChanged: (v) => setState(() => field.optional = v == true),
        ),
        if (field.optional)
          if (field.type == 'bool')
            menu('$label default', field.flag, const [
              'false',
              'true',
            ], (flag) => field.flag = flag)
          else
            TextFormField(
              key: const ValueKey('default'),
              initialValue: field.value,
              decoration: InputDecoration(
                labelText: '$label default',
                helperText: switch (field.type) {
                  'str' => 'Leave blank to use an empty string.',
                  'Choices' => 'Enter one of the values above.',
                  _ => 'Enter a number.',
                },
                helperMaxLines: 2,
              ),
              onChanged: (s) => field.value = s,
            ),
      ],
    );
  }

  List<Widget> editor() => [
    if (widget.sketchOnly)
      const Text(
        'Try inputs and a result on the canvas. No files change until you review and save Python.',
      )
    else
      const Text(
        'Create one Python file in this project. You can implement the function in your code editor after saving.',
      ),
    if (!widget.sketchOnly)
      TextFormField(
        initialValue: file,
        decoration: const InputDecoration(labelText: 'New Python file'),
        onChanged: (s) => file = s,
      ),
    TextFormField(
      autofocus: true,
      initialValue: name,
      decoration: const InputDecoration(
        labelText: 'Function name',
        hintText: 'e.g. calculate_shipping',
      ),
      onChanged: (s) => name = s,
    ),
    menu('Return type', result, const [
      _noResult,
      ..._types,
    ], (s) => result = s),
    for (final (i, field) in fields.indexed) input(field, i + 1),
    OutlinedButton.icon(
      icon: const Icon(Icons.add),
      label: const Text('Add input'),
      onPressed: () {
        final added = _Input();
        setState(() => fields.add(added));
        added.focus.requestFocus();
      },
    ),
  ];

  List<Widget> inspect() => [
    for (final line in review!['review'] as List) Text(line),
    ColoredBox(
      color: const Color(0xffedf5fc),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Semantics(
          label: review!['source'] as String,
          excludeSemantics: true,
          child: SelectableText(
            review!['source'] as String,
            autofocus: true,
            style: const TextStyle(
              fontFamily: 'monospace',
              height: 1.5,
              color: Color(0xff153b60),
            ),
          ),
        ),
      ),
    ),
    CheckboxListTile(
      contentPadding: EdgeInsets.zero,
      controlAffinity: ListTileControlAffinity.leading,
      value: acknowledged,
      onChanged: (v) => setState(() => acknowledged = v == true),
      title: const Text(
        'I reviewed the Python and will implement the function.',
      ),
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final editing = review == null;
    return PopScope(
      canPop: !busy,
      child: AlertDialog(
        key: ValueKey((editing, saved, problem)),
        scrollable: true,
        insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 18),
        title: Text(
          widget.sketchOnly
              ? 'Sketch a function'
              : saved
              ? 'Function created'
              : editing
              ? 'New function'
              : 'Review ${signature!['path']}',
        ),
        content: SizedBox(
          width: 540,
          child: AbsorbPointer(
            absorbing: busy,
            child: ExcludeFocus(
              excluding: busy,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 14,
                children: [
                  if (busy) const LinearProgressIndicator(),
                  if (problem != null)
                    Semantics(
                      liveRegion: true,
                      child: Text(
                        problem!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                  if (saved) ...[
                    Text(
                      "Open ${signature!['path']} at line ${review!['body_line']} in your code editor.",
                    ),
                    Text(
                      widget.fromSketch
                          ? 'Replace raise NotImplementedError with your Python code. Save the file, then choose Bind Python again. Your sketch stays open.'
                          : 'Replace raise NotImplementedError with your Python code. Save the file, then choose Refresh from disk.',
                    ),
                  ] else if (editing)
                    ...editor()
                  else
                    ...inspect(),
                ],
              ),
            ),
          ),
        ),
        actions: [
          if (saved)
            FilledButton(
              autofocus: true,
              onPressed: () => Navigator.pop(context),
              child: Text(widget.fromSketch ? 'Python location' : 'Open form'),
            )
          else ...[
            TextButton(
              onPressed: busy ? null : () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            if (!editing)
              TextButton(
                onPressed: busy ? null : () => setState(edit),
                child: const Text('Edit signature'),
              ),
            FilledButton(
              onPressed: busy || (!editing && !acknowledged) ? null : submit,
              child: Text(
                widget.sketchOnly
                    ? (widget.initial == null
                          ? 'Add to sketch'
                          : 'Update sketch')
                    : (editing ? 'Review Python' : 'Save function'),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
