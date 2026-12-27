part of 'explorer.dart';

/// A Python file and a presentation change have independent reviews.
Future<String?> _pickBinding(
  BuildContext context,
  List<String> choices, {
  Data? signature,
  required String layout,
}) async {
  String query = '';
  return showDialog<String>(
    context: context,
    builder: (context) => StatefulBuilder(
      builder: (context, change) {
        final filtered = choices
            .where((key) => key.toLowerCase().contains(query))
            .toList();
        return AlertDialog(
          title: const Text('Bind Python'),
          scrollable: true,
          content: SizedBox(
            width: 500,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 12,
              children: [
                if (signature != null)
                  Text(
                    'Replace the unbound form with a matching function, or create ${signature['name']} from your inputs. Python decides the final controls and defaults.',
                  )
                else
                  const Text(
                    'Place your sketch before the selected module’s tools. Visibility, access and behavior stay in place. Review the layout before saving.',
                  ),
                if (layout != 'inherit')
                  Text(
                    'Your layout choice (${_layouts[layout]}) will apply to the whole module after review. Choose Inherited on the canvas to keep the existing layout.',
                  ),
                if (choices.isEmpty)
                  const Text(
                    'Create a function or add ordinary Python in your editor. After implementing it, choose Bind Python again. Registered pages use the page editor.',
                  )
                else ...[
                  TextField(
                    autofocus: true,
                    decoration: const InputDecoration(
                      labelText: 'Search by file or function',
                    ),
                    onChanged: (v) =>
                        change(() => query = v.toLowerCase().trim()),
                  ),
                  if (filtered.isEmpty)
                    const Text('No matching function.')
                  else
                    SizedBox(
                      height: 240,
                      child: ListView.builder(
                        itemCount: filtered.length,
                        itemBuilder: (_, i) => ListTile(
                          title: Text(filtered[i]),
                          onTap: () => Navigator.pop(context, filtered[i]),
                        ),
                      ),
                    ),
                ],
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton.icon(
              onPressed: () => Navigator.pop(context, ''),
              icon: const Icon(Icons.add),
              label: const Text('New function'),
            ),
          ],
        );
      },
    ),
  );
}

/// Require a deliberate, one-to-one match. File selection constrains every
/// subsequent choice. A name match alone cannot approve a function.
Future<Map<String, String>?> _pickInteractions(
  BuildContext context,
  List<Data> forms,
  Map<String, String> targets,
  Map<String, Data> candidates,
  String layout,
  String? error,
) {
  final byFile = <String, List<String>>{};
  for (final item in candidates.entries) {
    (byFile[_file(item.value)] ??= []).add(item.key);
  }
  byFile.removeWhere((_, tools) => tools.length < forms.length);
  int generation = 0;
  String? warning = error;
  String? file = targets.isNotEmpty
      ? _file(candidates[targets.values.first]!)
      : byFile.length == 1
      ? byFile.keys.single
      : null;
  return showDialog<Map<String, String>>(
    context: context,
    builder: (context) => StatefulBuilder(
      builder: (context, change) {
        return AlertDialog(
          scrollable: true,
          title: const Text('Bind forms together'),
          content: SizedBox(
            width: 500,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              spacing: 14,
              children: [
                if (warning != null)
                  Semantics(
                    liveRegion: true,
                    child: Text(
                      warning!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  ),
                if (byFile.isEmpty)
                  Text(
                    'Add ${forms.length} eligible Python functions to one module in your editor, then choose Bind Python again. Each form needs its own function.',
                  )
                else ...[
                  const Text(
                    'Choose a different function for each form. Studio checks the inputs and return annotations before opening a layout draft.',
                  ),
                  if (layout != 'inherit')
                    Text(
                      'The ${_layouts[layout]} layout applies to the whole module after review.',
                    ),
                  DropdownButtonFormField<String>(
                    isExpanded: true,
                    initialValue: file,
                    decoration: const InputDecoration(
                      labelText: 'Python module',
                    ),
                    items: [
                      for (final path in byFile.keys)
                        DropdownMenuItem(value: path, child: Text(path)),
                    ],
                    onChanged: (value) => change(() {
                      warning = null;
                      file = value;
                      targets.clear();
                    }),
                  ),
                  if (file != null)
                    for (final (i, form) in forms.indexed)
                      DropdownButtonFormField<String>(
                        key: ValueKey((file, form['id'], generation)),
                        isExpanded: true,
                        initialValue: targets[form['id']],
                        decoration: InputDecoration(
                          labelText:
                              'Form ${i + 1} · ${form['signature']['name']}',
                          helperText: _items(form['signature']['fields'])
                              .map((f) => "${f['name']}: ${f['kind']}")
                              .join(', '),
                          helperMaxLines: 3,
                        ),
                        items: [
                          for (final tool in byFile[file]!)
                            if (targets.containsKey(form['id']) ||
                                !targets.containsValue(tool))
                              DropdownMenuItem(
                                value: tool,
                                child: Text(
                                  targets[form['id']] != tool &&
                                          targets.containsValue(tool)
                                      ? 'Swap with $tool'
                                      : tool,
                                ),
                              ),
                        ],
                        onChanged: (value) => change(() {
                          if (value == null) return;
                          final id = form['id'] as String;
                          final other = targets.entries
                              .where(
                                (item) => item.value == value && item.key != id,
                              )
                              .firstOrNull;
                          if (other != null) {
                            targets[other.key] = targets[id]!;
                            generation++;
                          }
                          targets[id] = value;
                          warning = null;
                        }),
                      ),
                  if (targets.isNotEmpty)
                    TextButton(
                      onPressed: () => change(() {
                        generation++;
                        warning = null;
                        targets.clear();
                      }),
                      child: const Text('Clear matches'),
                    ),
                ],
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            if (forms.length <= 16)
              TextButton.icon(
                onPressed: () => Navigator.pop(context, <String, String>{}),
                icon: const Icon(Icons.add),
                label: const Text('New Python module'),
              ),
            FilledButton(
              onPressed: targets.length == forms.length
                  ? () => Navigator.pop(context, targets)
                  : null,
              child: const Text('Preview bindings'),
            ),
          ],
        );
      },
    ),
  );
}

Future<String?> _pickRecordModule(BuildContext context, List<String> modules) {
  return showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Connect to existing module'),
      scrollable: true,
      content: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text('Choose a module to check for a matching form and list.'),
          for (final module in modules)
            TextButton(
              onPressed: () => Navigator.pop(ctx, module),
              child: Text(module),
            ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: const Text('Cancel'),
        ),
      ],
    ),
  );
}

