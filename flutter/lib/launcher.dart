part of 'explorer.dart';

/// Choices only navigate or open a static form. Project commands are inert.
typedef _Destination = ({
  String library,
  String module,
  String member,
  Map<String, String> draft,
});

class _Launcher extends StatefulWidget {
  const _Launcher({
    required this.guide,
    required this.readable,
    required this.request,
    required this.runs,
    required this.projects,
    required this.remember,
  });

  final ExplorerData guide;
  final Widget Function(String) readable;
  final Future<ExplorerData> Function(ExplorerData) request;
  final List<(String, String)> runs;
  final List<String> projects;
  final ValueChanged<String> remember;

  @override
  State<_Launcher> createState() => _LauncherState();
}

class _LauncherState extends State<_Launcher> {
  String query = '';
  bool saving = false;
  String? outcome;

  void _open(
    String library, [
    String module = '',
    String member = '',
    Map<String, String> draft = const {},
  ]) {
    Navigator.pop<_Destination>(context, (
      library: library,
      module: module,
      member: member,
      draft: draft,
    ));
  }

  Future<void> _create(ExplorerData data) async {
    setState(() => saving = true);
    final reply = await widget.request({
      'action': 'create_project',
      'review': data['review'],
    });
    if (!mounted) return;
    setState(() {
      saving = false;
      if (reply['saved'] case String file) {
        widget.remember(file.split('.').first);
        outcome =
            'Saved $file. Review it, then run hug ui $file in the launch folder.';
      } else {
        outcome = reply['error'] ?? 'Check the launch folder before retrying.';
      }
    });
  }

  Widget _projects(ExplorerData data) {
    if (data['error'] case String message) return Text(message);
    final projects = (data['projects'] as List).cast<ExplorerData>();
    final matches = projects
        .where((p) => (p['name'] as String).toLowerCase().contains(query))
        .toList();
    final recent = [
      for (final name in widget.projects)
        for (final project in projects.where((p) => p['name'] == name)) project,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ExpansionTile(
          leading: const Icon(Icons.folder_open),
          title: const Text('Current project and saved apps'),
          children: [
            widget.readable(
              'Review source and imports before running any command. '
              'Browse the launch folder with hug ui --project-browser .',
            ),
            if (data['notice'] case String notice) Text(notice),
            if (projects.isEmpty)
              const Text('No visible apps in this folder.')
            else ...[
              TextField(
                decoration: const InputDecoration(
                  labelText: 'Search current project',
                ),
                onChanged: (s) =>
                    setState(() => query = s.trim().toLowerCase()),
              ),
              if (matches.isEmpty) const Text('No matching apps.'),
              for (final item in matches.take(30))
                ExpansionTile(
                  key: ValueKey(item['name']),
                  title: Text(item['name']),
                  onExpansionChanged: (open) {
                    if (open) setState(() => widget.remember(item['name']));
                  },
                  children: [widget.readable(item['command'])],
                ),
              if (matches.length > 30)
                const Text('Showing 30 matches. Refine your search.'),
            ],
          ],
        ),
        ExpansionTile(
          leading: const Icon(Icons.history),
          title: const Text('Recent projects'),
          children: [
            if (recent.isEmpty)
              const Text('No apps reviewed or saved this session.'),
            for (final project in recent)
              ListTile(
                title: Text(project['name']),
                subtitle: widget.readable(project['command']),
              ),
          ],
        ),
        ExpansionTile(
          leading: const Icon(Icons.create_new_folder_outlined),
          title: const Text('New project'),
          children: [
            Text(
              'Create ${data["file"]} in the launch folder. Existing files are kept.',
            ),
            widget.readable(data['create']),
            if (outcome == null)
              FilledButton(
                onPressed: saving ? null : () => _create(data),
                child: const Text('Save starter'),
              )
            else
              Semantics(liveRegion: true, child: widget.readable(outcome!)),
          ],
        ),
        ExpansionTile(
          leading: const Icon(Icons.menu_book_outlined),
          title: const Text('Documentation'),
          children: [widget.readable(data['docs'])],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    insetPadding: const EdgeInsets.all(12),
    title: const Text('Launcher'),
    content: SizedBox(
      width: 500,
      height: 540,
      child: ListView(
        children: [
          ListTile(
            leading: const Icon(Icons.local_library_outlined),
            title: const Text('Python standard library'),
            onTap: () => _open('stdlib'),
          ),
          ListTile(
            leading: const Icon(Icons.inventory_2_outlined),
            title: const Text('Installed packages'),
            onTap: () => _open('packages'),
          ),
          ExpansionTile(
            leading: const Icon(Icons.history),
            title: const Text('Recent functions'),
            children: [
              if (widget.runs.isEmpty)
                const Text('No calls in this catalog yet.'),
              for (final (module, member) in widget.runs)
                ListTile(
                  title: Text('$module.$member'),
                  onTap: () => _open('', module, member),
                ),
            ],
          ),
          ExpansionTile(
            leading: const Icon(Icons.lightbulb_outline),
            title: const Text('Examples'),
            children: [
              const Text('Open an editable example without running it.'),
              for (final (module, member, draft)
                  in _LibraryExplorerState.examples)
                ListTile(
                  title: Text('$module.$member'),
                  onTap: () => _open('stdlib', module, member, draft),
                ),
            ],
          ),
          _projects(widget.guide),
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
