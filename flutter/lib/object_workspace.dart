part of 'explorer.dart';

/// One route per visit. Python owns the objects until release or host exit.
class _ObjectWorkspace extends StatefulWidget {
  const _ObjectWorkspace({required this.target, required this.request});
  final String target;
  final Future<ExplorerData> Function(ExplorerData) request;

  @override
  State<_ObjectWorkspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<_ObjectWorkspace> {
  static const examples = {
    'PIL.Image.new': '["RGB", [640, 480], "royalblue"]',
    'datetime.date': '[2024, 2, 29]',
    'collections.Counter': '[["red", "blue", "red"]]',
    'pathlib.PurePath': '["reports", "trial.csv"]',
    'pandas.DataFrame':
        '[[{"city":"Portland","count":3},{"city":"Salem","count":2}]]',
    'numpy.array': '[[1, 2, 3]]',
    'pint.Quantity': '[3, "meter"]',
  };
  final target = TextEditingController();
  final args = TextEditingController();
  final kwargs = TextEditingController();
  final label = TextEditingController();
  final filter = TextEditingController();
  final references = <ExplorerData>[];
  final namedObjects = <String, ExplorerData>{};
  List<ExplorerData> objects = [];
  ExplorerData? result;
  String? method, error;
  bool busy = false;
  bool expanded = false;
  int generation = 0;

  Future<void> _stop() async {
    final active = generation;
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Stop and discard all objects?'),
        scrollable: true,
        content: const Text(
          'Stopping the Python process clears history and approvals. It cannot undo changes already made.',
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Stop and discard'),
          ),
        ],
      ),
    );
    if (!mounted || confirm != true || !busy || active != generation) return;
    generation++;
    final reply = await widget.request({
      'action': 'workspace',
      'request': {'op': 'stop'},
    });
    if (!mounted) return;
    setState(() {
      busy = false;
      objects = [];
      result = null;
      _draft('');
      error = reply['ok'] == true
          ? 'Stopped. Session objects and approvals were discarded.'
          : 'Stop could not be confirmed. Check the session before continuing.';
    });
  }

  final formStart = GlobalKey();
  final previewStart = GlobalKey();

  void _reveal(GlobalKey key) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (key.currentContext case final BuildContext anchor) {
        Scrollable.ensureVisible(
          anchor,
          duration: const Duration(milliseconds: 200),
        );
      }
    });
  }

  @override
  void initState() {
    super.initState();
    _draft(widget.target);
    _send({'op': 'list'});
  }

  @override
  void dispose() {
    for (final field in [target, args, kwargs, label, filter]) {
      field.dispose();
    }
    super.dispose();
  }

  void _draft(String name, {bool member = false}) {
    references.clear();
    namedObjects.clear();
    label.clear();
    method = member ? name : null;
    if (!member) target.text = name;
    args.text = member
        ? switch (name) {
            'resize' => '[[160, 120]]',
            'convert' => '["L"]',
            'most_common' => '[3]',
            'with_suffix' => '[".json"]',
            'to' => '["centimeter"]',
            _ => '[]',
          }
        : examples[name] ?? '[]';
    kwargs.text =
        member && name == 'replace' && result?['type'] == 'datetime.date'
        ? '{"year":2028}'
        : '{}';
  }

  Future<void> _send(ExplorerData request) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    final active = ++generation;
    final reply = await widget.request({
      'action': 'workspace',
      'request': request,
    });
    if (!mounted || active != generation) return;
    setState(() {
      busy = false;
      if (reply['ok'] != true) {
        error = reply['error'] ?? 'Check the outcome before trying again.';
        return;
      }
      objects = (reply['objects'] as List).cast<ExplorerData>();
      if (reply['result'] != null ||
          {'release', 'reset'}.contains(request['op'])) {
        result = reply['result'];
        if (!request.containsKey('offset')) {
          expanded = false;
          filter.clear();
          _draft('');
        }
        if (result != null) _reveal(previewStart);
      }
    });
    if (reply['history'] case List steps) {
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Operation history'),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              if (steps.isEmpty) const Text('No operations yet.'),
              for (final step in steps)
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SelectableText(
                      "${step['callable']} → ${step['label']}",
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    Text(
                      "${step['status']} · ${step['replay'] == 'consequential' ? 'Review effects before replay' : 'Review before replay'}",
                    ),
                  ],
                ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } else if (reply['suggestions'] case List hints) {
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text('Inputs for $method'),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 10,
            children: [
              const Text(
                'Type names are hints. Check that the method accepts the chosen object by keyword.',
              ),
              if (hints.isEmpty)
                const Text(
                  'No simple type hints found. You can still append an object by position.',
                ),
              for (final hint in hints) ...[
                Text(
                  "${hint['parameter']} · ${hint['type']}",
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                if (hint['tokens'].isEmpty)
                  const Text('No matching objects in this session.'),
                for (final item in objects)
                  if (hint['tokens'].contains(item['token']))
                    TextButton(
                      onPressed: () {
                        setState(() => namedObjects[hint['parameter']] = item);
                        Navigator.pop(context);
                      },
                      child: Text(
                        "Use ${item['label']} for ${hint['parameter']}",
                      ),
                    ),
              ],
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } else if (reply['source'] case String source) {
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          scrollable: true,
          title: const Text('Python history'),
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              const Text(
                'Review inputs before sharing. Running this code can repeat writes and other effects.',
              ),
              SelectableText(source.isEmpty ? 'No operations yet.' : source),
            ],
          ),
          actions: [
            if (source.isNotEmpty)
              TextButton.icon(
                icon: const Icon(Icons.copy),
                label: const Text('Copy Python'),
                onPressed: () async {
                  try {
                    await Clipboard.setData(ClipboardData(text: source));
                    if (context.mounted) Navigator.pop(context);
                  } catch (_) {
                    if (context.mounted) {
                      await showDialog<void>(
                        context: context,
                        builder: (context) => AlertDialog(
                          content: const Text(
                            'Clipboard unavailable. Select the Python to copy it manually.',
                          ),
                          actions: [
                            TextButton(
                              onPressed: () => Navigator.pop(context),
                              child: const Text('OK'),
                            ),
                          ],
                        ),
                      );
                    }
                  }
                },
              ),
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    }
    if (reply['ok'] == true && request['op'] == 'revoke' && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Session approvals revoked.')),
      );
    }
  }

  Future<void> _run() async {
    if (busy) return;
    final name = target.text.trim();
    final dot = name.lastIndexOf('.');
    if (method == null && (dot <= 0 || dot == name.length - 1)) {
      setState(
        () => error = 'Enter a module and callable, such as PIL.Image.new.',
      );
      return;
    }
    Object? positional, named;
    late String literalArgs, literalKeywords;
    try {
      positional = jsonDecode(args.text);
      named = jsonDecode(kwargs.text);
      // Display the parsed literals that will cross the transport, including
      // any normalization of numbers by the browser.
      literalArgs = jsonEncode(positional);
      literalKeywords = jsonEncode(named);
    } on JsonUnsupportedObjectError {
      setState(() => error = 'Use finite JSON numbers.');
      return;
    } on FormatException {
      // Keep both fields for correction.
    }
    if (positional is! List || named is! Map) {
      setState(
        () => error =
            'Use a JSON list for arguments and a JSON object for keywords.',
      );
      return;
    }
    if (namedObjects.keys.any(named.containsKey)) {
      setState(
        () => error = 'A keyword has both a literal and an object. Remove one before running.',
      );
      return;
    }
    final action = method == null ? name : "${result!['label']}.$method";
    final onceOnly = method == 'save' && result?['preview']?['kind'] == 'image';
    final approval = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text('Run $action?'),
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 10,
          children: [
            const Text(
              'Only run trusted Python. Imports and calls can read or change files and use the network with your account’s access.',
            ),
            if (method != null) Text("Receiver · ${result!['type']}"),
            SelectableText(
              'Arguments · $literalArgs\nKeywords · $literalKeywords',
            ),
            for (final entry in namedObjects.entries)
              Text(
                "${entry.key} = ${entry.value['label']} · ${entry.value['type']}",
              ),
            for (final ref in references)
              Text("+ ${ref['label']} · ${ref['type']}"),
            if (onceOnly)
              const Text(
                'Saving can overwrite an existing file. Check the destination before approving this write.',
              )
            else
              const Text(
                'Session approval applies to this operation with other inputs until revoked or the session ends. Tabs using this private link share the session.',
              ),
          ],
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          if (!onceOnly)
            TextButton(
              onPressed: () => Navigator.pop(context, 'previous'),
              child: const Text('Use prior approval'),
            ),
          if (!onceOnly)
            TextButton(
              onPressed: () => Navigator.pop(context, 'session'),
              child: const Text('Approve for session'),
            ),
          FilledButton(
            onPressed: () => Navigator.pop(context, 'once'),
            child: const Text('Run once'),
          ),
        ],
      ),
    );
    if (!mounted || approval == null) return;
    await _send({
      if (method == null) ...{
        'op': 'call',
        'module': name.substring(0, dot),
        'name': name.substring(dot + 1),
      } else ...{
        'op': 'invoke',
        'token': result!['token'],
        'name': method,
      },
      'args': [
        ...positional,
        for (final ref in references) {r'$ref': ref['token']},
      ],
      'kwargs': {
        ...named,
        for (final entry in namedObjects.entries)
          entry.key: {r'$ref': entry.value['token']},
      },
      if (label.text.trim().isNotEmpty) 'label': label.text.trim(),
      if (approval != 'previous') 'approval': approval,
    });
  }

  Future<void> _attribute(ExplorerData item) async {
    String field = '';
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text("Read a field of ${item['label']}?"),
        scrollable: true,
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 14,
          children: [
            Text("Receiver · ${item['type']}"),
            const Text(
              'Python getattr can run a property and other code with your account’s access. Only approve a trusted public field.',
            ),
            TextField(
              autofocus: true,
              onChanged: (text) => field = text.trim(),
              decoration: const InputDecoration(
                labelText: 'Public field',
                hintText: 'suffix',
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, field),
            child: const Text('Read once'),
          ),
        ],
      ),
    );
    if (!mounted || name == null) return;
    if (name.isEmpty || name.startsWith('_')) {
      setState(() => error = 'Enter a public field name.');
      return;
    }
    await _send({
      'op': 'call',
      'module': 'builtins',
      'name': 'getattr',
      'approval': 'once',
      'args': [
        {r'$ref': item['token']},
        name,
      ],
      'kwargs': <String, dynamic>{},
    });
  }

  Future<void> _forget(bool all) async {
    final title = all ? 'Reset workspace' : "Release ${result!['label']}";
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('$title?'),
        scrollable: true,
        content: Text(
          all
              ? 'Forget the session’s objects and history. This cannot undo Python effects.'
              : 'Remove this reference. Other objects may still use the same value.',
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(title),
          ),
        ],
      ),
    );
    if (yes == true && mounted) {
      await _send(
        all ? {'op': 'reset'} : {'op': 'release', 'token': result!['token']},
      );
    }
  }

  Widget _form() => Column(
    key: formStart,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 14,
    children: [
      if (method == null) ...[
        Text('Call Python', style: Theme.of(context).textTheme.titleLarge),
        TextField(
          controller: target,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(
            labelText: 'Module and callable',
            hintText: 'PIL.Image.new',
            suffixIcon: PopupMenuButton<String>(
              tooltip: 'Load example',
              icon: const Icon(
                Icons.auto_stories_outlined,
                semanticLabel: kIsWeb ? null : 'Load example',
              ),
              onSelected: (name) => setState(() => _draft(name)),
              itemBuilder: (_) => [
                for (final name in examples.keys)
                  PopupMenuItem(value: name, child: Text(name)),
              ],
            ),
          ),
        ),
        if (target.text.isEmpty && result == null)
          Align(
            alignment: Alignment.centerLeft,
            child: ActionChip(
              label: const Text('Try PIL.Image.new'),
              onPressed: () => setState(() => _draft('PIL.Image.new')),
            ),
          ),
      ] else
        Row(
          children: [
            Expanded(
              child: Text(
                "${result!['label']}.$method",
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            TextButton(
              onPressed: () => setState(() => _draft('')),
              child: const Text('New call'),
            ),
          ],
        ),
      TextField(
        controller: args,
        maxLines: 4,
        minLines: 1,
        decoration: const InputDecoration(labelText: 'Arguments · JSON list'),
      ),
      if (method == 'save' && result?['preview']?['kind'] == 'image')
        const Text(
          'Enter a destination such as ["thumbnail.png"]. Saving can overwrite files in the Python process’s working directory.',
        ),
      if (objects.isNotEmpty)
        Wrap(
          spacing: 6,
          children: [
            for (final (index, ref) in references.indexed)
              InputChip(
                label: Text("+ ${ref['label']}"),
                onDeleted: () => setState(() => references.removeAt(index)),
              ),
            for (final entry in namedObjects.entries)
              InputChip(
                label: Text("${entry.key} = ${entry.value['label']}"),
                onDeleted: () => setState(() => namedObjects.remove(entry.key)),
              ),
            PopupMenuButton<ExplorerData>(
              tooltip: 'Append a live object',
              onSelected: (item) => setState(() => references.add(item)),
              itemBuilder: (_) => [
                for (final item in objects)
                  PopupMenuItem(
                    value: item,
                    child: Text("${item['label']} · ${item['type']}"),
                  ),
              ],
              child: const Chip(
                avatar: Icon(Icons.add),
                label: Text('Append object'),
              ),
            ),
            if (method != null)
              TextButton(
                onPressed: () => _send({
                  'op': 'suggestions',
                  'token': result!['token'],
                  'name': method,
                }),
                child: const Text('Find matching objects'),
              ),
          ],
        ),
      TextField(
        controller: kwargs,
        maxLines: 4,
        minLines: 1,
        decoration: const InputDecoration(labelText: 'Keywords · JSON object'),
      ),
      TextField(
        controller: label,
        decoration: const InputDecoration(labelText: 'Result name (optional)'),
      ),
      FilledButton.icon(
        onPressed: busy ? null : _run,
        icon: const Icon(Icons.play_arrow),
        label: const Text('Review and run'),
      ),
    ],
  );

  Widget _methods(List<String> members) {
    const common = [
      'resize',
      'convert',
      'crop',
      'rotate',
      'save',
      'copy',
      'paste',
      'isoformat',
      'weekday',
      'replace',
      'most_common',
      'update',
      'with_suffix',
      'head',
      'describe',
      'sort_values',
      'sum',
      'to',
    ];
    final preferred = common.where(members.contains);
    final matches = filter.text.isEmpty
        ? [...preferred, ...members.where((m) => !common.contains(m))]
        : members
              .where((s) => s.toLowerCase().contains(filter.text.toLowerCase()))
              .toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 10,
      children: [
        TextField(
          controller: filter,
          onChanged: (_) => setState(() => expanded = false),
          decoration: const InputDecoration(
            prefixIcon: Icon(Icons.search),
            labelText: 'Find a method',
          ),
        ),
        if (matches.isEmpty) const Text('No matching methods.'),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final member in matches.take(expanded ? matches.length : 8))
              OutlinedButton(
                onPressed: () {
                  setState(() => _draft(member, member: true));
                  _reveal(formStart);
                },
                child: Text(member),
              ),
            if (matches.length > 8)
              TextButton(
                onPressed: () => setState(() => expanded = !expanded),
                child: Text(
                  expanded ? 'Show fewer' : 'All ${matches.length} methods',
                ),
              ),
          ],
        ),
      ],
    );
  }

  Widget _objects() {
    final item = result;
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(
          'Session objects · ${objects.length}',
          key: previewStart,
          style: theme.textTheme.titleLarge,
        ),
        if (objects.isEmpty)
          const Text(
            'Run a call to keep its result here. Select a result to inspect it or call a method. Objects stay in the local Python process until released or closed.',
          ),
        Wrap(
          spacing: 6,
          children: [
            for (final obj in objects)
              ChoiceChip(
                label: Text(obj['label']),
                selected: obj['token'] == item?['token'],
                onSelected: (_) =>
                    _send({'op': 'inspect', 'token': obj['token']}),
              ),
          ],
        ),
        if (item != null) ...[
          Row(
            children: [
              Expanded(
                child: SelectableText(
                  "${item['label']} · ${item['type']}",
                  style: theme.textTheme.titleMedium,
                ),
              ),
              IconButton(
                tooltip: 'Read a field',
                icon: const Icon(
                  Icons.manage_search,
                  semanticLabel: kIsWeb ? null : 'Read a field',
                ),
                onPressed: () => _attribute(item),
              ),
              TextButton(
                onPressed: () => _forget(false),
                child: const Text('Release'),
              ),
            ],
          ),
          _preview(item['preview']),
          if ((item['members'] as List).isNotEmpty)
            _methods((item['members'] as List).cast<String>()),
        ],
      ],
    );
  }

  Widget _tree(ExplorerData node, String label) => ExpansionTile(
    title: Text("$label · ${node['type']} (${node['count']})"),
    childrenPadding: const EdgeInsets.only(left: 12),
    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final pair in node['items'])
        if (pair[1] case ExplorerData child)
          _tree(child, pair[0])
        else
          SelectableText("${pair[0]} · ${pair[1]}"),
      if (node['items'].length < node['count'])
        const Text('Some items are hidden or omitted.'),
    ],
  );

  Widget _preview(ExplorerData preview) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 10,
    children: [
      if (preview['png'] case String png)
        Image.memory(
          base64Decode(png),
          height: 180,
          fit: BoxFit.contain,
          semanticLabel: preview['text'],
        ),
      SelectableText(preview['text']),
      if (preview['tree'] case ExplorerData tree)
        _tree(tree, 'Inspect fields')
      else if (preview['columns'] case List columns when columns.isNotEmpty)
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: DataTable(
            columns: [
              for (final name in columns) DataColumn(label: Text(name)),
            ],
            rows: [
              for (final row in preview['rows'])
                DataRow(
                  cells: [
                    for (final value in row) DataCell(SelectableText(value)),
                  ],
                ),
            ],
          ),
        ),
      if (preview['count'] case int count when count > 20)
        Wrap(
          spacing: 8,
          children: [
            for (final delta in [-20, 20])
              if ((preview['offset'] + delta) >= 0 &&
                  (preview['offset'] + delta) < count)
                TextButton(
                  onPressed: () => _send({
                    'op': 'inspect',
                    'token': result!['token'],
                    'offset': preview['offset'] + delta,
                  }),
                  child: Text(delta < 0 ? 'Previous rows' : 'Next rows'),
                ),
          ],
        ),
    ],
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Objects'),
      actions: [
        if (kIsWeb && busy)
          TextButton(onPressed: _stop, child: const Text('Stop')),
        IconButton(
          tooltip: 'Export Python',
          onPressed: busy ? null : () => _send({'op': 'source'}),
          icon: const Icon(
            Icons.code,
            semanticLabel: kIsWeb ? null : 'Export Python',
          ),
        ),
        PopupMenuButton<String>(
          enabled: !busy,
          tooltip: 'Manage session',
          icon: const Icon(
            Icons.more_vert,
            semanticLabel: kIsWeb ? null : 'Manage session',
          ),
          onSelected: (op) => op == 'reset' ? _forget(true) : _send({'op': op}),
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'history', child: Text('Operation history')),
            PopupMenuItem(value: 'revoke', child: Text('Revoke approvals')),
            PopupMenuItem(value: 'reset', child: Text('Reset workspace')),
          ],
        ),
      ],
    ),
    body: SafeArea(
      child: Column(
        children: [
          if (busy) const LinearProgressIndicator(),
          if (error != null)
            Semantics(
              liveRegion: true,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: SelectableText(
                  error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
            ),
          Expanded(
            child: AbsorbPointer(
              absorbing: busy,
              child: LayoutBuilder(
                builder: (context, box) {
                  Widget pane(Widget child) => SingleChildScrollView(
                    primary: false,
                    padding: const EdgeInsets.all(20),
                    child: child,
                  );
                  if (box.maxWidth < 760) {
                    return pane(
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 20,
                        children: [_form(), const Divider(), _objects()],
                      ),
                    );
                  }
                  return Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      SizedBox(
                        width: box.maxWidth.clamp(760, 1100) * .43,
                        child: pane(_form()),
                      ),
                      const VerticalDivider(width: 1),
                      Expanded(child: pane(_objects())),
                    ],
                  );
                },
              ),
            ),
          ),
        ],
      ),
    ),
  );
}
