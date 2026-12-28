import 'package:material_ui/material_ui.dart';

import 'projection.dart';
import 'storage_inspector.dart' show storageEffect;

class DataModel extends StatelessWidget {
  const DataModel({
    super.key,
    required this.records,
    this.groups = const [],
    this.module,
    this.onLabel,
    required this.collections,
  });
  final List<Data> records, collections, groups;
  final String? module;
  final void Function(String, String, String)? onLabel;
  @override
  Widget build(BuildContext context) => TextButton.icon(
    icon: const Icon(Icons.account_tree_outlined),
    label: const Text('Data model'),
    onPressed: () => showDialog<void>(
      context: context,
      builder: (_) => _Records(records, collections, groups, onLabel, module),
    ),
  );
}

class _Records extends StatefulWidget {
  const _Records(
    this.records,
    this.collections,
    this.groups,
    this.onLabel,
    this.module,
  );
  final List<Data> records, collections, groups;
  final String? module;
  final void Function(String, String, String)? onLabel;
  @override
  State<_Records> createState() => _RecordsState();
}

class _RecordsState extends State<_Records> {
  late final records = {for (final r in widget.records) r['name'] as String: r};
  late String selected = records.keys.first;
  final history = <String>[];
  String? simulated;
  void select(String name, {bool back = false}) {
    if (name == selected) return;
    setState(() {
      if (!back) history.add(selected);
      selected = name;
      simulated = null;
    });
  }

  Future<void> picker(Data field) async {
    final label = field['label'];
    final result = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Choose a sample ${field["target"]}'),
        scrollable: true,
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Two fictional records share a label. Each choice represents a different ID. No records will be loaded or changed.',
            ),
            for (final id in ['A', 'B'])
              TextButton(
                onPressed: () => Navigator.pop(context, id),
                child: Text('Sample $label · example $id'),
              ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
        ],
      ),
    );
    if (mounted && result != null)
      setState(() => simulated = 'Simulated selection · example $result');
  }

  Widget field(Data f) {
    final name = f['name'], relation = f['relation'], target = f['target'];
    final description = switch (relation) {
      'reference' => 'Linked ID · label ${f["label"] ?? "unknown"}',
      'embedded' => 'Embedded value',
      'many' => 'List of embedded values',
      _ => f['kind'] == 'opaque' ? 'Inspect type in Python' : f['kind'],
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (records.containsKey(target) && target != selected)
            TextButton.icon(
              icon: const Icon(Icons.arrow_outward),
              label: Text('$name → $target'),
              onPressed: () => select(target),
            )
          else
            Text(
              target == null ? '$name' : '$name → $target',
              style: Theme.of(context).textTheme.titleSmall,
            ),
          Text(
            [
              description,
              if (f['optional'] == true) 'nullable',
              if (f['archived'] != null) 'archive flag ${f["archived"]}',
            ].join(' · '),
          ),
          if (relation == 'reference')
            Text(
              f['optional'] == true
                  ? 'Zero or one target per record'
                  : 'One target per record',
            ),
          if (widget.onLabel != null &&
              relation == 'reference' &&
              f['label'] != null)
            for (final choice
                in (records[target]?['fields'] as List? ?? const [])
                    .cast<Data>())
              if (choice['kind'] == 'str' &&
                  choice['optional'] != true &&
                  choice['name'] != f['label'])
                TextButton(
                  onPressed: () {
                    Navigator.pop(context);
                    widget.onLabel!(selected, name, choice['name']);
                  },
                  child: Text("Review ${choice['name']} as $name label"),
                ),
          if (relation == 'reference' && f['label'] != null)
            OutlinedButton(
              onPressed: () => picker(f),
              child: Text('Preview $name picker'),
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final record = records[selected]!;
    final locations = widget.collections.where((c) => c['model'] == selected);
    final text = Theme.of(context).textTheme;
    return AlertDialog(
      title: const Text('Data model'),
      scrollable: true,
      content: SizedBox(
        width: 650,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          spacing: 8,
          children: [
            const Text(
              'Python declarations only. No data loaded. Check write rules and access in Python.',
            ),
            Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                for (final name in records.keys)
                  if (name == selected)
                    FilledButton(
                      onPressed: () => select(name),
                      child: Text(name),
                    )
                  else
                    OutlinedButton(
                      onPressed: () => select(name),
                      child: Text(name),
                    ),
              ],
            ),
            if (history.isNotEmpty)
              TextButton.icon(
                icon: const Icon(Icons.arrow_back),
                onPressed: () => select(history.removeLast(), back: true),
                label: Text('Back to ${history.last}'),
              ),
            Semantics(
              header: true,
              liveRegion: true,
              child: Text('Record · $selected', style: text.titleLarge),
            ),
            Text('${widget.module ?? "Python"} · line ${record["line"]}'),
            for (final group in widget.groups)
              if ((group['models'] as List).contains(selected)) ...[
                Text("Sync model · ${(group['models'] as List).join(' · ')}"),
                const Text(
                  'A declaration alone copies no data. Verify household membership and sharing before connecting.',
                ),
                for (final key in (group['unique'] as List).cast<Data>())
                  if (key['model'] == selected)
                    Text(
                      "Unique together on sync apply · ${(key['fields'] as List).join(' + ')}. Nulls are exempt. Local SQLite writes need separate checks.",
                    ),
              ],
            for (final c in locations) ...[
              Text(switch (c['provider']) {
                'sqlite' => 'SQLite · generated row ID and revision',
                'linked_replica' =>
                  'Linked offline copy · includes pending creations',
                'replica' => 'Offline replica · pending operations are separate from confirmed data',
                _ => 'Shared collection · verify the provider in Data and sync',
              }),
              for (final op in (c['operations'] as List).cast<Data>())
                Text('${op["function"]} · ${storageEffect(c["provider"], op)}'),
            ],
            for (final other in records.values)
              for (final f in (other['fields'] as List).cast<Data>())
                if (f['target'] == selected && other != record)
                  TextButton(
                    onPressed: () => select(other['name']),
                    child: Text('Used by ${other["name"]}.${f["name"]}'),
                  ),
            if ((record['fields'] as List).any(
              (f) => f['relation'] == 'reference',
            ))
              const Text(
                'Reverse uniqueness and access scope need verification. Check ownership, archive and deletion rules before changing links.',
              ),
            const Divider(),
            if (simulated != null)
              Semantics(liveRegion: true, child: Text(simulated!)),
            for (final f in (record['fields'] as List).cast<Data>()) field(f),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Close'),
        ),
      ],
    );
  }
}
