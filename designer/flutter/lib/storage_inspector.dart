import 'package:material_ui/material_ui.dart';

import 'projection.dart';

/// No provider or request handle. Selection returns a local placement id.
class StorageInspector extends StatelessWidget {
  const StorageInspector({
    super.key,
    required this.collections,
    this.tools = const {},
    this.outputs = const {},
    this.onSelect,
    this.guarded = false,
  });
  final List<Data> collections;
  final Map<String, String> tools;
  final Map<String, List<String>> outputs;
  final ValueChanged<String>? onSelect;
  final bool guarded;

  @override
  Widget build(BuildContext context) => TextButton.icon(
    icon: const Icon(Icons.storage_outlined),
    label: const Text('Data and sync'),
    onPressed: () async {
      final selected = await showDialog<String>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Data and sync'),
          scrollable: true,
          content: SizedBox(
            width: 520,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 12,
              children: [
                const Text(
                  'Direct calls in this module. No records loaded. Other effects and indirect calls may exist.',
                ),
                Text(
                  guarded
                      ? 'This page declares an identity provider. Check authorization for each operation in Python.'
                      : 'Access unknown. Check who may read and write in Python.',
                ),
                for (final (i, c) in collections.indexed) ...[
                  const Divider(),
                  Text(
                    '${i + 1} · ${c["model"]}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  Text(
                    _location(c['provider']),
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                  Text(_scope(c['provider'])),
                  if ((c['operations'] as List).isEmpty)
                    const Text(
                      'No direct calls identified in supported functions.',
                    ),
                  for (final op in (c['operations'] as List).cast<Data>())
                    _operation(context, c['provider'], op),
                ],
                const Divider(),
                const Text(
                  'Verify recipients, retention, device protection and sign-out in Python. A hidden column can still be stored or transferred.',
                ),
                const _SyncPreview(),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );
      if (selected != null && context.mounted) onSelect?.call(selected);
    },
  );

  Widget _operation(BuildContext context, String provider, Data op) {
    final function = op['function'] as String;
    final id = tools[function];
    final method = op['method'];
    return ListTile(
      contentPadding: EdgeInsets.zero,
      title: Text(method == 'unknown' ? function : '$function → .$method'),
      subtitle: Text(
        [
          storageEffect(provider, op),
          if (outputs[function] case final List<String> columns)
            'Public result · ${columns.join(", ")}',
        ].join('\n'),
      ),
      trailing: id == null ? null : const Icon(Icons.arrow_forward),
      onTap: id == null ? null : () => Navigator.pop(context, id),
    );
  }
}

String storageEffect(String provider, Data op) =>
    switch ((provider, op['method'])) {
      ('linked_replica', 'snapshots' || 'get_many') =>
        'Read the local copy, including provisional creations',
      ('linked_replica' || 'replica', 'add' || 'update') =>
        'Queue locally · pending until acknowledged',
      ('replica', 'operations') => 'Read local drafts and receipts',
      ('replica', 'snapshots') => 'Read the confirmed local cache',
      ('replica', 'sync') => 'Send pending changes and pull a snapshot',
      (_, 'connect') => 'Create a server callback · verify the caller first',
      (_, 'set_members') => 'Change membership · restrict to administrators',
      (_, 'update' || 'delete') => 'Write · checks the supplied revision',
      _ => switch (op['effect']) {
        'write' => 'Write records',
        'read' => 'Read records',
        _ => 'Effect unknown · inspect Python',
      },
    };

String _location(String provider) => switch (provider) {
  'sqlite' => 'Local SQLite',
  'sync_sqlite' => 'SQLite sync authority',
  'dynamodb' => 'AWS DynamoDB sync authority',
  'linked_replica' => 'Linked SQLite replica',
  'replica' => 'Offline SQLite replica',
  _ => 'Storage unknown',
};

String _scope(String provider) => switch (provider) {
  'sqlite' => 'Records persist in the running app’s database. This declaration alone does not synchronize devices.',
  'sync_sqlite' || 'dynamodb' => 'Shared records. Verify identity and household membership on the server. Deployment and connectivity are unknown.',
  'linked_replica' => 'Local entries may be pending. Reconnection requires an explicit sync. Verify membership before sharing this group.',
  'replica' => 'A local outbox and confirmed cache for one household and user. Reconnecting alone does not send pending changes.',
  _ => 'Inspect the provider in Python.',
};

class _SyncPreview extends StatefulWidget {
  const _SyncPreview();
  @override
  State<_SyncPreview> createState() => _SyncPreviewState();
}

class _SyncPreviewState extends State<_SyncPreview> {
  String phase = 'Pending';
  @override
  Widget build(BuildContext context) => ExpansionTile(
    tilePadding: EdgeInsets.zero,
    title: const Text('Explore offline sync'),
    subtitle: const Text('Simulation only · no changes to this app'),
    children: [
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 10,
        children: [
          const Text('Fictional journal · Bench inspection · UTC'),
          Wrap(
            spacing: 6,
            children: [
              for (final state in [
                'Pending',
                'Confirmed',
                'Conflict',
                'Failed',
                'Parent rejected',
              ])
                ChoiceChip(
                  label: Text(state),
                  selected: phase == state,
                  onSelected: (_) => setState(() => phase = state),
                ),
            ],
          ),
          Semantics(
            liveRegion: true,
            child: Text(switch (phase) {
              'Pending' => 'Android · Saved locally at 09:05. No receipt yet. If a reply was lost, retry the same operation.\niPhone · Last confirmed version.',
              'Confirmed' => 'Android · Server acknowledged the change.\niPhone · Updated after pulling the shared record.',
              'Conflict' => 'Android · Correction based on an older revision. Review the latest record before making a new correction.\niPhone · Newer revision preserved.',
              'Parent rejected' => 'Android · The new activity was rejected. Keep its event draft for review. Never relink it by title.\niPhone · No related event confirmed.',
              _ => 'Android · Change rejected. Check the entry before making a new submission.\niPhone · Last confirmed version.',
            }),
          ),
          const Text('Occurred · 09:00'),
          Text(
            phase == 'Confirmed'
                ? 'Recorded by server · 09:08'
                : 'Recorded by server · unconfirmed for this change',
          ),
          Text(
            phase == 'Confirmed'
                ? 'Synchronized to iPhone · 09:10'
                : 'Synchronized to iPhone · no new version',
          ),
        ],
      ),
    ],
  );
}
