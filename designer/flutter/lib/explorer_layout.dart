part of 'explorer.dart';

// History belongs to the saved transaction, even after switching modules.
({String title, String accept, String module, bool layout})? _fieldReview(
  Data reply, {
  required bool history,
  required String? direction,
  String? editing,
}) {
  if (reply['shared_fields'] != true) return null;
  final module = reply['scope'],
      layout = reply['layout_changed'],
      review = reply['review'];
  if (module is! String ||
      !module.endsWith('.py') ||
      module.length <= 3 ||
      module.contains(RegExp(r'[/\\\r\n]')) ||
      layout is! bool ||
      review is! List ||
      review.isEmpty ||
      review.any((line) => line is! String || line.trim().isEmpty) ||
      reply['refresh_history'] == true ||
      (history
          ? direction != 'undo' && direction != 'redo'
          : editing != module)) {
    throw const FormatException(
      'Incomplete shared field review. Reopen the project and review the changes again.',
    );
  }
  final action = direction == 'undo' ? 'Undo' : 'Redo';
  return (
    title: layout ? 'Review layout and shared fields' : 'Review shared fields',
    accept: !history
        ? 'Save changes'
        : layout
        ? '$action layout and fields'
        : '$action shared fields',
    module: 'Module · $module',
    layout: layout,
  );
}

// Saved history is project-wide. Never infer its direction, scope or links
// from the tools open on the current canvas.
({String module, List<String> notes})? _membershipReview(
  Data reply, {
  String? editing,
}) {
  if (!reply.containsKey('membership')) return null;
  Never incomplete() => throw const FormatException(
    'Incomplete membership review. Reopen the project and review the changes again.',
  );
  final m = reply['membership'];
  if (m is! Data) incomplete();
  final scope = m['scope'];
  if (scope is! String ||
      !scope.endsWith('.py') ||
      scope.split('/').any((p) => p.isEmpty || p.startsWith('.')) ||
      scope.contains(RegExp(r'[:\\\x00-\x1f\x7f]')) ||
      (editing != null && editing != scope) ||
      (reply['shared_fields'] == true &&
          (reply['scope'] != scope || reply['layout_changed'] != true)) ||
      reply['refresh_history'] == true ||
      reply['label_change'] == true ||
      reply['link_change'] == true)
    incomplete();
  bool qualified(dynamic id) {
    if (id is! String || !id.startsWith('$scope:')) return false;
    final name = id.substring(scope.length + 1);
    return name.isNotEmpty &&
        !name.startsWith('_') &&
        !name.contains(RegExp(r'[\s:/\\\x00-\x1f\x7f]'));
  }

  Set<String> ids(dynamic values) {
    if (values is! List || !values.every(qualified)) incomplete();
    final keys = values.cast<String>().toSet();
    if (keys.length != values.length) incomplete();
    return keys;
  }

  final before = m['before'], after = m['after'], results = m['results'];
  if (before is! Data ||
      after is! Data ||
      results is! Data ||
      before['curated'] is! bool ||
      after['curated'] is! bool)
    incomplete();
  for (final entry in results.entries) {
    final edges = entry.value;
    if (!qualified(entry.key) ||
        edges is! Data ||
        edges.length != 1 ||
        !const {'after', 'passive_after'}.contains(edges.keys.single) ||
        ids(edges.values.single).isEmpty)
      incomplete();
  }
  final notes = VisualDesign.membershipEffects(
    previous: ids(before['included']),
    next: ids(after['included']),
    wasCurated: before['curated'],
    curated: after['curated'],
    results: results,
  );
  return (module: 'Module · $scope', notes: notes);
}

const _layouts = {
  'auto': 'Automatic',
  'grid': 'Grid',
  'stack': 'Stack',
  'sidebar': 'Sidebar',
};
String _scopeName(String id) =>
    id.endsWith(':') ? id.substring(0, id.length - 1) : id;

