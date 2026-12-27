part of 'explorer.dart';

// A drag only identifies the currently selected row and type choices. The
// destination still requests fresh page facts and performs a separate review.
typedef _LibraryChoice = ({Data item, Map<String, String> types});

String _requiredText(Data data, String key) {
  final value = data[key];
  if (value is! String || value.trim().isEmpty) {
    throw const FormatException(
      'Incomplete review. Refresh and check the source.',
    );
  }
  return value;
}

String _reviewNotice(Data data) {
  _requiredText(data, 'digest');
  _requiredText(data, 'diff');
  if (_strings(data['review']).join('').trim().isEmpty) {
    throw const FormatException(
      'The change has no review. Refresh and check the source.',
    );
  }
  return _strings(data['review']).join('\n');
}

const _scalars = ['str', 'int', 'float', 'bool'];

String _fieldDetails(Data field, Data call) => [
  (field['binding'] as String).replaceAll('_', ' '),
  field['required'] == true ? 'Required' : 'Optional',
  for (final label in const {
    'type': 'Declared',
    'annotation': 'Observed',
    'inferred_type': 'Inferred',
    'stub_type': 'Type stub',
    'default': 'Default',
    'control': 'Control',
  }.entries)
    if (field[label.key] != null) '${label.value} · ${field[label.key]}',
  if (field['control'] == null && field['reason'] != null) field['reason'],
  for (final hint in _items(call['suggestions']))
    if (hint['name'] == field['name'])
      "${hint['conflict'] == true ? 'Conflicting suggestion' : 'Suggestion'} · ${hint['annotation']} (${hint['reason']})",
].join(' · ');

/// Every call to a library or its inspector needs its own explicit review.
class LibraryExplorer extends StatefulWidget {
  const LibraryExplorer({super.key, required this.request});
  final Request request;
  @override
  State<LibraryExplorer> createState() => _LibraryState();
}

