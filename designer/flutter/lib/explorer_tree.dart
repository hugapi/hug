part of 'explorer.dart';

Map<String, String> _modules(String name) {
  final parts = name.split('.');
  return {
    for (var i = 0; name.isNotEmpty && i < parts.length; i++)
      parts.take(i + 1).join('.'): parts[i],
  };
}

bool _source(Data view, Data item) =>
    item['evidence'] == 'source' &&
    item['origin'] == "${view['module']}.${item['name']}";

List<String> _authored(Data view, Data item) =>
    _source(view, item) ? _strings(item['authored_surfaces']) : const [];

String? _identity(Data view, Data item) {
  final module = view['module'] as String;
  if (module.isEmpty ||
      !_source(view, item) ||
      _authored(view, item).isNotEmpty ||
      _items(view['modules']).any((child) => child['name'] == item['origin']))
    return null;
  final suffix = switch (view['module_kind']) {
    'source' => '.py',
    'package' => '/__init__.py',
    _ => null,
  };
  return suffix == null
      ? null
      : "${module.replaceAll('.', '/')}$suffix:${item['name']}";
}

// Full discovery can change the target set, including its ordering. Never use
// a search result, row index or bare name as permission to open a function.
int? _verified(Data project, String identity) {
  final targets = _items(project['targets']).where(
    (t) =>
        _key(t) == identity &&
        t['removed'] != true &&
        _strings(t['surfaces']).isEmpty,
  );
  final forms = _items(project['adaptive']?['entries'])
      .where((e) => _key(e) == identity && e['eligible'] == true);
  if (targets.length != 1 ||
      forms.length != 1 ||
      forms.single['target'] != targets.single['target'])
    return null;
  return targets.single['target'] as int;
}

class _Tree extends StatefulWidget {
  const _Tree(this.request, this.initial, this.expanded);
  final Request request;
  final Data initial;
  final void Function(Data, String?) expanded;
  @override
  State<_Tree> createState() => _TreeState();
}

class _TreeState extends State<_Tree> {
  final search = FocusNode();
  final text = TextEditingController();
  late Data view = widget.initial;
  Data? results;
  String? problem, registration, selected;
  bool busy = false;

  @override
  void dispose() {
    text.dispose();
    search.dispose();
    super.dispose();
  }

  Future<void> load(Future<void> Function() action) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      await action();
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> expand([String? identity]) async {
    final next = await widget.request({'op': 'project'});
    if (!mounted) return;
    if (identity != null && (next['recovery'] as List?)?.isNotEmpty != true) {
      final target = _verified(next, identity);
      if (target != null) {
        Navigator.pop(context, target);
        return;
      }
    }
    widget.expanded(
      next,
      identity == null
          ? null
          : '$identity is no longer an eligible function. Check the refreshed project.',
    );
  }

  void browse(String module, {String? name}) => load(() async {
    final next = await widget.request({'op': 'project_tree', 'module': module});
    if (!mounted) return;
    if (next['deferred'] == false) {
      await expand();
      return;
    }
    if (next['module'] != module)
      throw const FormatException('The module changed. Try refreshing.');
    view = next;
    results = null;
    registration = null;
    text.clear();
    selected = null;
    if (name != null) {
      final hit = _items(view['callables']).where((c) => c['name'] == name);
      if (hit.length == 1) {
        selected = name;
        text.text = name;
      } else {
        problem = 'The search result changed. Choose a current function.';
      }
    }
  });

  void find() {
    final query = text.text.trim();
    if (query.isEmpty) return;
    load(() async {
      final response = await widget.request({
        'op': 'project_search',
        'query': query,
      });
      if (mounted && query == text.text.trim()) results = response;
    });
  }

