part of 'explorer.dart';

class _Connections extends StatelessWidget {
  const _Connections(
    this.model,
    this.tool,
    this.changed,
    this.linkView,
    this.visit,
    this.editRefresh,
  );
  final VisualDesign model;
  final String tool;
  final ValueChanged<_RefreshLinks>? editRefresh;
  final ValueChanged<Data?> changed;
  final ValueChanged<String> visit;
  final ValueChanged<String?> linkView;

  @override
  Widget build(BuildContext context) {
    final refresh = _RefreshLinks(model, tool);
    final result = model.results[tool];
    final source = model.resultSources[tool] as String?;
    final dependents = model.following(tool);
    final choices = model.compatibleViews(tool);
    final writers = model.writers(tool).where(model.members.contains);
    final link = model.prefills[tool];
    final columns = model.copyColumns(tool, model.design['results']?[tool]);
    final destinations = {
      for (final name in model.members)
        if ((model.tools[name]['draft_inputs'] as List? ?? []).isNotEmpty)
          name: (model.tools[name]['draft_inputs'] as List).cast<String>(),
    };
    final updates = model.members.where((r) => model.writers(r).contains(tool));
    final incoming = model.prefills.entries.where(
      (e) => e.value['target'] == tool,
    );
    String name(String id) => id.split(':').last;
    Widget jump(String id, {required bool reader}) => TextButton.icon(
      icon: Icon(reader ? Icons.table_rows_outlined : Icons.input, size: 17),
      onPressed: () => visit(id),
      label: Text('Show ${reader ? "result" : "form"} ${name(id)}'),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final collection in model.source['storage'] ?? const [])
          for (final op in collection['operations'])
            if (op['function'] == name(tool))
              Text(
                "${collection['model']} · ${storageEffect(collection['provider'], op)}",
              ),
        if (editRefresh != null && refresh.readers.isNotEmpty) ...[
          OutlinedButton.icon(
            onPressed: model.dirty ? null : () => editRefresh!(refresh),
            icon: const Icon(Icons.sync),
            label: const Text('Refresh connections'),
          ),
          if (model.dirty)
            const Text('Save or undo layout edits before changing Python.'),
        ],
        if (updates.isNotEmpty)
          Text('On success, refresh ${updates.map(name).join(', ')}.'),
        for (final reader in updates) ...[
          jump(reader, reader: true),
          Text(
            model.results[reader]['after'] == null
                ? 'Passive list snapshot · no reader call.'
                : 'Declared reader · calls ${name(reader)} after success while visible.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
        for (final edge in incoming) ...[
          TextButton.icon(
            icon: const Icon(Icons.input),
            label: Text('Edit prefill from ${name(edge.key)}'),
            onPressed: () => visit(edge.key),
          ),
          for (final pair in (edge.value['fields'] as Data).entries)
            Text('${pair.value} → ${pair.key}'),
          Text(
            'Asks before replacing the mapped inputs. Does not submit.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
        if (source != null) ...[
          Text(
            'View from ${name(source)} · all sizes and targets. This reader keeps its own data.',
          ),
          TextButton.icon(
            icon: const Icon(Icons.edit_outlined),
            label: Text('Edit view on ${name(source)}'),
            onPressed: () => visit(source),
          ),
          OutlinedButton(
            onPressed: () => linkView(null),
            child: const Text('Detach and keep appearance'),
          ),
        ],
        if (dependents.isNotEmpty) ...[
          const Text('View changes also apply to'),
          for (final target in dependents) jump(target, reader: true),
        ],
        if (choices.isNotEmpty)
          OutlinedButton.icon(
            icon: const Icon(Icons.link),
            label: const Text('Use another result view'),
            onPressed: () async {
              final target = await showDialog<String>(
                context: context,
                builder: (ctx) => AlertDialog(
                  title: Text('Choose a view for ${name(tool)}'),
                  scrollable: true,
                  content: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Follow a reader with matching fields and types. This replaces all display settings for this result, including hidden fields and target overrides. Review data visibility before saving. Each reader keeps its own actions and records.',
                      ),
                      for (final id in choices)
                        TextButton(
                          onPressed: () => Navigator.pop(ctx, id),
                          child: Text('Follow ${name(id)}'),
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
              if (context.mounted && target != null) linkView(target);
            },
          ),
        if (result?['page_size'] case final int size)
          Text(
            'Up to $size records per page. Older loads another page. A successful write returns to the newest records with the applied filters.',
          ),
        if (writers.isNotEmpty) ...[
          Text(
            '${result['after'] == null ? "Automatic" : "Declared"} refresh after ${writers.map(name).join(', ')} succeeds.',
          ),
          Text(
            result['after'] == null
                ? 'Passive list snapshot · reads the collection without calling the function.'
                : 'Declared reader · calls the reader when shown and after a linked change while visible.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
          Wrap(
            children: [
              for (final writer in writers) jump(writer, reader: false),
            ],
          ),
          if (link != null) ...[
            TextButton.icon(
              icon: const Icon(Icons.arrow_forward),
              label: Text('Prefill ${name(link['target'])}'),
              onPressed: () => visit(link['target']),
            ),
            for (final pair in (link['fields'] as Data).entries)
              Text('${pair.value} → ${pair.key}'),
            TextButton(
              onPressed: () => changed(null),
              child: const Text('Disconnect'),
            ),
          ],
          if ((source != null || dependents.isNotEmpty) &&
              (result?['copy_columns'] as List? ?? const []).isNotEmpty)
            const Text('Detach shared views before configuring prefill.')
          else if (columns.isNotEmpty && destinations.isNotEmpty)
            OutlinedButton.icon(
              icon: const Icon(Icons.input),
              label: Text(link == null ? 'Prefill a form' : 'Edit prefill'),
              onPressed: () async {
                final mapping = await showDialog<Data>(
                  context: context,
                  builder: (_) => _Mapping(destinations, columns, link),
                );
                if (mapping != null && context.mounted) changed(mapping);
              },
            )
          else if ((result['copy_columns'] as List? ?? []).isNotEmpty)
            Text(
              destinations.isEmpty
                  ? 'Include a form with public text inputs to prefill a draft.'
                  : 'To prefill a form, use Shared Selection with a visible text field and reset any width or target overrides.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
        ] else if (result?['page_size'] != null)
          const Text('Restore a linked writer before running this history.')
        else if (result?['copy_columns'] != null) ...[
          Text('No visible refresh link for ${name(tool)}.'),
          const Text(
            'The preview shows a manual form. At runtime a direct list may supply a snapshot instead.',
          ),
          if (model.writers(tool).isNotEmpty)
            const Text('Restore a linked action to refresh automatically.'),
        ],
      ],
    );
  }
}

class _Mapping extends StatefulWidget {
  const _Mapping(this.destinations, this.columns, this.link);
  final Map<String, List<String>> destinations;
  final List<String> columns;
  final Data? link;
  @override
  State<_Mapping> createState() => _MappingState();
}

class _MappingState extends State<_Mapping> {
  late String target = widget.link?['target'] ?? widget.destinations.keys.first;
  late final Data fields = {...?(widget.link?['fields'] as Data?)};

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Prefill a form'),
    scrollable: true,
    content: SizedBox(
      width: 400,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        spacing: 16,
        children: [
          const Text(
            'Choose the visible column to copy into each input. The app asks before replacing draft text. Other inputs stay unchanged. Nothing is submitted.',
          ),
          DropdownButtonFormField<String>(
            isExpanded: true,
            initialValue: target,
            decoration: const InputDecoration(labelText: 'Destination form'),
            items: [
              for (final name in widget.destinations.keys)
                DropdownMenuItem(
                  value: name,
                  child: Text(name.split(':').last),
                ),
            ],
            onChanged: (value) {
              if (value != null && value != target)
                setState(() {
                  target = value;
                  fields.clear();
                });
            },
          ),
          for (final input in widget.destinations[target]!)
            DropdownButtonFormField<String>(
              key: ValueKey('$target/$input'),
              isExpanded: true,
              initialValue: fields[input] ?? '',
              decoration: InputDecoration(labelText: input),
              items: [
                const DropdownMenuItem(value: '', child: Text('Do not copy')),
                for (final column in widget.columns)
                  DropdownMenuItem(value: column, child: Text(column)),
              ],
              onChanged: (value) => setState(() {
                if (value == null || value.isEmpty) {
                  fields.remove(input);
                } else {
                  fields[input] = value;
                }
              }),
            ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Cancel'),
      ),
      FilledButton(
        onPressed: fields.isEmpty
            ? null
            : () => Navigator.pop(context, <String, dynamic>{
                'target': target,
                'fields': fields,
              }),
        child: const Text('Apply mapping'),
      ),
    ],
  );
}

// Keep implicit snapshots separate. Only edit a declaration when all
// current writers are visible, so a hidden link cannot be dropped.
class _RefreshLinks {
  _RefreshLinks(this.model, String tool) : selected = tool.split(':').last;
  final VisualDesign model;
  final String selected;
  late final Data metadata = model.source['refresh'] ?? <String, dynamic>{};
  late final visible = model.members.toSet();
  late final writers = _strings(metadata['writers'])
      .where((name) => visible.contains('${model.scope}:$name'))
      .toSet();
  List<String> current(String reader) => _strings(metadata['current']?[reader]);
  bool paged(String reader) =>
      model.results['${model.scope}:$reader']?['page_size'] != null;
  late final readers = [
    for (final reader in _strings(metadata['readers']))
      if (visible.contains('${model.scope}:$reader') &&
          (selected == reader || writers.contains(selected)) &&
          writers.any((name) => name != reader) &&
          current(reader)
              .every((name) => name != reader && writers.contains(name)))
        reader,
  ];

  Future<({String reader, List<String> writers})?> choose(
    BuildContext context,
  ) async {
    final reader = readers.length == 1
        ? readers.single
        : await showDialog<String>(
            context: context,
            builder: (ctx) => AlertDialog(
              title: const Text('Refresh connections'),
              scrollable: true,
              content: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text('Choose the result to refresh.'),
                  for (final name in readers)
                    TextButton(
                      onPressed: () => Navigator.pop(ctx, name),
                      child: Text('Read $name'),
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
    if (reader == null || !context.mounted) return null;
    final before = current(reader).toSet();
    final after = {...before};
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, update) {
          final changed =
              after.length != before.length || !after.containsAll(before);
          final missing = paged(reader) && after.isEmpty;
          return AlertDialog(
            title: Text('Read $reader'),
            scrollable: true,
            content: SizedBox(
              width: 460,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Choose which successful actions refresh this result. The app calls the reader when shown and after each selected action succeeds while the result is visible.',
                  ),
                  Text(
                    paged(reader)
                        ? "History reads one page at a time."
                        : "A declared list reader can return up to 100 rows.",
                  ),
                  for (final name in writers)
                    if (name != reader)
                      CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text('After $name succeeds'),
                        value: after.contains(name),
                        onChanged: (enabled) => update(() {
                          if (enabled == true) {
                            after.add(name);
                          } else {
                            after.remove(name);
                          }
                        }),
                      ),
                  if (missing)
                    const Text('A paged result needs at least one action.')
                  else if (changed && after.isEmpty)
                    const Text(
                      'Remove the explicit refresh declaration. Automatic list snapshots may still update.',
                    ),
                ],
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(ctx),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: changed && !missing
                    ? () => Navigator.pop(ctx, true)
                    : null,
                child: const Text('Review Python'),
              ),
            ],
          );
        },
      ),
    );
    if (confirmed != true) return null;
    return (reader: reader, writers: after.toList());
  }
}

// Both history entry points can restore Python from a different module.
// Display the file in the reviewed change, never the currently focused file.
Future<bool> _confirmRefresh(
  BuildContext context,
  Data reply, {
  String? scope,
  String? history,
}) {
  final file = scope ?? reply['scope'];
  final details = reply['review'];
  final digest = reply['digest'];
  final diff = reply['diff'];
  if (file is! String ||
      !file.endsWith('.py') ||
      details is! List ||
      details.isEmpty ||
      !details.every((line) => line is String && line.trim().isNotEmpty) ||
      digest is! String ||
      digest.trim().isEmpty ||
      diff is! String ||
      diff.trim().isEmpty ||
      (scope == null && history != 'undo' && history != 'redo')) {
    throw const FormatException(
      'Incomplete Python review. Refresh the project and try again.',
    );
  }
  return _confirm(
    context,
    title: 'Review refresh connections',
    message: [file, ...details].join('\n\n'),
    diff: diff,
    consent: 'I reviewed the Python and reader calls.',
    accept: history == null
        ? 'Save changes'
        : history == 'undo'
        ? 'Undo Python'
        : 'Redo Python',
  );
}