class _LibraryState extends State<LibraryExplorer> {
  final search = FocusNode();
  final text = TextEditingController();
  Data? catalog, selection, observed, receipt;
  Map<String, String> types = {};
  bool busy = false, redo = false;
  String? problem, notice;
  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    text.dispose();
    search.dispose();
    super.dispose();
  }

  void select(Data? item) {
    selection = item;
    observed = null;
    problem = notice = null;
    types = {};
  }

  Future<void> work(Future<void> Function() action) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = notice = null;
    });
    try {
      await action();
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void load([String? module]) => work(() async {
    final refresh = module != null && module == catalog?['module'];
    final previous = selection;
    // Never retain an inspection across navigation, even if loading fails.
    observed = null;
    types = {};
    final view = await widget.request({
      'op': 'library',
      if (module != null) 'module': module,
    });
    if (!mounted) return;
    if (module != null && view['module'] != module) {
      throw const FormatException('Module changed. Refresh from disk.');
    }
    catalog = view;
    text.clear();
    final name = refresh ? (previous?['name']) : view['selected'];
    final current = _items(view['callables']).where((c) => c['name'] == name);
    if (current.length == 1 &&
        (!refresh ||
            (current.single['origin'] == previous?['origin'] &&
                current.single['evidence'] == previous?['evidence']))) {
      select(current.single);
    } else {
      select(null);
      if (name != null)
        problem =
            'The selection changed. Check the origin and choose a function.';
    }
  });

  Data get identity => {
    'module': catalog!['module'],
    'name': selection!['name'],
    'revision': catalog!['revision'],
  };

  void verify(Data record) {
    if (record['target'] != selection!['target'] ||
        record['origin'] != selection!['origin'] ||
        record['source'] != catalog!['kind']) {
      throw const FormatException(
        'This signature belongs to another function. Refresh from disk.',
      );
    }
  }

  void inspect() => work(() async {
    observed = null;
    types = {};
    final review = await widget.request({
      'op': 'libraryinspectreview',
      ...identity,
    });
    if (!mounted) return;
    verify(review);
    _requiredText(review, 'approval');
    _requiredText(review, 'review');
    if (!await _confirm(
          context,
          title: 'Inspect signature?',
          accept: 'Trust and inspect',
          message:
              "${review['target']} · ${review['source']}\nOrigin · ${review['origin']}\n\n${review['review']}",
          consent: 'I trust this library for one import and signature check.',
        ) ||
        !mounted)
      return;
    final result = await widget.request({
      'op': 'libraryinspect',
      'approval': review['approval'],
      'trust': true,
    });
    verify(result);
    _requiredText(result, 'inspection');
    observed = result;
  });

  void compose() => work(() async {
    final pages = await widget.request({'op': 'librarypages'});
    if (!mounted) return;
    final saved = await showDialog<Data>(
      context: context,
      barrierDismissible: false,
      builder: (_) =>
          _Binding(widget.request, _items(pages['pages']), selection!, {
            ...identity,
            'types': Map<String, String>.of(types),
            if (observed != null) 'inspection': observed!['inspection'],
          }),
    );
    if (saved != null) {
      receipt = saved;
      redo = false;
      notice =
          "Saved ${saved['file']} · ${saved['page']}. Open the Python file to edit its page.";
    }
  });

  void reverse() => work(() async {
    final last = receipt!;
    final payload = {'op': 'libraryundo', 'token': last['reverse']};
    final proposal = await widget.request(payload);
    if (!mounted) return;
    if (proposal['file'] != last['file'] || proposal['page'] != last['page']) {
      throw const FormatException(
        'The page changed. Check its source before continuing.',
      );
    }
    final verb = redo ? 'Redo' : 'Undo';
    if (!await _confirm(
          context,
          title: "$verb ${last['file']}?",
          message: _reviewNotice(proposal),
          diff: proposal['diff'],
          consent: _understood,
          accept: 'Save ${verb.toLowerCase()}',
        ) ||
        !mounted)
      return;
    receipt = await widget.request({
      ...payload,
      'digest': proposal['digest'],
      'acknowledged': true,
    });
    redo = !redo;
    notice = "$verb saved in ${last['file']}.";
  });

  bool canAdd(Data item) {
    final fields = _items((observed ?? item)['fields']);
    return !busy &&
        item == selection &&
        item['evidence'] != 'stub' &&
        fields.isNotEmpty &&
        fields.length <= 32 &&
        canRun(item);
  }

  Widget listing(Data view) {
    final rows = [
      for (final item in [
        ..._items(view['modules']),
        ..._items(view['callables']),
      ])
        if (_match(text.text, [
          item['name'],
          item['signature'],
          item['origin'],
          item['doc'],
          item['evidence'],
        ]))
          item,
    ];
    return ListView.builder(
      key: PageStorageKey(view['module']),
      itemCount: 1 + rows.length,
      itemBuilder: (context, i) {
        if (i == 0)
          return Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 10,
              children: [
                _Search(
                  text,
                  search,
                  () => setState(() {}),
                  hint: 'Search this module',
                ),
                Text(
                  "${view['kind']} · ${view['module_kind']} · ${rows.length} entries",
                ),
                const Text(
                  'Browsing reads source and type stubs without importing Python.',
                ),
                for (final warning in _strings(view['warnings']))
                  _Notice(warning),
                if (rows.isEmpty)
                  Text(
                    text.text.isEmpty
                        ? 'No public definitions found.'
                        : 'No matches. Try a different name.',
                  ),
              ],
            ),
          );
        final item = rows[i - 1];
        final function = item.containsKey('target');
        final label = item['name'] as String;
        return ListTile(
          leading: Icon(function ? Icons.functions : Icons.folder_open),
          title: Text(label),
          selected: selection == item,
          subtitle: Text(function ? item['evidence'] : item['kind']),
          trailing: !canAdd(item)
              ? const Icon(Icons.chevron_right)
              : Draggable<_LibraryChoice>(
                  data: (item: item, types: types),
                  feedback: Material(
                    elevation: 4,
                    borderRadius: BorderRadius.circular(8),
                    child: Container(
                      constraints: const BoxConstraints(maxWidth: 260),
                      padding: const EdgeInsets.all(12),
                      child: Text(label, overflow: TextOverflow.ellipsis),
                    ),
                  ),
                  child: Tooltip(
                    message: 'Drag $label to Add to page',
                    child: const SizedBox.square(
                      dimension: 44,
                      child: Icon(Icons.drag_indicator),
                    ),
                  ),
                ),
          onTap: busy
              ? null
              : () {
                  if (function) {
                    setState(() => select(item));
                  } else {
                    load(label);
                  }
                },
        );
      },
    );
  }

  bool supported(List<Data> fields) => !fields.any(
    (f) =>
        ((f['type'] ?? f['annotation']) != null &&
            !_scalars.contains(f['type'] ?? f['annotation'])) ||
        ['var_keyword', 'var_positional'].contains(f['binding']),
  );
  bool canRun(Data? item) {
    if (item == null || item['evidence'] == 'unverified' && observed == null)
      return false;
    final fields = _items((observed ?? item)['fields']);
    return supported(fields) &&
        fields.every((f) => types.containsKey(f['name']));
  }

  Widget detail(Data call, bool compact) {
    final fields = _items((observed ?? call)['fields']);
    final unknown = call['evidence'] == 'unverified' && observed == null;
    final unsupported = !supported(fields);
    final ready = canRun(call);
    final canSave = ready && canAdd(call);
    final revision = catalog!['revision'];
    return ListView(
      key: ObjectKey(call),
      padding: const EdgeInsets.fromLTRB(18, 8, 18, 24),
      children: [
        if (compact)
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              icon: const Icon(Icons.arrow_back),
              label: const Text('Back to module'),
              onPressed: busy ? null : () => setState(() => select(null)),
            ),
          ),
        Semantics(
          header: true,
          child: Text(
            call['target'],
            style: Theme.of(context).textTheme.headlineSmall,
          ),
        ),
        Text("Origin · ${call['origin']} · ${call['evidence']}"),
        const SizedBox(height: 12),
        if (call['signature'] != null)
          Text(
            call['signature'],
            style: const TextStyle(fontFamily: 'monospace'),
          ),
        if (call['stub_signature'] != null)
          Text("Type stub · ${call['stub_signature']}"),
        for (final signature in _strings(call['overloads']))
          Text('Overload · $signature'),
        if (call['doc'] != null) Text(call['doc']),
        for (final message in _strings(call['warnings'])) _Notice(message),
        if (unknown)
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton(
              onPressed: busy ? null : inspect,
              child: const Text('Inspect signature'),
            ),
          ),
        if (observed != null)
          const _Notice(
            'Observed signature. This inspection does not authorize a run or save.',
          ),
        if (unsupported)
          const _Notice(
            'Choose a function with named str, int, float or bool inputs.',
          ),
        if (fields.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Text(
              'Inputs',
              style: Theme.of(context).textTheme.titleMedium,
            ),
          ),
        for (final field in fields)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 6,
              children: [
                Text("${field['name']} · ${_fieldDetails(field, call)}"),
                if (!unsupported)
                  DropdownButtonFormField<String>(
                    key: ObjectKey(field),
                    decoration: InputDecoration(
                      labelText: "Type for ${field['name']}",
                    ),
                    initialValue: types[field['name']],
                    isExpanded: true,
                    items: [
                      for (final kind in _scalars)
                        if ((field['type'] ?? field['annotation'] ?? kind) ==
                            kind)
                          DropdownMenuItem(value: kind, child: Text(kind)),
                    ],
                    onChanged: busy
                        ? null
                        : (kind) {
                            if (kind != null)
                              setState(
                                () => types = {...types, field['name']: kind},
                              );
                          },
                  ),
              ],
            ),
          ),
        if (call['evidence'] == 'stub')
          const _Notice('A type stub alone cannot be saved to a page.'),
        if (!unknown && !unsupported && !ready)
          const Text('Choose each input type to continue.'),
        if (ready && (fields.isEmpty || fields.length > 32))
          const Text('Adding to a page needs between 1 and 32 inputs.'),
        if (!unknown && !unsupported)
          Wrap(
            spacing: 12,
            runSpacing: 6,
            children: [
              if (ready)
                LaunchActions.library(
                  call: widget.request,
                  module: catalog!['module'],
                  name: call['name'],
                  revision: revision,
                  source: catalog!['kind'],
                  origin: call['origin'],
                  types: types,
                  busy: busy,
                ),
              DragTarget<_LibraryChoice>(
                onWillAcceptWithDetails: (drag) =>
                    canSave && drag.data == (item: call, types: types),
                onAcceptWithDetails: (drag) {
                  if (canAdd(call) && drag.data == (item: call, types: types))
                    compose();
                },
                builder: (context, hits, _) => ColoredBox(
                  color: hits.isEmpty
                      ? Colors.transparent
                      : Theme.of(context).colorScheme.primaryContainer,
                  child: OutlinedButton.icon(
                    icon: const Icon(Icons.add),
                    label: const Text('Add to page'),
                    onPressed: canSave ? compose : null,
                  ),
                ),
              ),
            ],
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final view = catalog;
    return _shortcuts(
      search,
      Scaffold(
        appBar: AppBar(
          title: const Text('Library explorer'),
          actions: [
            if (!canRun(selection))
              LaunchActions.status(call: widget.request, busy: busy),
            if (receipt != null)
              IconButton(
                tooltip: redo ? 'Redo page change' : 'Undo page change',
                icon: Icon(redo ? Icons.redo : Icons.undo),
                onPressed: busy ? null : reverse,
              ),
            IconButton(
              tooltip: 'Refresh module',
              icon: const Icon(Icons.refresh),
              onPressed: busy ? null : () => load(view?['module']),
            ),
          ],
        ),
        body: SafeArea(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (busy) const Text('Checking the current selection…'),
              if (problem != null) _Notice(problem!, error: true),
              if (notice != null) _Notice(notice!),
              if (view != null) ...[
                _trail(_modules(view['module']), busy ? null : load),
                Expanded(
                  child: LayoutBuilder(
                    builder: (context, box) {
                      final active = selection;
                      if (box.maxWidth < 740)
                        return active == null
                            ? listing(view)
                            : detail(active, true);
                      return Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          SizedBox(width: 320, child: listing(view)),
                          const VerticalDivider(width: 1),
                          Expanded(
                            child: active == null
                                ? const Center(
                                    child: Text(
                                      'Select a function to inspect its inputs.',
                                    ),
                                  )
                                : detail(active, false),
                          ),
                        ],
                      );
                    },
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
      showSearch: () {
        if (!busy && search.context == null && selection != null)
          setState(() => select(null));
      },
    );
  }
}
