import 'package:material_ui/material_ui.dart';

import 'projection.dart' show Data;

/// A declared rule and fixed examples only. No live values or uniqueness query.
class UniquePreview extends StatelessWidget {
  const UniquePreview({
    super.key,
    required this.record,
    required this.field,
    required this.rule,
    required this.nullable,
  });

  final String record, field;
  final Data rule;
  final bool nullable;

  @override
  Widget build(BuildContext context) {
    final exact = rule['case_sensitive'],
        line = rule['line'],
        alias = rule['alias'];
    if (exact is! bool || line is! int || line < 1) {
      return const Text('Inspect the uniqueness rule in Python.');
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          exact ? 'hug.Unique · Exact code points' : 'hug.Unique · Ignore case',
          style: Theme.of(context).textTheme.titleSmall,
        ),
        Text(
          [
            'Python line $line',
            if (alias is String && alias.isNotEmpty) 'via $alias',
          ].join(' · '),
        ),
        OutlinedButton(
          onPressed: () => showDialog<void>(
            context: context,
            builder: (_) => _Examples(
              path: '$record.$field',
              field: field,
              exact: exact,
              nullable: nullable,
            ),
          ),
          child: const Text('Preview uniqueness'),
        ),
      ],
    );
  }
}

class _Examples extends StatefulWidget {
  const _Examples({
    required this.path,
    required this.field,
    required this.exact,
    required this.nullable,
  });
  final String path, field;
  final bool exact, nullable;
  @override
  State<_Examples> createState() => _ExamplesState();
}

class _ExamplesState extends State<_Examples> {
  String scope = 'Local collection', second = 'Reading';

  // Only this fixed pair differs by case. Python owns Unicode comparison.
  bool get collision =>
      second != 'None' && (second != 'reading' || !widget.exact);

  String get outcome {
    if (second == 'None') return 'Skipped · None reserves no key.';
    if (scope == 'Different households')
      return 'Separate households · These keys do not compete.';
    if (!collision) return 'Distinct keys · Capitalization differs.';
    if (second == 'Empty text')
      return 'Conflict · Empty text counts as a value.';
    return 'Conflict · The first record reserves this key.';
  }

  Widget choices(
    List<String> labels,
    String selected,
    ValueChanged<String> choose,
  ) => Wrap(
    spacing: 8,
    runSpacing: 4,
    children: [
      for (final label in labels)
        ChoiceChip(
          label: Text(label),
          selected: selected == label,
          onSelected: (_) => choose(label),
        ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final pair = switch (second) {
      'None' => 'None and None',
      'Empty text' => 'two empty strings',
      _ => '“Reading” and “$second”',
    };
    return AlertDialog(
      title: Text('Uniqueness · ${widget.path}'),
      scrollable: true,
      content: SizedBox(
        width: 480,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 10,
          children: [
            const Text(
              'Simulated examples only. No records inspected. Availability is checked at write time.',
            ),
            Text(
              widget.exact
                  ? 'Compare exact Unicode code points. Spaces and original spelling are preserved.'
                  : 'Compare with NFC → casefold → NFC. Spaces and original spelling are preserved.',
            ),
            Text('Compare $pair'),
            choices(
              ['Reading', 'reading', 'Empty text', if (widget.nullable) 'None'],
              second,
              (value) => setState(() => second = value),
            ),
            const Text(
              'Local keys belong to one collection. Synced keys belong to one household and collection.',
            ),
            choices(
              ['Local collection', 'Same household', 'Different households'],
              scope,
              (value) => setState(() => scope = value),
            ),
            Semantics(
              liveRegion: true,
              child: Text(
                outcome,
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ),
            const Text(
              'Archiving keeps the key reserved. A successful rename to a different key frees the old one.',
            ),
            const Text(
              'A pending change is unconfirmed. After a lost reply, sync the same outbox again. After a duplicate rejection, use the draft to create a new operation with a different value. Reconnect rejected dependents only after confirming the new ID.',
            ),
            const Text(
              'Constructing a Python record does not check the collection. Review existing data and plan any migration separately.',
            ),
            OutlinedButton.icon(
              icon: const Icon(Icons.fact_check_outlined),
              onPressed: () => showDialog<void>(
                context: context,
                builder: (_) => _MigrationReview(
                  path: widget.path,
                  field: widget.field,
                  pair: pair,
                  appliesLocally: scope == 'Local collection',
                  collision: collision,
                ),
              ),
              label: const Text('Review migration impact'),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Close preview'),
        ),
      ],
    );
  }
}

/// Uses only the two fictional values. Database planning reads real rows
/// and belongs in an explicitly trusted process outside studio.
class _MigrationReview extends StatelessWidget {
  const _MigrationReview({
    required this.path,
    required this.field,
    required this.pair,
    required this.appliesLocally,
    required this.collision,
  });
  final String path, field, pair;
  final bool appliesLocally, collision;

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text('Migration impact · $path'),
    scrollable: true,
    content: SizedBox(
      width: 480,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 12,
        children: [
          const Text(
            'Simulation only. Studio has not checked a database or applied a change.',
          ),
          if (!appliesLocally)
            const Text(
              'Changing a synchronized schema is unsupported. The local SQLite migration cannot update a shared authority or existing replicas.',
            )
          else ...[
            const Text(
              'Only adding uniqueness to one existing plain text field is supported here. Changing comparison mode needs a separate migration.',
            ),
            Text('Example · $pair'),
            Text(
              collision
                  ? 'Blocked by a duplicate. Review the original records under the previous schema. Resolve the duplicate explicitly before planning again.'
                  : 'No duplicate in this pair. Existing records still need a full check.',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const Text(
              '1. In a trusted Python session, bind the revised model to the same collection. Replace collection below with your binding. Planning reads the existing values.',
            ),
            SelectableText('collection.plan_migration(unique="$field")'),
            const Text(
              '2. Review the affected field and count. Only after separate approval, choose a fresh private backup path and apply with migrate. SQLite rechecks under the write lock and preserves IDs and revisions.',
            ),
          ],
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Back to examples'),
      ),
    ],
  );
}