  @override
  Widget build(BuildContext context) {
    final module = view['module'] as String;
    final enabled =
        widget.initial['project_browser'] == true &&
        view['project_browser'] == true;
    final package = !enabled || results != null
        ? null
        : switch (view['module_kind']) {
            'project' when module.isEmpty => '',
            'package' || 'namespace' => _packageName(module, '.'),
            _ => null,
          };
    final calls = _items(view['callables']);
    final allSurfaces = {for (final call in calls) ..._authored(view, call)};
    final query = text.text;
    final rows = results == null
        ? <Data>[
            if (registration == null)
              for (final child in _items(view['modules']))
                if (_match(query, [child['name']])) child,
            for (final call in calls)
              if (_registered(registration, _authored(view, call)) &&
                  _match(query, [
                    call['name'],
                    call['doc'],
                    call['origin'],
                    call['signature'],
                  ]))
                call,
          ]
        : _items(results!['matches']);
    return _shortcuts(
      search,
      Scaffold(
        appBar: AppBar(
          title: const Text('Browse source'),
          actions: [
            IconButton(
              tooltip: 'Refresh module',
              icon: const Icon(Icons.refresh),
              onPressed: busy ? null : () => browse(module),
            ),
          ],
        ),
        body: SafeArea(
          child: ListView.builder(
            key: PageStorageKey('tree-$module'),
            itemCount: 1 + rows.length,
            itemBuilder: (context, index) {
              if (index == 0)
                return Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 10,
                    children: [
                      _trail({
                        '': 'Project',
                        ..._modules(module),
                      }, busy ? null : browse),
                      const Text(
                        'Only this module is loaded. Editing scans the full project without running Python.',
                      ),
                      _Search(
                        text,
                        search,
                        () => setState(() {
                          results = null;
                          selected = null;
                        }),
                        hint: 'Filter this module',
                        enter: find,
                      ),
                      Wrap(
                        spacing: 10,
                        runSpacing: 6,
                        children: [
                          OutlinedButton.icon(
                            icon: const Icon(Icons.search),
                            label: const Text('Search project'),
                            onPressed: busy || query.trim().isEmpty
                                ? null
                                : find,
                          ),
                          FilledButton.tonalIcon(
                            icon: const Icon(Icons.edit_outlined),
                            label: const Text('Edit project'),
                            onPressed: busy ? null : () => load(() => expand()),
                          ),
                          if (package != null)
                            LaunchActions.project(
                              key: ValueKey(('picker', package)),
                              call: widget.request,
                              package: package,
                              busy: busy,
                            )
                          else if (enabled)
                            LaunchActions.status(
                              call: widget.request,
                              busy: busy,
                            ),
                        ],
                      ),
                      if (busy) const LinearProgressIndicator(),
                      if (problem != null) _Notice(problem!, error: true),
                      if (results == null) ...[
                        for (final message in _strings(view['warnings']))
                          _Notice(message),
                        if (allSurfaces.isNotEmpty)
                          _Registration(
                            allSurfaces,
                            registration,
                            (value) => setState(() => registration = value),
                          ),
                      ] else ...[
                        Text(
                          'Project matches · ${rows.length} · All registrations',
                        ),
                        if (results!['truncated'] == true)
                          const _Notice(
                            'Showing the first matches. Refine your search.',
                          ),
                        if ((results!['skipped'] ?? 0) != 0)
                          _Notice('Skipped ${results!['skipped']} files.'),
                        Align(
                          alignment: Alignment.centerLeft,
                          child: TextButton(
                            onPressed: busy
                                ? null
                                : () => setState(() => results = null),
                            child: const Text('Back to module'),
                          ),
                        ),
                      ],
                      if (rows.isEmpty)
                        const Text(
                          'No matches. Try a different name or registration.',
                        ),
                    ],
                  ),
                );
              final item = rows[index - 1];
              final name = item['name'] as String;
              if (results != null)
                return ListTile(
                  title: Text('${item['module']}.$name'),
                  subtitle: Text(
                    [
                      item['signature'],
                      item['doc'],
                    ].whereType<String>().join('\n'),
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: busy ? null : () => browse(item['module'], name: name),
                );
              if (!item.containsKey('evidence'))
                return ListTile(
                  title: Text(name),
                  leading: const Icon(Icons.folder_open),
                  subtitle: Text(item['kind']),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: busy ? null : () => browse(name),
                );
              final surfaces = _authored(view, item);
              final identity = _identity(view, item);
              final active = name == selected;
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  ListTile(
                    selected: active,
                    title: Text(name),
                    subtitle: Text(
                      [
                        item['signature'],
                        if (surfaces.isNotEmpty)
                          surfaces.join(' · ').toUpperCase(),
                      ].whereType<String>().join('\n'),
                    ),
                    trailing: Icon(
                      active ? Icons.expand_less : Icons.expand_more,
                    ),
                    onTap: busy
                        ? null
                        : () => setState(() => selected = active ? null : name),
                  ),
                  if (active)
                    Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 18,
                        vertical: 8,
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        spacing: 8,
                        children: [
                          Text("${item['origin']} · ${item['evidence']}"),
                          if (item['doc'] != null) Text(item['doc']),
                          if (identity != null)
                            FilledButton(
                              onPressed: busy
                                  ? null
                                  : () => load(() => expand(identity)),
                              child: const Text('Edit function'),
                            )
                          else
                            const Text(
                              'Read-only here. Choose Edit project to inspect the source and registrations.',
                            ),
                        ],
                      ),
                    ),
                ],
              );
            },
          ),
        ),
      ),
    );
  }
}
