part of 'explorer.dart';

/// Show only catalog facts on the project shelf. Resolve a single module's
/// saved presentation and current membership when the user opens it.
class _Modules extends StatelessWidget {
  const _Modules(this.forms, this.canvases, this.open);
  final List<Data> forms;
  final Set<String> canvases;
  final ValueChanged<Data>? open;

  @override
  Widget build(BuildContext context) {
    final files = <String, List<Data>>{};
    for (final item in forms) {
      final file = _file(item);
      if (canvases.contains(file)) (files[file] ??= []).add(item);
    }
    if (files.isEmpty)
      return const Center(child: Text('Choose a function to preview.'));
    final entries = files.entries.toList();
    final theme = Theme.of(context);
    return ListView.builder(
      padding: const EdgeInsets.all(24),
      itemCount: entries.length + 1,
      itemBuilder: (_, index) {
        if (index == 0)
          return Padding(
            padding: const EdgeInsets.only(bottom: 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Design a module', style: theme.textTheme.headlineSmall),
                const SizedBox(height: 6),
                const Text(
                  'Open the layout to arrange tools and compare screens. Choose a function on the left for a quick preview.',
                ),
              ],
            ),
          );
        final entry = entries[index - 1];
        final file = entry.key;
        final names = entry.value.map((e) => e['name'] as String);
        return Card(
          margin: const EdgeInsets.only(bottom: 12),
          child: ListTile(
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 20,
              vertical: 10,
            ),
            leading: Icon(
              Icons.dashboard_outlined,
              color: theme.colorScheme.primary,
            ),
            title: Text(
              file,
              semanticsLabel: 'Design module $file',
              style: theme.textTheme.titleMedium,
            ),
            subtitle: Text(
              [
                ...names.take(5),
                if (names.length > 5) '+${names.length - 5} more',
              ].join('  ·  '),
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
            ),
            trailing: const Icon(Icons.chevron_right),
            onTap: open == null ? null : () => open!(entry.value.first),
          ),
        );
      },
    );
  }
}
