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
  List<ExplorerData> objects = [];
  ExplorerData? result;
  String? method, error;
  bool busy = false;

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
    final reply = await widget.request({
      'action': 'workspace',
      'request': request,
    });
    if (!mounted) return;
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
        filter.clear();
        _draft('');
      }
    });
    if (reply['source'] case String source) {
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
                onPressed: () => Clipboard.setData(ClipboardData(text: source)),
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
    try {
      positional = jsonDecode(args.text);
      named = jsonDecode(kwargs.text);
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
    final action = method == null ? name : "${result!['label']}.$method";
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
              'Arguments · ${args.text}\nKeywords · ${kwargs.text}',
            ),
            for (final ref in references)
              Text("+ ${ref['label']} · ${ref['type']}"),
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
          TextButton(
            onPressed: () => Navigator.pop(context, 'previous'),
            child: const Text('Use prior approval'),
          ),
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
      'kwargs': named,
      if (label.text.trim().isNotEmpty) 'label': label.text.trim(),
      if (approval != 'previous') 'approval': approval,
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
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 14,
    children: [
      if (method == null) ...[
        Text('Call Python', style: Theme.of(context).textTheme.titleLarge),
        TextField(
          controller: target,
          decoration: InputDecoration(
            labelText: 'Module and callable',
            hintText: 'PIL.Image.new',
            suffixIcon: PopupMenuButton<String>(
              tooltip: 'Load example',
              icon: const Icon(Icons.auto_stories_outlined),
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
      if (objects.isNotEmpty)
        Wrap(
          spacing: 6,
          children: [
            for (final (index, ref) in references.indexed)
              InputChip(
                label: Text("+ ${ref['label']}"),
                onDeleted: () => setState(() => references.removeAt(index)),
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

  Widget _objects() {
    final item = result;
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(
          'Session objects · ${objects.length}',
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
              TextButton(
                onPressed: () => _forget(false),
                child: const Text('Release'),
              ),
            ],
          ),
          _preview(item['preview']),
          if ((item['members'] as List).isNotEmpty) ...[
            TextField(
              controller: filter,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search),
                labelText: 'Find a method',
              ),
            ),
            Wrap(
              spacing: 6,
              children: [
                for (final member
                    in (item['members'] as List).cast<String>().where(
                      (s) =>
                          s.toLowerCase().contains(filter.text.toLowerCase()),
                    ))
                  ActionChip(
                    label: Text(member),
                    onPressed: () =>
                        setState(() => _draft(member, member: true)),
                  ),
              ],
            ),
          ],
        ],
      ],
    );
  }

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
      if (preview['columns'] case List columns)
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
    ],
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Objects'),
      actions: [
        IconButton(
          tooltip: 'Export Python',
          onPressed: busy ? null : () => _send({'op': 'source'}),
          icon: const Icon(Icons.code),
        ),
        PopupMenuButton<String>(
          enabled: !busy,
          tooltip: 'Manage session',
          onSelected: (op) => op == 'reset' ? _forget(true) : _send({'op': op}),
          itemBuilder: (_) => const [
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
