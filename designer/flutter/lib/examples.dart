import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import 'projection.dart';

/// The catalog contains only labels. Values require an explicit selection.
class Examples extends StatefulWidget {
  const Examples(this.call, this.target, this.document, {super.key});
  final Request call;
  final int target;
  final Data document;
  @override
  State<Examples> createState() => _ExamplesState();
}

class _ExamplesState extends State<Examples> {
  late Data doc = widget.document;
  Data? selected, loaded, outcome;
  bool busy = false;
  String? error, reverse;
  Data get base => {'target': widget.target, 'revision': doc['revision']};

  Future<void> guard(Future<void> Function() task) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await task();
    } on FormatException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Check the files and reopen the function before trying again.';
    } finally {
      if (mounted)
        setState(() {
          busy = false;
        });
    }
  }

  Future<bool> review(String title, String content, String action) async {
    if (!mounted) return false;
    return await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text(title),
            scrollable: true,
            content: SelectableText(content, semanticsLabel: content),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(ctx),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(ctx, true),
                child: Text(action),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> change(Data? edit) async {
    final request = <String, dynamic>{
      if (edit == null) ...{
        'op': 'exampleundo',
        'target': widget.target,
        'token': reverse,
      } else ...{
        'op': 'examplechange',
        ...base,
        'example_revision': doc['example_revision'],
        'edit': edit,
      },
    };
    final response = await widget.call(request);
    final diff = response['diff'];
    if (diff is! String || diff.isEmpty || response['digest'] is! String)
      throw const FormatException('Review unavailable. No changes saved.');
    if (!await review(
      'Review example changes',
      '${response["review"]}\n\n$diff',
      'Confirm safe and save',
    ))
      return;
    final saved = await widget.call({
      ...request,
      'digest': response['digest'],
      'acknowledged': true,
    });
    reverse = saved['reverse'];
    selected = loaded = outcome = null;
    doc = await widget.call({'op': 'open', 'target': widget.target});
  }

  Future<void> test() async {
    outcome = null;
    final req = {'op': 'exampletest', ...base, 'id': selected!['id']};
    final plan = await widget.call(req);
    if (plan['approval'] is! String || !mounted) return;
    bool disclose = false;
    final accepted = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, update) => AlertDialog(
          title: Text("Test ${doc['name']}"),
          scrollable: true,
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                "${plan['review']}\nInputs  ${jsonEncode(plan['inputs'])}\nExpected  ${jsonEncode(plan['expectation'])}",
              ),
              CheckboxListTile(
                title: const Text('Show the permitted actual result'),
                value: disclose,
                onChanged: (v) => update(() => disclose = v == true),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Trust and test once'),
            ),
          ],
        ),
      ),
    );
    if (accepted == true && mounted)
      outcome = await widget.call({
        ...req,
        'trust': true,
        'approval': plan['approval'],
        'show_result': disclose,
      });
  }

  Future<void> author({bool replace = false}) async {
    final edit = await showDialog<Data>(
      context: context,
      builder: (_) => _Author(doc, loaded, replace ? selected : null),
    );
    if (edit != null && mounted) await change(edit);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text("Examples · ${doc['name']}")),
    body: SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 12,
          children: [
            const Text(
              'Load an example to inspect its inputs and expected outcome. Loading never runs Python.',
            ),
            if (busy) const Text('Review in progress…'),
            if (error != null)
              Semantics(
                liveRegion: true,
                child: Text(
                  error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
            for (final issue in doc['example_issues'] ?? []) Text('$issue'),
            Wrap(
              spacing: 10,
              children: [
                if (doc['example_editable'] == true)
                  OutlinedButton(
                    onPressed: busy ? null : () => guard(() => author()),
                    child: Text(
                      loaded == null
                          ? 'New example'
                          : 'New regression from inputs',
                    ),
                  ),
                if (reverse != null)
                  TextButton(
                    onPressed: busy ? null : () => guard(() => change(null)),
                    child: const Text('Reverse last save'),
                  ),
              ],
            ),
            for (final item in (doc['examples'] as List? ?? []).cast<Data>())
              ListTile(
                selected: selected == item,
                title: Text(
                  item['name'] ??
                      item['case_id'] ??
                      "Example on line ${item['line']}",
                ),
                subtitle: Text("${item['source']} · ${item['expectation']}"),
                trailing: TextButton(
                  onPressed: busy
                      ? null
                      : () => guard(() async {
                          selected = loaded = outcome = null;
                          loaded = await widget.call({
                            'op': 'examplepreview',
                            ...base,
                            'id': item['id'],
                          });
                          selected = item;
                        }),
                  child: const Text('Load'),
                ),
              ),
            if (loaded != null) ...[
              Text("Inputs  ${jsonEncode(loaded!['inputs'])}"),
              Text(
                "Expected · simulated  ${jsonEncode(loaded!['expectation'])}",
              ),
              if (outcome != null)
                Semantics(
                  liveRegion: true,
                  child: Text(
                    "${outcome!['passed'] == true ? 'Passed' : 'Failed'} · Actual  ${jsonEncode(outcome!['observed'] ?? 'hidden')}",
                  ),
                ),
              Wrap(
                spacing: 10,
                children: [
                  if (selected!['expectation'] != 'input')
                    FilledButton(
                      onPressed: busy ? null : () => guard(test),
                      child: const Text('Review test'),
                    ),
                  if (selected!['source'] == 'companion') ...[
                    TextButton(
                      onPressed: busy
                          ? null
                          : () => guard(() => author(replace: true)),
                      child: const Text('Edit example'),
                    ),
                    TextButton(
                      onPressed: busy
                          ? null
                          : () => guard(
                              () => change({
                                'kind': 'remove',
                                'selection': selected!['id'],
                              }),
                            ),
                      child: const Text('Remove example'),
                    ),
                  ],
                ],
              ),
            ],
          ],
        ),
      ),
    ),
  );
}

