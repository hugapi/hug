part of 'explorer.dart';

class _WorkflowFunction extends StatefulWidget {
  const _WorkflowFunction({required this.options, required this.request});
  final ExplorerData options;
  final Future<ExplorerData> Function(ExplorerData) request;

  @override
  State<_WorkflowFunction> createState() => _WorkflowFunctionState();
}

class _WorkflowFunctionState extends State<_WorkflowFunction> {
  static const formats = {
    'raw': 'Original Python value',
    'text': 'Text',
    'image': 'Image mode, size and first pixel',
    'records': 'Rows as records',
    'columns': 'Columns as lists',
    'array': 'Array as a list',
    'items': 'First 100 items',
    'field': 'Public field',
    'hex': 'Bytes as hexadecimal',
    'utf-8': 'Decode bytes as UTF-8',
    'ascii': 'Decode bytes as ASCII',
    'float': 'Finite float · may round',
    'integer': 'Exact integer · no rounding',
  };
  final parameters = <String, String>{};
  String name = 'my_workflow';
  String filename = 'app.py';
  String field = '';
  bool example = false;
  bool requireInputs = false;
  String expected = '';
  late String result = widget.options['results'].last;
  String format = 'raw';
  bool busy = false;
  String? error;
  ExplorerData? preview;
  String? saved;

  Future<void> submit() async {
    setState(() {
      busy = true;
      error = null;
    });
    final reply = await widget.request({
      'action': 'workspace',
      'request': {
        'op': preview == null ? 'function_preview' : 'save_function',
        'revision': widget.options['revision'],
        if (widget.options['prefix'] == true) 'prefix': true,
        'name': name,
        'result': result,
        'projection': format,
        'parameters': parameters,
        if (requireInputs) 'require_inputs': true,
        if (example) 'expected_json': expected,
        if (format == 'field') 'field': field,
        if (preview != null) ...{
          'filename': filename,
          'digest': preview!['digest'],
        },
      },
    });
    if (!mounted) return;
    setState(() {
      busy = false;
      if (reply['ok'] != true) {
        error = reply['error'] ?? 'Check the outcome before trying again.';
      } else if (reply['saved'] case String file) {
        saved = file;
      } else {
        preview = reply;
      }
    });
  }

  Widget input(
    String label,
    String initial,
    ValueChanged<String> changed, {
    String? hint,
    String? id,
  }) => TextFormField(
    autofillHints: null,
    key: ValueKey(id ?? label),
    initialValue: initial,
    enabled: !busy,
    onChanged: (value) => changed(value.trim()),
    decoration: InputDecoration(
      labelText: label,
      helperText: hint,
      helperMaxLines: 3,
    ),
  );

  Widget choices(
    String label,
    String current,
    List values,
    ValueChanged<String> changed,
  ) => DropdownButtonFormField<String>(
    initialValue: current,
    isExpanded: true,
    decoration: InputDecoration(labelText: label),
    items: [
      for (final value in values)
        DropdownMenuItem<String>(
          value: value,
          child: Text(
            label == 'Return format' ? formats[value] ?? value : value,
          ),
        ),
    ],
    onChanged: busy
        ? null
        : (value) {
            if (value != null) setState(() => changed(value));
          },
  );