Future<({String writer, String reader})?> _pickRecord(
  BuildContext context,
  RecordBinding binding,
) {
  final name = binding.record;
  String? writer = binding.writers.length == 1 ? binding.writers.single : null;
  String? reader = binding.readers.length == 1 ? binding.readers.single : null;
  Widget choice(
    String role,
    List<String> options,
    String? value,
    ValueChanged<String?> set,
  ) => DropdownButtonFormField<String>(
    initialValue: value,
    isExpanded: true,
    decoration: InputDecoration(labelText: role),
    items: [
      for (final id in options)
        DropdownMenuItem(value: id, child: Text(id.split(':').last)),
    ],
    onChanged: set,
  );
  return showDialog<({String writer, String reader})>(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, update) => AlertDialog(
        title: Text('Connect $name'),
        scrollable: true,
        content: SizedBox(
          width: 500,
          child: Column(
            spacing: 12,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                binding.module.scope,
                style: Theme.of(ctx).textTheme.titleMedium,
              ),
              Text('${binding.parameter}: $name · ${binding.signature}'),
              if (binding.spec['timestamp'] case final String stamp)
                Text('Output only · $stamp: datetime'),
              if (binding.writers.isEmpty || binding.readers.isEmpty) ...[
                if (binding.writers.isEmpty)
                  Text(
                    'No matching writer. Use a single required ${binding.parameter}: $name parameter with these required fields.',
                  ),
                if (binding.readers.isEmpty)
                  Text(
                    'No matching reader. Use a function with no inputs returning list[$name] with these public fields.',
                  ),
                const Text(
                  'Both tools must be visible and unplaced. Check the module or edit the collection, then try again.',
                ),
              ] else ...[
                choice(
                  'Writer',
                  binding.writers,
                  writer,
                  (v) => update(() => writer = v),
                ),
                choice(
                  'Reader',
                  binding.readers,
                  reader,
                  (v) => update(() => reader = v),
                ),
                if (writer != null && reader != null)
                  Text(binding.effect(writer!, reader!)),
                const Text(
                  'Place the sketch before the remaining tools. Keep the module’s storage, membership, access and behavior. Only presentation settings are proposed. Review them before saving.',
                ),
              ],
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          if (binding.writers.isNotEmpty && binding.readers.isNotEmpty)
            FilledButton(
              onPressed: writer == null || reader == null
                  ? null
                  : () =>
                        Navigator.pop(ctx, (writer: writer!, reader: reader!)),
              child: const Text('Use these functions'),
            ),
        ],
      ),
    ),
  );
}