String _reason(Data plan) {
  final origins = plan['origins'] as Data? ?? {};
  final layout = _layouts[plan['layout']] ?? 'Single form';
  final order = _strings(origins['order']);
  final from = origins['layout'];
  return [
    if (origins['layout_reason'] is String) origins['layout_reason'],
    if (from != null)
      '$layout from $from'
    else if (origins['layout_reason'] == null)
      '$layout · automatic',
    if (order.isNotEmpty)
      'Order from ${order.join(" → ")}'
    else
      'Discovery order',
  ].join(' · ');
}

// Section labels and ordering are computed once by the source planner. A
// grouped module is the only scope where bare names identify visible tools.
List<Data> _visible(Data? plan, List<Data> entries) {
  final hidden = _strings(plan?['origins']?['organization']?['hidden']).toSet();
  final visible = entries.where((e) => !hidden.contains(_key(e))).toList();
  final sections = _items(plan?['sections']);
  if (!sections.any((s) => s['label'] != null)) return visible;
  final tools = {
    for (final e in visible)
      if (e['eligible'] == true) e['name']: e,
  };
  return [
    for (final part in sections)
      for (final name in _strings(part['names']))
        if (tools.containsKey(name)) {...tools[name]!, 'group': part['label']},
    ...visible.where((e) => e['eligible'] != true),
  ];
}

Future<bool> _arrange(
  BuildContext context,
  Request request,
  Data plan,
  bool history,
) async =>
    await showDialog<bool>(
      context: context,
      builder: (_) => _Arrangement(request, plan, history),
    ) ??
    false;

class _Arrangement extends StatefulWidget {
  const _Arrangement(this.request, this.plan, this.history);
  final Request request;
  final Data plan;
  final bool history;
  @override
  State<_Arrangement> createState() => _ArrangementState();
}

