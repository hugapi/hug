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
  late ExplorerData guide = widget.guide;
  final search = TextEditingController();
  final project = ExpansibleController();
  final searchFocus = FocusNode();
  final firstResult = FocusNode();
  ExplorerData? results;
  bool searching = false;
  ExplorerData? starter;

  @override
  void dispose() {
    search.dispose();
    project.dispose();
    searchFocus.dispose();
    firstResult.dispose();
    super.dispose();
  }

  void _focusSearch() {
    project.expand();
    // An already expanded tile schedules no new frame. FocusNode also
    // honors this request when the field first attaches after expansion.
    searchFocus.requestFocus();
  }

  Future<void> _find() async {
    final query = search.text.trim();
    if (query.isEmpty || searching) return;
    setState(() => searching = true);
    final reply = await widget.request({'action': 'launcher', 'query': query});
    if (!mounted) return;
    setState(() {
      searching = false;
      if (query == search.text.trim()) results = reply;
    });
    if (results?['matches'] case List hits when hits.isNotEmpty) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && project.isExpanded && results == reply) {
          firstResult.requestFocus();
        }
      });
    }
  }

  Future<void> _review(String module, [String name = '']) async {
    await showDialog<void>(
      context: context,
      builder: (_) => _ProjectReview(
        module: module,
        name: name,
        request: widget.request,
        review: _review,
      ),
    );
    if (mounted) setState(() => widget.remember(module.split('.').first));
  }

  Widget _function(ExplorerData item, {FocusNode? focus}) => ListTile(
    focusNode: focus,
    title: Text('${item["module"]}.${item["name"]}'),
    subtitle: Text(item['doc'] ?? 'Saved this session'),
    onTap: () => _review(item['module'], item['name']),
  );

  bool saving = false;
  String? outcome;
  final receipt = GlobalKey();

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
    if (reply['saved'] is String) {
      final refreshed = await widget.request({'action': 'launcher'});
      if (!mounted) return;
      if (refreshed['projects'] is List) guide = refreshed;
    }
    setState(() {
      saving = false;
      if (reply['saved'] case String file) {
        widget.remember(file.split('.').first);
        final saved = (guide['saved_functions'] as List?) ?? [];
        starter = saved
            .where((item) => '${item["module"]}.py' == file)
            .firstOrNull;
        outcome = starter == null
            ? 'Saved $file. Check project visibility to find it in the launcher.'
            : 'Saved $file in the launch folder.';
      } else {
        outcome = reply['error'] ?? 'Check the launch folder before retrying.';
      }
    });
    // The new recent list can move the receipt below the fold.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (receipt.currentContext case final anchor?) {
        Scrollable.ensureVisible(
          anchor,
          alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
        );
      }
    });
  }

  Widget _projects(ExplorerData data) {
    if (data['error'] case String message) return Text(message);
    final projects = (data['projects'] as List).cast<ExplorerData>();
    final query = search.text.trim().toLowerCase();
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
          controller: project,
          childrenPadding: const EdgeInsets.only(top: 10),
          leading: const Icon(Icons.folder_open),
          title: const Text('Current project and saved apps'),
          children: [
            if (data['notice'] case String notice) Text(notice),
            if (projects.isEmpty)
              const Text('No visible apps in this folder.')
            else ...[
              TextField(
                controller: search,
                focusNode: searchFocus,
                autofocus: true,
                textInputAction: TextInputAction.search,
                decoration: const InputDecoration(
                  labelText: 'Search current project',
                  hintText: 'Module or function',
                ),
                onChanged: (_) => setState(() => results = null),
                onSubmitted: (_) => _find(),
              ),
              TextButton.icon(
                icon: const Icon(Icons.search),
                onPressed: query.isEmpty || searching ? null : _find,
                label: const Text('Search all functions'),
              ),
              if (searching) const LinearProgressIndicator(),
              if (results?['error'] case String error) Text(error),
              if (results?['matches'] case List hits) ...[
                Semantics(
                  liveRegion: true,
                  child: Text(
                    hits.length == 1
                        ? '1 matching function'
                        : '${hits.length} matching functions',
                  ),
                ),
                for (final (index, hit) in hits.indexed)
                  _function(hit, focus: index == 0 ? firstResult : null),
                if (results?['truncated'] == true)
                  const Text('More matches available. Refine your search.'),
                if (results?['skipped'] != 0)
                  Text('Skipped ${results?["skipped"]} modules.'),
              ],
              if (matches.isEmpty && results == null)
                const Text(
                  'No matching modules. Search all functions with Enter.',
                ),
              for (final item in matches.take(30))
                ListTile(
                  title: Text(item['name']),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _review(item['name']),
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
                onTap: () => _review(project['name']),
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
              Column(
                key: receipt,
                children: [
                  Semantics(liveRegion: true, child: widget.readable(outcome!)),
                  if (starter case final item?)
                    TextButton(
                      onPressed: () => _review(item['module'], item['name']),
                      child: Text('Review ${item["name"]}'),
                    ),
                ],
              ),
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
  Widget build(BuildContext context) => CallbackShortcuts(
    bindings: {
      if (guide['projects'] case List items when items.isNotEmpty)
        const SingleActivator(LogicalKeyboardKey.keyF, control: true):
            _focusSearch,
    },
    child: AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      title: Row(
        children: [
          const Expanded(child: Text('Launcher')),
          if (guide['projects'] case List items when items.isNotEmpty)
            IconButton(
              autofocus: true,
              tooltip: 'Find in project (Ctrl+F)',
              icon: Icon(
                Icons.search,
                semanticLabel: kIsWeb ? null : 'Find in project',
              ),
              onPressed: _focusSearch,
            ),
        ],
      ),
      content: SizedBox(
        width: 500,
        height: 540,
        child: SingleChildScrollView(
          child: Column(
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
              if (guide['saved_functions'] case List saved
                  when saved.isNotEmpty)
                ExpansionTile(
                  leading: const Icon(Icons.bookmark_outline),
                  title: const Text('Recently saved functions'),
                  children: [for (final item in saved) _function(item)],
                )
              else
                const SizedBox.shrink(),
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
              _projects(guide),
            ],
          ),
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
}

class _ProjectReview extends StatefulWidget {
  const _ProjectReview({
    required this.module,
    required this.name,
    required this.request,
    required this.review,
  });

  final String module;
  final String name;
  final Future<ExplorerData> Function(ExplorerData) request;
  final void Function(String, [String]) review;

  @override
  State<_ProjectReview> createState() => _ProjectReviewState();
}

class _ProjectReviewState extends State<_ProjectReview> {
  ExplorerData? view;
  String? status;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load([String? copy]) async {
    if (busy) return;
    setState(() {
      busy = true;
      status = null;
    });
    final data = await widget.request({
      'action': 'launcher',
      'module': widget.module,
      'name': widget.name,
    });
    if (!mounted) return;
    if (copy != null && data['error'] == null) {
      if (data['revision'] != view?['revision']) {
        status = 'Source changed. Review the new details before copying.';
      } else {
        try {
          await Clipboard.setData(ClipboardData(text: data['commands'][copy]));
          status = 'Copied $copy command.';
        } catch (_) {
          status = 'Clipboard unavailable. Select the command to copy it.';
        }
      }
    }
    if (!mounted) return;
    setState(() {
      view = data;
      busy = false;
    });
  }

  Widget _field(ExplorerData field) {
    final details = [
      field['required'] == true ? 'Required' : 'Optional',
      if (field['type'] case String type) type,
      field['control'] ?? field['reason'],
      if (field['default'] case String value) 'Default $value',
      if (field['choices'] case List choices when choices.isNotEmpty)
        choices.join(', '),
    ];
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: InputDecorator(
        decoration: InputDecoration(
          border: const OutlineInputBorder(),
          labelText: field['name'],
        ),
        child: Text(details.join(' · ')),
      ),
    );
  }

  List<Widget> _body(ExplorerData data) {
    if (data['error'] case String error) return [Text(error)];
    final module = widget.module;
    return [
      const Text('Static preview · Nothing runs here.'),
      if (widget.name.isEmpty) ...[
        for (final child in data['modules'])
          ListTile(
            title: Text(child),
            leading: const Icon(Icons.folder_open),
            onTap: () => widget.review(child),
          ),
        for (final fn in data['functions'])
          ListTile(
            title: Text(fn['name']),
            subtitle: Text(fn['doc']),
            onTap: () => widget.review(module, fn['name']),
          ),
        if (data['modules'].isEmpty && data['functions'].isEmpty)
          const Text('No visible modules or functions.'),
      ] else ...[
        _readable('${widget.name}${data["signature"] ?? ""}'),
        if (data['doc'] != '') _readable(data['doc']),
        if (data['origin'] != '$module.${widget.name}')
          Text('From ${data["origin"]}'),
        if (data['fields'] case List fields)
          if (fields.isEmpty)
            const Text('No inputs')
          else
            for (final field in fields) _field(field),
        if (data['examples'] case List examples when examples.isNotEmpty)
          ExpansionTile(
            title: const Text('Example inputs'),
            children: [
              for (final example in examples)
                ListTile(
                  title: _readable(example['inputs']),
                  subtitle: example['name'] == null
                      ? null
                      : Text(example['name']),
                ),
            ],
          ),
      ],
      for (final warning in data['warnings']) Text(warning.toString()),
      const Divider(),
      const Text(
        'Review source and imports before opening an app. Run commands in the launch folder.',
      ),
      for (final entry in (data['commands'] as Map).entries)
        Row(
          children: [
            Expanded(child: _readable(entry.value)),
            IconButton(
              tooltip: 'Copy ${entry.key} command',
              onPressed: busy ? null : () => _load(entry.key),
              icon: Icon(
                Icons.copy,
                semanticLabel: kIsWeb ? null : 'Copy ${entry.key} command',
              ),
            ),
          ],
        ),
    ];
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    insetPadding: const EdgeInsets.all(12),
    title: Text(
      [widget.module, if (widget.name.isNotEmpty) widget.name].join('.'),
      maxLines: 2,
      overflow: TextOverflow.ellipsis,
    ),
    content: SizedBox(
      width: 500,
      height: 520,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (busy) const LinearProgressIndicator(),
          if (status != null) Semantics(liveRegion: true, child: Text(status!)),
          Expanded(
            child: ListView(children: [if (view != null) ..._body(view!)]),
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: busy ? null : () => _load(),
        child: const Text('Refresh'),
      ),
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Back'),
      ),
    ],
  );
}
