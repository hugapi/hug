part of 'explorer.dart';

bool canDesign(Data? plan) {
  final v = plan?['visual'];
  return v?['version'] == 1 && v['editable'] == true && v['revision'] is String;
}

Future<int?> designModule(BuildContext context, Request request, Data plan) =>
    Navigator.of(context).push<int>(
      MaterialPageRoute<int>(
        builder: (_) => _Canvas(request, plan),
        fullscreenDialog: true,
      ),
    );

class _Canvas extends StatefulWidget {
  const _Canvas(this.request, this.plan);
  final Request request;
  final Data plan;
  @override
  State<_Canvas> createState() => _CanvasState();
}

class _CanvasState extends State<_Canvas> {
  late Data plan = widget.plan;
  late VisualDesign model = VisualDesign(plan['visual']);
  String? selection, problem;
  bool busy = false;
  int tab = 1, generation = 0;
  String? get id => selection?.split('/').first;

  void select(String key) {
    setState(() {
      if (key != selection) model.editing = null;
      selection = key;
      tab = 2;
    });
  }

  void insert(String kind, {Data? copy}) {
    select(model.insert(kind, after: copy?['id'] ?? id, copy: copy));
  }

  Data? sketch, retryRecord;
  bool get blank => model.source['blank'] == true;
  bool get creating => sketch != null;
  Data? get unfinished => model.source['unfinished'];

  Future<void> collection() => guard(_addRecord);
  Future<void> _addRecord() async {
    final values = await recordPlan(context, initial: retryRecord ?? sketch);
    retryRecord = values;
    if (values == null || !mounted) return;
    final response = await widget.request({
      'op': 'sketch',
      'mode': 'preview',
      ...values,
      ...model.collectionDraft(sketch, values),
      'order': [],
    });
    final next = VisualDesign(response['visual']);
    if (!mounted) return;
    setState(() {
      sketch = values;
      retryRecord = null;
      model = next..saved = '';
      generation++;
      tab = 1;
      problem = null;
    });
  }

  Future<void> implement() => guard(() async {
    final name = unfinished!['name'];
    final target = model.tools['${model.scope}:$name']?['target'];
    if (target == null)
      throw const FormatException(
        'Refresh the project to find the new function.',
      );
    final open = await widget.request({'op': 'open', 'target': target});
    if (open['name'] != name || open['revision'] == null)
      throw const FormatException(
        'Refresh from disk and check the implementation.',
      );
    if (mounted)
      await showPython(context, widget.request, {
        'target': target,
        'revision': open['revision'],
      });
  });

  Future<void> membership(bool curated) async {
    if (!curated &&
        !await _confirm(
          context,
          title: 'Return to automatic membership?',
          message: 'All eligible tools except those explicitly hidden will appear, including future additions. Review the changes before saving.',
          accept: 'Use automatic',
        ))
      return;
    if (mounted) setState(() => model.curate(curated));
  }

  void drop(String key, String? parent, int gap) {
    if (key.startsWith('new:')) {
      select(model.insert(key.substring(4), parent: parent, gap: gap));
    } else {
      setState(() {
        model.move(key, gap, parent: parent);
        selection = key;
      });
    }
  }

  void move(String key, int gap) => drop(key, null, gap);

  Future<void> leave([int? target]) async {
    if (busy) return;
    if (model.dirty &&
        !await _confirm(
          context,
          title: 'Discard canvas edits?',
          message: 'Review and save first to keep these changes.',
          accept: 'Discard edits',
        ))
      return;
    if (mounted) Navigator.of(context).pop(target);
  }

  Future<void> guard(Future<void> Function() task) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      await task();
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> reload() async {
    final catalog = await widget.request({'op': 'rescan'});
    final root = catalog['adaptive'] as Data?;
    Data? next = root;
    if (root != null && root['visual']?['scope'] != model.scope) {
      final view = await widget.request({
        'op': 'adaptive_scope',
        'scope': model.scope,
        if (root['scope_revision'] != null)
          'scope_revision': root['scope_revision'],
      });
      next = view['adaptive'];
    }
    if (!canDesign(next) || next!['visual']['scope'] != model.scope) {
      throw const FormatException(
        'The module changed. Close the canvas and check the project before editing.',
      );
    }
    final fresh = VisualDesign(next['visual']);
    if (!mounted) return;
    setState(() {
      plan = next!;
      model = fresh;
      generation++;
      if (!VisualDesign.flatten(model.visible).any((b) => b['id'] == id))
        selection = null;
    });
  }

  Future<void> refresh() => guard(() async {
    if (model.dirty &&
        !await _confirm(
          context,
          title: 'Replace draft with saved design?',
          message: 'Reloading removes your edits. Cancel to keep working.',
          accept: 'Reload from disk',
        ))
      return;
    await reload();
  });

