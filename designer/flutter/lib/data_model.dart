import 'package:material_ui/material_ui.dart';

import 'projection.dart';
import 'unique_preview.dart';
import 'storage_inspector.dart' show storageEffect;

class DataModel extends StatelessWidget {
  const DataModel({
    super.key,
    required this.records,
    this.groups = const [],
    this.module,
    this.onLabel,
    this.links = const [],
    this.onLink,
    required this.collections,
  });
  final List<Data> records, collections, groups, links;
  final ValueChanged<Data>? onLink;
  final String? module;
  final void Function(String, String, String)? onLabel;
  @override
  Widget build(BuildContext context) => TextButton.icon(
    icon: const Icon(Icons.account_tree_outlined),
    label: const Text('Data model'),
    onPressed: () => showDialog<void>(
      context: context,
      builder: (_) => _Records(
        records,
        collections,
        groups,
        onLabel,
        module,
        links,
        onLink,
      ),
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
    this.links,
    this.onLink,
  );
  final List<Data> records, collections, groups, links;
  final ValueChanged<Data>? onLink;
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

  Future<void> impact(Data f) {
    final name = f['name'] as String, target = f['target'] as String;
    final reference = f['relation'] == 'reference';
    final endpoints = {selected, target};
    final collections = widget.collections.where(
      (c) => endpoints.contains(c['model']),
    );
    final keys = [
      for (final group in widget.groups)
        for (final key in (group['unique'] as List).cast<Data>())
          if (key['model'] == selected &&
              (key['fields'] as List).contains(name))
            (key['fields'] as List).cast<String>(),
    ];
    final offline = collections.any((c) => c['provider'] == 'linked_replica');
    final text = Theme.of(context).textTheme;
    return showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('$selected.$name → $target'),
        scrollable: true,
        content: SizedBox(
          width: 490,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 10,
            children: [
              Text(
                'What changes with this relationship?',
                style: text.titleMedium,
              ),
              if (reference) ...[
                Text(
                  '$selected.$name holds an ID. Equal labels can identify different records.',
                ),
                if (f['label'] != null)
                  Text(
                    'After a rename, a fresh lookup uses the new $target.${f["label"]} for the same ID.',
                  ),
                if (f['archived'] != null)
                  Text(
                    'Archive flag · $target.${f["archived"]}. Check existing links separately before removing any target.',
                  ),
                if (keys.isEmpty)
                  const Text(
                    'No reverse uniqueness shown. Check whether several records can link to the same ID.',
                  ),
                for (final key in keys)
                  Text(
                    'Sync checks uniqueness of ${key.join(" + ")} for non-null values. Verify local writes separately.',
                  ),
              ] else
                Text(
                  '$selected contains ${f["relation"] == "many" ? "copies" : "a copy"} of $target. A later change to a separately stored $target does not update that saved copy.',
                ),
              if (offline && reference)
                const Text(
                  'Offline · pending records can depend on a pending parent. Resolve a rejected parent before retrying dependent changes. Never match a replacement by label.',
                ),
              const Divider(),
              Text('Collection operations to check', style: text.titleMedium),
              const Text(
                'Only direct uses detected here are shown. Check callers, permissions and deletion rules in Python.',
              ),
              for (final endpoint in endpoints) ...[
                Text(endpoint, style: text.labelLarge),
                if (!collections.any(
                  (c) =>
                      c['model'] == endpoint &&
                      (c['operations'] as List).isNotEmpty,
                ))
                  const Text('No direct use detected here.'),
                for (final c in collections.where(
                  (c) => c['model'] == endpoint,
                ))
                  for (final op in (c['operations'] as List).cast<Data>())
                    Text(
                      '${op["function"]} → .${op["method"]} · ${storageEffect(c["provider"], op)}',
                    ),
              ],
              const Divider(),
              const Text(
                'Before changing the schema, review stored IDs, existing values and pending drafts. Plan any migration and rollback separately. No records inspected or changes applied.',
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Back to model'),
          ),
        ],
      ),
    );
  }

