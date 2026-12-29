import 'package:material_ui/material_ui.dart';

import 'projection.dart';

/// The desktop client receives literal source fragments, never markup or code.
class Publication extends StatefulWidget {
  const Publication({super.key, required this.request});
  final Request request;

  @override
  State<Publication> createState() => _PublicationState();
}

class _PublicationState extends State<Publication> {
  Data? document;
  final changes = <String, String>{};
  String path = '', heading = '', message = '';
  bool trusted = false, busy = false, hybrid = false;
  int generation = 0;

  bool get dirty => changes.isNotEmpty || path.isNotEmpty || heading.isNotEmpty;

  @override
  void initState() {
    super.initState();
    run('open');
  }

  void edit(VoidCallback change) {
    setState(() {
      change();
      trusted = false;
    });
  }

  Future<void> run(String op) async {
    if (busy || (op == 'export' && (!trusted || dirty))) return;
    final body = <String, dynamic>{
      'op': op,
      'revision': document?['revision'],
      'changes': Map.of(changes),
      'path': path,
      'heading': heading,
      'trusted': trusted,
      'mode': hybrid ? 'hybrid' : 'static',
    };
    edit(() {
      busy = true;
      message = op == 'export' ? 'Building saved website…' : 'Reading source…';
    });
    try {
      final reply = await widget.request(body);
      if (!mounted) return;
      if (reply['ok'] != true) {
        message = reply['error'] ?? 'Reopen the project and try again.';
        return;
      }
      document = reply['result'];
      message = document!['message'] ?? 'Opened without running project code.';
      changes.clear();
      path = heading = '';
      generation++;
    } catch (_) {
      message = 'Studio lost the connection. Check the files before retrying.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final rows = (document?['rows'] as List? ?? []).cast<Data>();
    Widget field(String label, String value, ValueChanged<String> update) =>
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: TextFormField(
            initialValue: value,
            enabled: !busy,
            decoration: InputDecoration(labelText: label),
            onChanged: (text) => edit(() => update(text)),
          ),
        );
    return Scaffold(
      appBar: AppBar(
        title: const Text('Hug Studio / Websites'),
        actions: [
          TextButton(
            onPressed: busy ? null : () => run('open'),
            child: const Text('Reopen'),
          ),
          FilledButton(
            onPressed: busy || !dirty ? null : () => run('save'),
            child: const Text('Save changes'),
          ),
          const SizedBox(width: 16),
        ],
      ),
      body: ListView(
        key: ValueKey(generation),
        padding: const EdgeInsets.all(24),
        children: [
          Semantics(liveRegion: true, child: SelectableText(message)),
          const SizedBox(height: 16),
          for (final row in rows)
            Card(
              semanticContainer: false,
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "${row['path']} · ${row['mode']}",
                      style: theme.titleLarge,
                    ),
                    if (row['reason'] != '') Text(row['reason']),
                    for (final item in row['fields'] ?? []) ...[
                      field(
                        item['kind'],
                        item['text'],
                        (v) => changes[item['key']] = v,
                      ),
                      Text(
                        changes[item['key']] ?? item['text'],
                        style:
                            item['kind'] == 'heading' ||
                                item['kind'].endsWith(' h1')
                            ? theme.headlineMedium
                            : theme.bodyLarge,
                      ),
                    ],
                  ],
                ),
              ),
            ),
          Text('New page', style: theme.titleLarge),
          field('Page URL', '', (v) => path = v),
          field('Page heading', '', (v) => heading = v),
          if (heading.isNotEmpty) Text(heading, style: theme.headlineMedium),
          const Divider(height: 32),
          Text('Export saved website', style: theme.titleLarge),
          const Text(
            'Preview shows literal text only. Templates, scripts and handlers stay off.',
          ),
          CheckboxListTile(
            value: hybrid,
            title: const Text('Include dynamic backend (hybrid)'),
            onChanged: busy ? null : (v) => edit(() => hybrid = v!),
          ),
          CheckboxListTile(
            value: trusted,
            title: const Text(
              'I trust this project. Export runs its Python and replaces its generated dist folder.',
            ),
            onChanged: busy || dirty || document == null
                ? null
                : (v) => setState(() => trusted = v!),
          ),
          FilledButton(
            onPressed: busy || dirty || !trusted ? null : () => run('export'),
            child: Text(
              hybrid ? 'Export hybrid website' : 'Export static website',
            ),
          ),
        ],
      ),
    );
  }
}