  Future<void> review({bool history = false}) => guard(() async {
    if (blank && !history) {
      await _addRecord();
      return;
    }
    final change = creating
        ? <String, dynamic>{
            'op': 'sketch',
            'mode': 'review',
            ...sketch!,
            ...model.draft,
            'order': [],
          }
        : history
        ? <String, dynamic>{'op': 'adaptive_undo'}
        : model.proposal();
    final reply = await widget.request(change);
    final diff = reply['diff'], digest = reply['digest'];
    if (diff is! String || diff.isEmpty || digest is! String || digest.isEmpty)
      throw const FormatException('No changes to save.');
    if (!mounted) return;
    if (!await _confirm(
      context,
      title: creating
          ? 'Review Python and layout'
          : history
          ? 'Review saved changes'
          : 'Review hug.layout.toml',
      message: [
        model.scope,
        ..._strings(reply["review"]),
        if (reply['adaptive'] != null) _reason(reply['adaptive']),
        if (!creating && !history) 'Visibility changes only this interface. Python and access controls stay the same.',
      ].join('\n\n'),
      diff: diff,
      accept: history
          ? (plan['history'] == 'undo' ? 'Undo layout' : 'Redo layout')
          : 'Save changes',
    ))
      return;
    if (!mounted) return;
    final response = await widget.request({
      ...change,
      'digest': digest,
      if (creating) ...{'mode': 'save', 'acknowledged': true},
    });
    if (response['saved'] != true)
      throw const FormatException(
        'Save not confirmed. Check the file before trying again.',
      );
    if (creating) {
      sketch = null;
      model.saved = '';
    }
    if (history && (blank || unfinished != null)) {
      if (mounted) Navigator.of(context).pop();
      return;
    }
    await reload();
  });

  void step(bool redo) {
    if (busy) return;
    if ((redo ? model.future : model.past).isNotEmpty) {
      setState(() {
        model.step(redo: redo);
        generation++;
        if (!VisualDesign.flatten(model.visible).any((b) => b['id'] == id))
          selection = null;
      });
    } else if (!model.dirty && plan['history'] == (redo ? 'redo' : 'undo')) {
      review(history: true);
    }
  }