class _Author extends StatefulWidget {
  const _Author(this.doc, this.example, this.selection);
  final Data doc;
  final Data? example, selection;
  @override
  State<_Author> createState() => _AuthorState();
}

class _AuthorState extends State<_Author> {
  String id = '';
  late String name = widget.selection?['name'] ?? '';
  late Data? expectation = widget.selection == null
      ? null
      : widget.example?['expectation'];
  late String kind = expectation?['kind'] ?? 'input';
  late String result = kind == 'returns'
      ? jsonEncode(expectation?['value'])
      : expectation?['value'] ?? '';
  late Map<String, String> inputs = {
    for (final e in (widget.example?['inputs'] as Data? ?? {}).entries)
      e.key: jsonEncode(e.value),
  };
  String? error;
  Object? scalar(String raw, {bool isReturn = false}) {
    final Object? value;
    try {
      value = jsonDecode(raw);
    } on FormatException {
      throw const FormatException(
        'Enter valid JSON. Use double quotes for text.',
      );
    }
    if (value is List || value is Map) {
      if (!isReturn) {
        throw const FormatException(
          'Studio example inputs must be strings, numbers, booleans or null.',
        );
      }
      // Only show a command with a concrete target for simple project-relative names.
      final path = widget.doc['file'];
      final name = widget.doc['name'];
      final target =
          path is String &&
              name is String &&
              RegExp(r'^([A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py$').hasMatch(path) &&
              RegExp(r'^[A-Za-z_][A-Za-z0-9_]*$').hasMatch(name)
          ? '$path:$name'
          : 'FILE.py:FUNCTION';
      throw FormatException(
        'Studio accepts only scalar returns. For an array or object, use '
        'hug example $target --ui from the project folder. '
        'Enter one JSON value per field in a new interface case. '
        'Your draft stays in this dialog.',
      );
    }
    if (value is num && (!value.isFinite || value.abs() >= 9007199254740992)) {
      throw const FormatException(
        'Keep numbers within the exact editor range.',
      );
    }
    return value;
  }

  void submit() {
    try {
      final edit = <String, dynamic>{
        if (widget.selection != null) ...{
          'kind': 'replace',
          'selection': widget.selection!['id'],
        } else ...{
          'kind': 'create',
          'id': id,
        },
        'case': <String, dynamic>{
          'name': name.trim().isEmpty ? null : name,
          'inputs': <String, dynamic>{
            for (final e in inputs.entries)
              if (e.value.trim().isNotEmpty) e.key: scalar(e.value),
          },
          'expectation': <String, dynamic>{
            'kind': kind,
            if (kind != 'input')
              'value': kind == 'returns'
                  ? scalar(result, isReturn: true)
                  : result,
          },
        },
      };
      Navigator.pop(context, edit);
    } on FormatException catch (e) {
      setState(() => error = e.message);
    }
  }

  Widget field(String label, String value, ValueChanged<String> update) =>
      TextFormField(
        key: ValueKey(label),
        initialValue: value,
        autofillHints: null,
        onChanged: update,
        decoration: InputDecoration(labelText: label),
      );

  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: Text(widget.selection == null ? 'New example' : 'Edit example'),
    content: Column(
      mainAxisSize: MainAxisSize.min,
      spacing: 10,
      children: [
        const Text(
          'Use fictional, shareable inputs only. Enter JSON values such as 10, true or "hello". Leave an optional input blank to omit it.',
        ),
        if (widget.selection == null) field('Example ID', id, (v) => id = v),
        field('Example name', name, (v) => name = v),
        for (final f in widget.doc['fields'])
          field(
            f['name'],
            inputs[f['name']] ?? '',
            (v) => inputs[f['name']] = v,
          ),
        DropdownButtonFormField<String>(
          initialValue: kind,
          decoration: const InputDecoration(labelText: 'Expected outcome'),
          items: const [
            DropdownMenuItem(value: 'input', child: Text('Inputs only')),
            DropdownMenuItem(value: 'returns', child: Text('Returns')),
            DropdownMenuItem(value: 'raises', child: Text('Raises')),
          ],
          onChanged: (v) => setState(() {
            kind = v!;
            result = '';
          }),
        ),
        if (kind != 'input')
          field(
            kind == 'returns' ? 'Expected return' : 'Exception name',
            result,
            (v) => result = v,
          ),
        if (error != null) Semantics(liveRegion: true, child: Text(error!)),
      ],
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Cancel'),
      ),
      FilledButton(onPressed: submit, child: const Text('Review example')),
    ],
  );
}