  @override
  Widget build(BuildContext context) {
    final inputs = widget.options['inputs'] as List;
    final dialog = AlertDialog(
      // Each step has its own scroll position, even after editing a late input.
      key: ValueKey((preview != null, saved != null)),
      insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 16),
      titlePadding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
      contentPadding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      scrollable: true,
      title: saved != null
          ? Text('Saved $saved')
          : preview == null
          ? const Text('Save as function')
          : const Focus(autofocus: true, child: Text('Review function')),
      content: SizedBox(
        width: 520,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 14,
          children: [
            if (widget.options['prefix'] == true)
              const Text('Only steps before the first failure or replay stop.'),
            if (saved != null) ...[
              const Text(
                'Created in the launch folder. Review the file before running it. Each call repeats the steps.',
              ),
              _readable(
                'hug inspect $saved:$name --types\nhug ui $saved:$name',
              ),
              for (final (label, command) in [
                ('Copy Studio command', 'hug design $saved:$name'),
                if (example)
                  (
                    'Copy test command',
                    'hug test $saved:$name --interfaces --examples all',
                  )
                else
                  ('Copy example command', 'hug example $saved:$name --ui'),
              ]) ...[
                _readable(command),
                OutlinedButton.icon(
                  onPressed: () => _copyText(context, command, command: true),
                  icon: const Icon(Icons.copy),
                  label: Text(label),
                ),
              ],
            ] else if (preview != null) ...[
              const Text(
                'Check defaults and return format. Calling the function repeats the steps shown here and may change files or other data.',
              ),
              input(
                'Python filename',
                filename,
                (v) => filename = v,
                hint: 'Create a new .py file in the launch folder.',
              ),
              DecoratedBox(
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.surfaceContainerLowest,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: _readable(
                    preview!['source'],
                    style: const TextStyle(
                      fontFamily: 'monospace',
                      height: 1.45,
                    ),
                  ),
                ),
              ),
            ] else ...[
              const Text(
                'The included steps stay in order. Nothing runs while you edit or save.',
              ),
              input('Function name', name, (v) => name = v),
              choices(
                'Return result',
                result,
                widget.options['results'],
                (v) => result = v,
              ),
              choices(
                'Return format',
                format,
                widget.options['projections'],
                (v) => format = v,
              ),
              if (format == 'field')
                input(
                  'Public field',
                  field,
                  (v) => field = v,
                  hint: 'Reading this field can run Python code.',
                ),
              if (inputs.isNotEmpty) ...[
                Text('Inputs', style: Theme.of(context).textTheme.titleMedium),
                const Text(
                  'Name a value to make it an input. Blank names keep the value in the file. Choose up to 32 of the first 100 values. For long text, select Require named inputs.',
                ),
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Require named inputs'),
                  subtitle: const Text(
                    'Omit their recorded defaults. Check fixed values and repeated inputs before sharing.',
                  ),
                  value: requireInputs,
                  onChanged: busy || example
                      ? null
                      : (value) => setState(() {
                          requireInputs = value == true;
                          error = null;
                        }),
                ),
                for (final (i, item) in inputs.indexed) ...[
                  if (item['operation'] != null &&
                      (i == 0 ||
                          inputs[i - 1]['operation'] != item['operation']))
                    Text(
                      item['operation'],
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                  input(
                    item['label'],
                    parameters[item['id']] ?? '',
                    (v) {
                      if (v.isEmpty) {
                        parameters.remove(item['id']);
                      } else {
                        parameters[item['id']] = v;
                      }
                    },
                    id: item['id'],
                    hint: "${item['type']} · ${item['default']}",
                  ),
                ],
              ],
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Add a public example'),
                subtitle: Text(
                  requireInputs
                      ? 'Add an example with new inputs after saving.'
                      : 'Check the defaults against your own expected result. Adds an import of hug.',
                ),
                value: example,
                onChanged: busy || requireInputs
                    ? null
                    : (value) => setState(() => example = value == true),
              ),
              if (example)
                input(
                  'Expected result as JSON',
                  expected,
                  (v) => expected = v,
                  hint: 'Use a number, "text", true, false or null. For lists or objects, use hug example after saving.',
                ),
            ],
            if (busy) const LinearProgressIndicator(),
          ],
        ),
      ),
      actions: [
        if (error != null)
          Semantics(
            liveRegion: true,
            child: Text(
              error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        TextButton(
          onPressed: busy ? null : () => Navigator.pop(context),
          child: Text(saved != null ? 'Done' : 'Cancel'),
        ),
        if (saved == null && preview != null)
          TextButton(
            onPressed: busy
                ? null
                : () => setState(() {
                    preview = null;
                    error = null;
                  }),
            child: const Text('Edit'),
          ),
        if (saved == null)
          FilledButton(
            onPressed: busy ? null : submit,
            child: Text(preview == null ? 'Preview function' : 'Save function'),
          ),
      ],
    );
    if (preview == null || saved != null) return dialog;
    // At large text sizes the filename can sit below the fixed action bar.
    // Keep it next to the heading so Shift+Tab restores keyboard paging.
    return FocusTraversalGroup(
      policy: WidgetOrderTraversalPolicy(),
      child: dialog,
    );
  }
}