  Widget action(String label, IconData icon, VoidCallback? onTap) => Semantics(
    label: label,
    button: true,
    enabled: onTap != null,
    excludeSemantics: true,
    onTap: onTap,
    child: Tooltip(
      message: label,
      child: IconButton(onPressed: onTap, icon: Icon(icon)),
    ),
  );
  Widget toolbar() => Material(
    color: Colors.white,
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: Wrap(
        spacing: 6,
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              action('Close canvas', Icons.arrow_back, () => leave()),
              Image.asset(
                'logo.png',
                width: 32,
                height: 32,
                excludeFromSemantics: true,
              ),
              const SizedBox(width: 8),
              const Text.rich(
                TextSpan(
                  text: 'hug ',
                  style: TextStyle(
                    fontSize: 21,
                    fontWeight: FontWeight.bold,
                    color: Color(0xff245c90),
                  ),
                  children: [
                    TextSpan(
                      text: 'studio',
                      style: TextStyle(
                        fontWeight: FontWeight.w400,
                        color: Color(0xff153b60),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          Wrap(
            spacing: 10,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(model.scope, style: Theme.of(context).textTheme.titleSmall),
              if (selection?.contains('/') == true)
                Text(' / ${selection!.split('/').last}'),
              DecoratedBox(
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(14),
                  color: blank || model.dirty
                      ? const Color(0xffffedcb)
                      : const Color(0xffe0f4ea),
                ),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    vertical: 4,
                    horizontal: 9,
                  ),
                  child: Text(
                    blank || model.dirty ? 'Draft' : 'Saved',
                    style: Theme.of(context).textTheme.labelMedium,
                  ),
                ),
              ),
            ],
          ),
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (blank || creating)
                FilledButton.icon(
                  onPressed: collection,
                  icon: const Icon(Icons.dataset_outlined),
                  label: Text(blank ? 'Add collection' : 'Edit collection'),
                )
              else if (unfinished != null)
                FilledButton.icon(
                  onPressed: implement,
                  icon: const Icon(Icons.code),
                  label: Text("Implement ${unfinished!['name']}"),
                )
              else
                LaunchActions.module(
                  call: widget.request,
                  scope: model.scope,
                  visualRevision: model.source['revision'],
                  functions: [
                    for (final key in model.members) model.tools[key]['name'],
                  ],
                  dirty: model.dirty,
                  busy: busy,
                ),
              if (!blank && !creating)
                action('Refresh from disk', Icons.refresh, refresh),
              action(
                'Undo',
                Icons.undo,
                model.past.isEmpty && (model.dirty || plan['history'] != 'undo')
                    ? null
                    : () => step(false),
              ),
              action(
                'Redo',
                Icons.redo,
                model.future.isEmpty &&
                        (model.dirty || plan['history'] != 'redo')
                    ? null
                    : () => step(true),
              ),
              FilledButton(
                onPressed: model.dirty ? () => review() : null,
                child: Text(
                  blank ? 'Continue to collection' : 'Review changes',
                ),
              ),
            ],
          ),
        ],
      ),
    ),
  );

  String label(Data b) => switch (b['kind']) {
    'tool' => b['form']['title'] ?? b['target'],
    'spacer' => 'Spacer',
    _ => b['text']?.toString().trim().isEmpty == false ? b['text'] : b['kind'],
  };
  List<Widget> layerRows(
    List<Data> blocks, {
    String? parent,
    int depth = 0,
  }) => [
    for (final (index, b) in blocks.indexed) ...[
      ListTile(
        contentPadding: EdgeInsets.only(left: 5 + 12.0 * depth.clamp(0, 4)),
        minLeadingWidth: 20,
        horizontalTitleGap: 4,
        dense: true,
        selected: id == b['id'],
        selectedTileColor: const Color(0xffe3effb),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        leading: Draggable<String>(
          data: b['id'],
          feedback: Material(
            elevation: 4,
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: Text(label(b), maxLines: 1),
            ),
          ),
          child: const Icon(Icons.drag_indicator),
        ),
        title: Text(label(b), maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: Text(
          b.containsKey('result')
              ? 'Result'
              : b['kind'] == 'tool'
              ? 'Form'
              : b['kind'],
        ),

        trailing: b['kind'] == 'tool'
            ? action(
                'Exclude ${label(b)}',
                Icons.visibility_outlined,
                () => setState(() {
                  model.remove(b);
                  if (id == b['id']) selection = null;
                }),
              )
            : null,
        onTap: () => select(b['id']),
      ),
      if (id == b['id'])
        Wrap(
          alignment: WrapAlignment.center,
          children: [
            action(
              'Move up',
              Icons.arrow_upward,
              index > 0 ? () => drop(id!, parent, index - 1) : null,
            ),
            action(
              'Move down',
              Icons.arrow_downward,
              index + 1 < blocks.length
                  ? () => drop(id!, parent, index + 2)
                  : null,
            ),
            if (parent != null)
              action(
                'Move to top level',
                Icons.unfold_less,
                () => drop(id!, null, model.visible.length),
              ),
            if (index > 0 &&
                VisualDesign.containers.contains(blocks[index - 1]['kind']) &&
                model.canMove(id!, blocks[index - 1]['id']))
              action(
                'Nest in previous container',
                Icons.subdirectory_arrow_right,
                () => drop(
                  id!,
                  blocks[index - 1]['id'],
                  VisualDesign.children(blocks[index - 1]).length,
                ),
              ),
          ],
        ),
      ...layerRows(VisualDesign.children(b), parent: b['id'], depth: depth + 1),
    ],
  ];
  Widget layers(List<Data> blocks) => Material(
    color: Colors.white,
    child: ListView(
      padding: const EdgeInsets.all(12),
      children: [
        Row(
          children: [
            const Expanded(
              child: Text(
                'Layers',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
              ),
            ),
            VisualPalette(onInsert: (kind) => insert(kind)),
          ],
        ),
        DropdownButtonFormField<String>(
          key: ValueKey(model.draft['layout']),
          initialValue: model.draft['layout'],
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Layout', isDense: true),
          items: [
            for (final pair in {'inherit': 'Inherited', ..._layouts}.entries)
              DropdownMenuItem(value: pair.key, child: Text(pair.value)),
          ],
          onChanged: (value) {
            if (value != null)
              setState(() => model.edit(() => model.draft['layout'] = value));
          },
        ),
        if (model.draft['layout'] == 'inherit')
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              'Using ${_layouts[model.layout] ?? "single form"}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
        const SizedBox(height: 10),
        ...layerRows(blocks),
        if (model.excluded.isNotEmpty) ...[
          const Divider(),
          const Text('Excluded from this view'),
          for (final key in model.excluded)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: Text(model.tools[key]?['title'] ?? key),
              trailing: action(
                'Restore ${model.tools[key]?['title'] ?? key}',
                Icons.visibility_off_outlined,
                () => setState(() => model.exclude(key)),
              ),
            ),
        ],
        const SizedBox(height: 18),
        if (model.source['curated'] == true)
          SwitchListTile.adaptive(
            dense: true,
            contentPadding: EdgeInsets.zero,
            title: const Text('Curated membership'),
            value: model.curated,
            onChanged: membership,
          ),
        Text(
          model.curated
              ? 'Only selected tools appear. New functions stay out until you include them.'
              : 'New eligible tools appear automatically. Excluding a tool leaves Python access unchanged.',
          style: const TextStyle(fontSize: 12, color: Color(0xff48647c)),
        ),
        if (model.blocks.isNotEmpty ||
            (model.design['results'] as Map).isNotEmpty)
          TextButton.icon(
            onPressed: () => setState(() {
              model.edit(
                () => model.draft['visual'] = <String, dynamic>{
                  if (model.curated) 'members': model.design['members'],
                  'blocks': <Data>[],
                  'results': <String, dynamic>{},
                },
              );
              selection = null;
              generation++;
            }),
            icon: const Icon(Icons.restart_alt),
            label: const Text('Reset content and views'),
          ),
      ],
    ),
  );
  Widget inspector(Data? block) {
    if (block == null)
      return Material(
        color: Colors.white,
        child: ListView(
          padding: const EdgeInsets.all(18),
          children: [
            Text(
              'Design the screen',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 8),
            const Text(
              'Select a form or result in either preview. Insert content above the first layer or after your selection.',
            ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: () => insert('heading'),
              icon: const Icon(Icons.title),
              label: const Text('Add heading'),
            ),
            OutlinedButton.icon(
              onPressed: () => insert('text'),
              icon: const Icon(Icons.notes),
              label: const Text('Add paragraph'),
            ),
          ],
        ),
      );
    final target = model.tools[block['target']]?['target'] as int?;
    return Material(
      color: Colors.white,
      child: VisualInspector(
        key: ValueKey('$generation-${block['id']}'),
        block: block,
        onChange: (value) => setState(() => model.update(value)),
        onEditFunction: creating || target == null ? null : () => leave(target),
        onRemove: () => setState(() {
          model.remove(block);
          selection = null;
          tab = 1;
        }),
        onDuplicate: !model.duplicable(block)
            ? null
            : () => insert(block['kind'], copy: block),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final pinned = MediaQuery.sizeOf(context).width >= 1120;
    final blocks = model.preview;
    final block = VisualDesign.flatten(blocks)
        .where((b) => b['id'] == id)
        .firstOrNull;
    final center = VisualPreview(
      blocks: blocks,
      layout: model.layout,
      selected: selection,
      onSelect: select,
      onMove: move,
      onMoveInto: drop,
      canMove: model.canMove,
    );
    return PopScope<int>(
      canPop: !busy && !model.dirty,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !busy) leave();
      },
      child: CallbackShortcuts(
        bindings: {
          for (final meta in [true, false]) ...{
            SingleActivator(
              LogicalKeyboardKey.keyS,
              control: !meta,
              meta: meta,
            ): () {
              if (model.dirty) review();
            },
            SingleActivator(
              LogicalKeyboardKey.keyZ,
              control: !meta,
              meta: meta,
            ): () =>
                step(false),
            SingleActivator(
              LogicalKeyboardKey.keyZ,
              control: !meta,
              meta: meta,
              shift: true,
            ): () =>
                step(true),
          },
        },
        child: Scaffold(
          body: SafeArea(
            child: AbsorbPointer(
              absorbing: busy,
              child: Column(
                children: [
                  SizedBox(width: double.infinity, child: toolbar()),
                  const Divider(height: 1),
                  if (busy) const LinearProgressIndicator(),
                  if (problem != null)
                    Flexible(
                      flex: 1,
                      child: SingleChildScrollView(
                        child: _Notice(problem!, error: true),
                      ),
                    ),
                  Expanded(
                    flex: 5,
                    child: pinned
                        ? Row(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              SizedBox(width: 220, child: layers(blocks)),
                              Expanded(
                                child: Padding(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 12,
                                  ),
                                  child: center,
                                ),
                              ),
                              SizedBox(width: 292, child: inspector(block)),
                            ],
                          )
                        : IndexedStack(
                            index: tab,
                            children: [
                              layers(blocks),
                              center,
                              inspector(block),
                            ],
                          ),
                  ),
                  if (!pinned)
                    NavigationBar(
                      selectedIndex: tab,
                      onDestinationSelected: (v) => setState(() => tab = v),
                      destinations: const [
                        NavigationDestination(
                          icon: Icon(Icons.layers_outlined),
                          label: 'Layers',
                        ),
                        NavigationDestination(
                          icon: Icon(Icons.devices),
                          label: 'Canvas',
                        ),
                        NavigationDestination(
                          icon: Icon(Icons.tune),
                          label: 'Properties',
                        ),
                      ],
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
