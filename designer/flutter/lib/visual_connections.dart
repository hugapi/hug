part of 'explorer.dart';

class _Connections extends StatelessWidget {
  const _Connections(
    this.model,
    this.tool,
    this.changed,
    this.linkView,
    this.visit,
  );
  final VisualDesign model;
  final String tool;
  final ValueChanged<Data?> changed;
  final ValueChanged<String> visit;
  final ValueChanged<String?> linkView;

  @override
  Widget build(BuildContext context) {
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
        if (updates.isNotEmpty)
          Text('On success, refresh ${updates.map(name).join(', ')}.'),
        for (final reader in updates) ...[
          jump(reader, reader: true),
          Text(
            model.results[reader]['after'] == null
                ? 'Passive list snapshot · no reader call.'
                : 'Declared reader · calls ${name(reader)} after success.',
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
                : 'Declared reader · calls the reader when the app opens and after a linked change.',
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
        ] else if (result?['copy_columns'] != null)
          const Text('Manual result. No visible linked action.'),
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