class _ArrangementState extends State<_Arrangement> {
  late final String scope = widget.plan['scope'];
  late final picker = widget.plan['module_selection'] is Data
      ? _PickerChoices(widget.plan['module_selection'])
      : null;
  late final selectionOnly = picker != null && widget.plan['editable'] != true;
  late final bool module = scope.endsWith('.py');
  late final tools = _items(widget.plan['entries'])
      .where((e) => e['eligible'] == true)
      .toList();
  late final original = widget.plan['origins']?['organization'] as Data? ?? {};
  late final hidden = _strings(original['hidden']).toSet();
  late final groups = Map<String, String>.from(original['groups'] ?? {});
  late String layout = widget.plan['preference'];
  late List<int> order = List<int>.from(widget.plan['order']);
  String? problem;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    if (widget.history)
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) review();
      });
  }

  void move(int from, int to) {
    setState(() {
      final item = tools.removeAt(from);
      tools.insert(to, item);
      // Pin only the moved prefix. Later additions keep their inherited order.
      final length = [
        order.length,
        from + 1,
        to + 1,
      ].reduce((a, b) => a > b ? a : b);
      order = [for (final entry in tools.take(length)) entry['target'] as int];
    });
  }

  Data proposal(bool reset) {
    if (widget.history) return {'op': 'adaptive_undo'};
    final oldHidden = _strings(original['hidden']).toSet();
    final oldGroups = original['groups'] as Data? ?? {};
    final same =
        oldHidden.length == hidden.length && oldHidden.containsAll(hidden);
    final changed =
        !same ||
        groups.length != oldGroups.length ||
        groups.entries.any((e) => oldGroups[e.key] != e.value);
    final clear =
        oldHidden.isNotEmpty ||
        oldGroups.isNotEmpty ||
        widget.plan['warning'] != null;
    final initial = scope == 'project' ? 'auto' : 'inherit';
    return {
      'op': 'adaptive_layout',
      if (scope != 'project') 'scope': scope,
      if (picker?.change(reset) case final choice?) 'module_selection': choice,
      'layout': reset && !selectionOnly ? initial : layout,
      'order': reset && !selectionOnly ? <int>[] : order,
      if (module && (reset ? clear : changed))
        'organization': {
          'hidden': reset ? <String>[] : (same ? oldHidden : hidden).toList(),
          'groups': reset ? <String, String>{} : groups,
        },
    };
  }

  Future<void> review({bool reset = false}) async {
    if (busy) return;
    final change = proposal(reset);
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      final result = await widget.request(change);
      if (!mounted) return;
      final diff = result['diff'], digest = result['digest'];
      if (diff is! String ||
          diff.isEmpty ||
          digest is! String ||
          digest.isEmpty) {
        throw const FormatException('There are no changes to save.');
      }
      final predicted = result['adaptive'] as Data?;
      final fields = _fieldReview(
        result,
        history: widget.history,
        direction: widget.plan['history'],
      );
      final membership = _membershipReview(
        result,
        editing: widget.history ? null : scope,
      );
      final label = widget.history
          ? widget.plan['history'] == 'undo'
                ? 'Undo layout'
                : 'Redo layout'
          : 'Save layout';
      final refreshHistory =
          widget.history && result['refresh_history'] == true;
      final modelHistory =
          widget.history &&
          (result['label_change'] == true || result['link_change'] == true);
      final ok = modelHistory
          ? await _confirmModel(
              context,
              result,
              direction: widget.plan['history'],
            )
          : refreshHistory
          ? await _confirmRefresh(
              context,
              result,
              history: widget.plan['history'],
            )
          : await _confirm(
              context,
              title:
                  fields?.title ??
                  (widget.history
                      ? 'Review saved changes'
                      : 'Review hug.layout.toml'),
              message: [
                if (fields != null)
                  fields.module
                else if (membership != null)
                  membership.module,
                if (fields != null) ..._strings(result['review']),
                if (membership != null) ...membership.notes,
                if (fields == null && predicted != null) _reason(predicted),
                if (change.containsKey('module_selection')) 'Module choices apply to the running picker and its search. Direct launches remain available.',
                if (!widget.history) 'Only presentation will change. Python and access controls stay the same.',
              ].join('\n\n'),
              diff: diff,
              accept: fields?.accept ?? label,
            );
      if (!mounted) return;
      if (!ok) {
        if (widget.history) Navigator.pop(context);
        return;
      }
      final saved = await widget.request({
        ...change,
        'digest': digest,
        if (refreshHistory || modelHistory) 'acknowledged': true,
      });
      if (saved['saved'] != true)
        throw const FormatException(
          'Refresh and check the affected files before making another change.',
        );
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget item(int index) {
    final entry = tools[index], id = _key(entry);
    final shown = !hidden.contains(id);
    return Padding(
      key: ValueKey(id),
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              ReorderableDragStartListener(
                index: index,
                child: const Icon(Icons.drag_indicator),
              ),
              Expanded(child: Text(id)),
              IconButton(
                tooltip: 'Move $id up',
                onPressed: index == 0 ? null : () => move(index, index - 1),
                icon: const Icon(Icons.arrow_upward),
              ),
              IconButton(
                tooltip: 'Move $id down',
                onPressed: index == tools.length - 1
                    ? null
                    : () => move(index, index + 1),
                icon: const Icon(Icons.arrow_downward),
              ),
            ],
          ),
          if (module) ...[
            TextFormField(
              initialValue: groups[id],
              decoration: InputDecoration(
                labelText: 'Group for ${entry['name']}',
                hintText: 'Ungrouped',
              ),
              onChanged: (value) {
                if (value.isEmpty) {
                  groups.remove(id);
                } else {
                  groups[id] = value;
                }
              },
            ),
            CheckboxListTile(
              title: Text('Show ${entry['name']}'),
              contentPadding: EdgeInsets.zero,
              value: shown,
              onChanged: shown && hidden.length >= tools.length - 1
                  ? null
                  : (v) => setState(() {
                      if (v == true) {
                        hidden.remove(id);
                      } else {
                        hidden.add(id);
                      }
                    }),
            ),
          ],
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !busy,
    child: Dialog(
      insetPadding: const EdgeInsets.all(12),
      child: Container(
        padding: const EdgeInsets.all(16),
        constraints: const BoxConstraints(maxWidth: 630, maxHeight: 710),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              widget.history ? 'Change history' : 'Layout · $scope',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            if (busy) const Text('Checking the current selection…'),
            if (problem != null) _Notice(problem!, error: true),
            if (!widget.history)
              Expanded(
                child: AbsorbPointer(
                  absorbing: busy,
                  child: ExcludeFocus(
                    excluding: busy,
                    child: ReorderableListView.builder(
                      buildDefaultDragHandles: false,
                      header: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 12,
                        children: [
                          Text(_reason(widget.plan)),
                          if (picker != null) picker!.panel(setState),
                          if (!selectionOnly)
                            DropdownButtonFormField<String>(
                              isExpanded: true,
                              decoration: const InputDecoration(
                                labelText: 'Layout',
                              ),
                              initialValue: layout,
                              items: [
                                if (scope != 'project')
                                  const DropdownMenuItem(
                                    value: 'inherit',
                                    child: Text('Inherit parent layout'),
                                  ),
                                for (final option in _layouts.entries)
                                  DropdownMenuItem(
                                    value: option.key,
                                    child: Text(option.value),
                                  ),
                              ],
                              onChanged: (value) {
                                if (value != null) layout = value;
                              },
                            ),
                          if (module)
                            const Text(
                              'Use matching labels to group forms. Keep one visible. Hiding a form does not restrict access.',
                            ),
                          if (hidden.isNotEmpty)
                            TextButton(
                              onPressed: () => setState(hidden.clear),
                              child: const Text('Show all forms'),
                            ),
                        ],
                      ),
                      itemCount: selectionOnly ? 0 : tools.length,
                      itemBuilder: (_, i) => item(i),
                      onReorderItem: move,
                    ),
                  ),
                ),
              ),
            Wrap(
              alignment: WrapAlignment.end,
              spacing: 8,
              children: [
                TextButton(
                  onPressed: busy ? null : () => Navigator.pop(context),
                  child: const Text('Cancel'),
                ),
                if (!widget.history) ...[
                  TextButton(
                    onPressed: busy ? null : () => review(reset: true),
                    child: const Text('Review reset'),
                  ),
                  FilledButton(
                    onPressed: busy ? null : review,
                    child: const Text('Review layout'),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    ),
  );
}

Future<bool> _confirmModel(
  BuildContext context,
  Data reply, {
  String? scope,
  String? direction,
  bool? link,
}) {
  final module = reply['scope'],
      review = reply['review'],
      diff = reply['diff'],
      digest = reply['digest'];
  final connects = reply['link_change'] == true;
  if ((reply['label_change'] == true) == connects ||
      (link != null && connects != link) ||
      module is! String ||
      !module.endsWith('.py') ||
      (scope == null
          ? direction != 'undo' && direction != 'redo'
          : scope != module) ||
      diff is! String ||
      diff.isEmpty ||
      digest is! String ||
      digest.isEmpty ||
      review is! List ||
      review.length < 3 ||
      review.any((value) => value is! String || value.trim().isEmpty)) {
    throw const FormatException(
      'Incomplete label review. Refresh the module and try again.',
    );
  }
  return _confirm(
    context,
    title: connects ? 'Review input reference' : 'Review picker label',
    message: review.join('\n\n'),
    diff: diff,
    consent: connects
        ? 'I reviewed access and confirmed this input record is not stored'
        : 'I reviewed who may see the new label',
    accept: connects
        ? switch (direction) {
            'undo' => 'Undo link',
            'redo' => 'Redo link',
            _ => 'Save input link',
          }
        : switch (direction) {
            'undo' => 'Undo label change',
            'redo' => 'Redo label change',
            _ => 'Save picker label',
          },
  );
}