  Widget field(Data f) {
    final name = f['name'], relation = f['relation'], target = f['target'];
    final links = widget.links
        .where(
          (choice) => choice['record'] == selected && choice['field'] == name,
        )
        .toList();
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
          if (f['unique'] case final Data rule)
            UniquePreview(
              record: selected,
              field: name,
              rule: rule,
              nullable: f['optional'] == true,
            ),
          if (records.containsKey(target) && relation != null)
            TextButton.icon(
              icon: const Icon(Icons.account_tree_outlined),
              onPressed: () => impact(f),
              label: Text('Inspect $name impact'),
            ),
          if (widget.onLink != null && links.isNotEmpty)
            _LinkOptions((record: selected, field: name), links, (choice) {
              if (!mounted ||
                  selected != choice['record'] ||
                  ModalRoute.of(context)?.isCurrent != true)
                return;
              Navigator.pop(context);
              widget.onLink!(choice);
            }),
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

typedef _LinkOrigin = ({String record, String field});

/// A gesture selects only an offered reference. Source review stays with
/// the caller, just as it does for changing an existing label.
class _LinkOptions extends StatelessWidget {
  const _LinkOptions(this.origin, this.choices, this.review);
  final _LinkOrigin origin;
  final List<Data> choices;
  final ValueChanged<Data> review;

  Widget target(
    Data choice,
    VoidCallback select, {
    bool first = false,
    Color? highlight,
  }) {
    final uses = (choice['uses'] as List?) ?? const [];
    final alias = choice['alias'];
    final archived = choice['archived'];
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        OutlinedButton(
          autofocus: first,
          style: highlight != null
              ? OutlinedButton.styleFrom(
                  side: BorderSide(color: highlight, width: 3),
                )
              : null,
          onPressed: select,
          child: Text('${choice['target']} · ${choice['label']}'),
        ),
        Text('Use $alias'),
        if (archived != null) Text('Archive flag $archived'),
        if (uses.isNotEmpty) Text('Also used by ${uses.join(', ')}'),
      ],
    );
  }

  Future<void> choose(BuildContext context) async {
    final selection = await showDialog<Data>(
      context: context,
      builder: (dialog) => AlertDialog(
        scrollable: true,
        title: Text('Link ${origin.record}.${origin.field}'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 10,
          children: [
            const Text(
              'Choose an existing reference to review the Python change. No records are read or changed.',
            ),
            for (final choice in choices)
              target(
                choice,
                () => Navigator.pop(dialog, choice),
                first: identical(choice, choices.first),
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
    if (context.mounted && selection != null) review(selection);
  }

  @override
  Widget build(BuildContext context) {
    final label = 'Link ${origin.field}';
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text('Drag to a reference or select one to review.'),
        Wrap(
          spacing: 16,
          runSpacing: 6,
          children: [
            Draggable<_LinkOrigin>(
              data: origin,
              maxSimultaneousDrags: 1,
              dragAnchorStrategy: pointerDragAnchorStrategy,
              feedback: Material(
                elevation: 4,
                child: SizedBox(
                  width: 180,
                  child: Padding(
                    padding: const EdgeInsets.all(10),
                    child: Text(
                      label,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                ),
              ),
              child: TextButton.icon(
                onPressed: () => choose(context),
                icon: const Icon(Icons.drag_indicator),
                label: Text(label),
              ),
            ),
            for (final choice in choices)
              DragTarget<_LinkOrigin>(
                onWillAcceptWithDetails: (drag) => drag.data == origin,
                onAcceptWithDetails: (_) => review(choice),
                builder: (context, hits, _) => target(
                  choice,
                  () => review(choice),
                  highlight: hits.isEmpty
                      ? null
                      : Theme.of(context).colorScheme.primary,
                ),
              ),
          ],
        ),
      ],
    );
  }
}
