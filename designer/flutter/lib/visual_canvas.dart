part of 'explorer.dart';

bool canDesign(Data? plan) {
  final v = plan?['visual'];
  return v?['version'] == 1 && v['editable'] == true && v['revision'] is String;
}

Future<int?> designModule(
  BuildContext context,
  Request request,
  Data plan, {
  String? tool,
}) => Navigator.of(context).push<int>(
  MaterialPageRoute<int>(
    builder: (_) => _Canvas(request, plan, tool),
    fullscreenDialog: true,
  ),
);

class _Canvas extends StatefulWidget {
  const _Canvas(this.request, this.plan, this.tool);
  final String? tool;
  final Request request;
  final Data plan;
  @override
  State<_Canvas> createState() => _CanvasState();
}

class _CanvasState extends State<_Canvas> {
  late Data plan = widget.plan;
  late VisualDesign model = VisualDesign(plan['visual']);
  String? selection, problem, keyboardLayer;
  FieldDraft? fieldDraft;
  FieldUndo? fieldUndo;
  bool busy = false;
  int tab = 1, generation = 0;
  // Move the same trees between split and compact layouts. In particular
  // retain the active result width, both device settings and editor focus.
  // The inspected target is a viewing preference, outside draft history.
  final _resultTargets = <String, String>{};
  final layerMenuKey = GlobalKey<PopupMenuButtonState<VoidCallback>>();
  final pathKey = GlobalKey<PopupMenuButtonState<String>>();
  final previewKey = GlobalKey<VisualPreviewState>();
  final inspectorKey = GlobalKey(), layersKey = GlobalKey();

  @override
  void initState() {
    super.initState();
    final tool = widget.tool;
    if (tool == null) return;
    selection = VisualDesign.flatten(model.visible)
        .where((b) => b['kind'] == 'tool' && b['target'] == tool)
        .firstOrNull?['id'];
    if (selection == null) {
      problem = 'This tool is excluded from this application. Check membership to restore it.';
    }
  }

  String? get repairNotice {
    final reset = model.source['result_reset'] as Data?;
    if (reset == null) return null;
    if (reset['unlinks'] case final List links) {
      final affected = [
        for (final link in links)
          '${link["target"]} followed ${link["source"]}',
      ];
      return 'These readers can no longer share a view. This draft removes only the links below. Check which fields become visible before saving.\n${affected.join("\n")}';
    }
    if (reset['changes'] case final List changes) {
      final affected = [
        for (final item in changes) '${item["target"]} · ${item["width"]}',
      ];
      return 'These result settings no longer fit the Python fields. This draft resets only the listed views. Check which public fields will appear before saving.\n${affected.join("\n")}';
    }
    return "The saved ${reset['width']} result for ${reset['target']} no longer fits. "
        "This draft starts from inherited settings. Check which public fields are visible before saving.";
  }

  bool get pinned => MediaQuery.sizeOf(context).width >= 1120;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (pinned) tab = 1;
  }

  String? get id => selection?.split('/').first;
  bool get selectedResult => selection?.endsWith('/$scalarResultSlot') == true;

  void select(String key) {
    setState(() {
      keyboardLayer = null;
      if (key != selection) model.editing = null;
      selection = key;
      tab = pinned ? 1 : 2;
    });
  }

  void insert(String kind, {Data? copy}) {
    final key = model.insert(kind, after: copy?['id'] ?? id, copy: copy);
    chooseGroup(model.rejection == null ? key : null);
  }

  Data? sketch, retryRecord;
  bool get blank => model.source['blank'] == true;
  bool get attachOnly => blank && model.source['attach_only'] == true;
  bool get creating => sketch != null;
  Data? get unfinished => model.source['unfinished'];

  VisualDesign? originalSketch;

  Future<void> sketchInputs({bool add = false}) => guard(() async {
    final current = add
        ? null
        : model.unboundForms.where((b) => b['id'] == id).firstOrNull ??
              model.unbound;
    final spec = await sketchSignature(
      context,
      widget.request,
      initial: current?['signature'],
    );
    if (!mounted || spec == null) return;
    final key = model.sketchForm(spec, after: id, id: current?['id'], add: add);
    if (model.rejection == null) select(key);
  });

  _BatchReceipt? batch;
  Future<void> _functions({bool fresh = false}) => showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => _SketchModule(
      widget.request,
      model.unboundForms,
      fresh ? null : batch,
      (value) => batch = value,
      replacesHistory: fresh && batch != null,
    ),
  );
  Future<void> bind() => guard(_bind);
  Future<void> _bind() async {
    final signature = model.unbound?['signature'] as Data?;
    final project = await widget.request({'op': 'rescan'});
    if (project['can_create'] != true ||
        (project['recovery'] as List? ?? const []).isNotEmpty) {
      throw const FormatException(
        'Check the project and resolve pending saves before binding.',
      );
    }
    final root = project['adaptive'] as Data?;
    final registered = {
      for (final item in _items(project['targets']))
        if (_strings(item['surfaces']).isNotEmpty) _file(item),
    };
    final entries = _items(root?['entries']);
    final visualScope = root?['visual'] as Data?;
    final visible = visualScope == null
        ? null
        : bindingTargets(
            visualScope,
            formsOnly: model.unboundForms.length > 1,
          ).toSet();
    final candidates = {
      for (final entry in entries)
        if (entry['eligible'] == true &&
            !registered.contains(_file(entry)) &&
            (visible == null || visible.contains(_key(entry))))
          _key(entry): entry,
    };
    if (!mounted) return;
    final forms = model.unboundForms;
    if (forms.length > 1) {
      final targets = <String, String>{};
      String? error;
      while (mounted) {
        final matches = await _pickInteractions(
          context,
          forms,
          targets,
          candidates,
          model.draft['layout'],
          error,
        );
        if (!mounted || matches == null) return;
        if (matches.isEmpty) {
          await _functions(fresh: true);
          return;
        }
        final remaining = Map.of(matches);
        final chosen = remaining.remove(forms.first['id'])!;
        try {
          await _attach(project, root, candidates, chosen, remaining);
          return;
        } on FormatException catch (failure) {
          error = failure.message;
        }
      }
      return;
    }
    final chosen = await _pickBinding(
      context,
      candidates.keys.toList(),
      layout: model.draft['layout'],
      signature: signature,
    );
    if (!mounted || chosen == null) return;
    if (chosen.isEmpty) {
      final created = await newFunction(
        context,
        widget.request,
        fromSketch: true,
        initial: signature,
        onSavedSignature: signature == null
            ? null
            : (saved) {
                if (mounted) setState(() => model.sketchForm(saved));
              },
      );
      if (!mounted || created == null) return;
      final document = await widget.request({'op': 'open', 'target': created});
      if (mounted)
        await showPython(context, widget.request, {
          'target': created,
          'revision': document['revision'],
        });
      return;
    }
    await _attach(project, root, candidates, chosen, null);
  }

  Future<void> _attach(
    Data project,
    Data? root,
    Map<String, Data> candidates,
    String chosen,
    Map<String, String>? matches,
  ) async {
    final entry = candidates[chosen]!;
    final file = _file(entry);
    final target = _verified(project, chosen);
    if (root == null || target == null)
      throw const FormatException(
        'Choose a current function and try binding again.',
      );
    final current = root['visual']?['scope'] == file
        ? root
        : (await widget.request({
                'op': 'adaptive_scope',
                'scope': file,
                if (root['scope_revision'] != null)
                  'scope_revision': root['scope_revision'],
              }))['adaptive']
              as Data;
    if (!mounted) return;
    final visual = current['visual'] as Data?;
    if (visual == null ||
        visual['scope'] != file ||
        visual['tools']?[chosen]?['target'] != target) {
      throw FormatException(
        current['visual_warning'] ?? 'Check the function, its implementation and the saved layout before binding.',
      );
    }
    for (final tool in matches?.values ?? const <String>[]) {
      final index = _verified(project, tool);
      if (index == null || visual['tools']?[tool]?['target'] != index) {
        throw const FormatException(
          'The module or form changed. Review the functions again.',
        );
      }
    }
    final bound = bindSketch(
      model,
      visual,
      chosen,
      additional: matches ?? const {},
    );
    setState(() {
      originalSketch = model;
      model = bound;
      plan = current;
      selection = VisualDesign.flatten(
        model.visible,
      ).firstWhere((b) => b['kind'] == 'tool' && b['target'] == chosen)['id'];
      tab = 1;
      generation++;
    });
  }

  Data? originalRecord;

  Future<void> _connectRecord() async {
    final spec = sketch;
    if (spec == null || !VisualProperties.commitFocused()) return;
    final project = await widget.request({'op': 'rescan'});
    if (!mounted) return;
    if (project['can_create'] != true ||
        (project['recovery'] as List? ?? const []).isNotEmpty) {
      throw const FormatException(
        'Open the project folder and resolve interrupted saves first.',
      );
    }
    final root = project['adaptive'] as Data?;
    final registered = {
      for (final entry in _items(project['targets']))
        if (_strings(entry['surfaces']).isNotEmpty) _file(entry),
    };
    final files = <String, Set<String>>{};
    for (final entry in _items(root?['entries'])) {
      final file = _file(entry);
      if (entry['eligible'] == true && !registered.contains(file)) {
        (files[file] ??= <String>{}).add(_key(entry));
      }
    }
    files.removeWhere((_, names) => names.length < 2);
    if (root == null || files.isEmpty) {
      throw const FormatException(
        'Add a matching public writer and list reader to the same Python module, then connect again.',
      );
    }
    final file = files.length == 1
        ? files.keys.single
        : await _pickRecordModule(context, files.keys.toList());
    if (!mounted || file == null) return;
    final current = root['visual']?['scope'] == file
        ? root
        : (await widget.request({
                'op': 'adaptive_scope',
                'scope': file,
                if (root['scope_revision'] != null)
                  'scope_revision': root['scope_revision'],
              }))['adaptive']
              as Data?;
    if (!mounted) return;
    final visual = current?['visual'] as Data?;
    if (visual == null || visual['scope'] != file) {
      throw FormatException(
        current?['visual_warning'] ??
            'Check the module before connecting the sketch.',
      );
    }
    final verified = <String>{};
    for (final key in files[file]!) {
      final target = _verified(project, key);
      if (target != null && visual['tools']?[key]?['target'] == target)
        verified.add(key);
    }
    final binding = RecordBinding(spec, visual, verified);
    final choice = await _pickRecord(context, binding);
    if (choice == null || !mounted) return;
    final bound = binding.bind(model, choice.writer, choice.reader);
    setState(() {
      originalSketch = model;
      originalRecord = spec;
      sketch = null;
      model = bound;
      plan = current!;
      selection = VisualDesign.flatten(model.visible).firstWhere(
        (b) => b['kind'] == 'tool' && b['target'] == choice.writer,
      )['id'];
      tab = 1;
      generation++;
    });
  }

  Future<void> detachSketch() async {
    final original = originalSketch;
    if (original == null || busy) return;
    if ((model.past.length > 1 || model.future.isNotEmpty) &&
        !await _confirm(
          context,
          title: 'Back to sketch?',
          message: 'Discard edits since binding and return to your original sketch. Saved Python stays on disk.',
          accept: 'Return to sketch',
        ))
      return;
    if (!mounted) return;
    setState(() {
      model = original;
      sketch = originalRecord;
      plan = widget.plan;
      originalSketch = null;
      originalRecord = null;
      problem = null;
      selection = null;
      tab = 1;
      generation++;
    });
  }

  Future<void> createPage({
    String? group,
    bool forms = false,
  }) => guard(() async {
    final root = forms ? model.formPage() : model.pageSketch(group: group);
    final fromModule = group != null || forms;
    final table = forms
        ? VisualDesign.flatten(_items(root['children']))
              .where((n) => n['kind'] == 'table')
              .firstOrNull
        : null;
    final reader = table == null
        ? null
        : '${model.scope}:${table["target"]["name"]}';
    final passive = reader != null && model.results[reader]?['after'] == null;
    if (group != null && model.dirty) {
      throw const FormatException(
        'Review and save this layout before copying a group.',
      );
    }
    final project = await widget.request({'op': 'rescan'});
    if (project['can_create'] != true ||
        (!fromModule && (project['targets'] as List).isNotEmpty) ||
        (project['recovery'] as List? ?? []).isNotEmpty) {
      throw FormatException(
        !fromModule
            ? 'The blank project changed. Check the folder before creating a page.'
            : 'Open the project folder and resolve interrupted saves before creating a page.',
      );
    }
    if (fromModule) {
      final current = project['adaptive'] as Data?;
      final scope = current?['visual']?['scope'] == model.scope
          ? current
          : (await widget.request({
                  'op': 'adaptive_scope',
                  'scope': model.scope,
                  if (current?['scope_revision'] != null)
                    'scope_revision': current!['scope_revision'],
                }))['adaptive']
                as Data?;
      if (scope?['visual']?['revision'] != model.source['revision']) {
        throw const FormatException(
          'The source or layout changed. Reopen it before copying.',
        );
      }
      final names = <String>[];
      if (forms) {
        final targets = _items(project['targets']);
        for (final node in VisualDesign.flatten(_items(root['children']))) {
          if (node['kind'] != 'form' && node['kind'] != 'table') continue;
          final name = node['target']['name'] as String;
          final matching = targets.where(
            (t) => _key(t) == '${model.scope}:$name' && t['removed'] != true,
          );
          if (matching.length != 1 ||
              _strings(matching.single['surfaces']).isNotEmpty ||
              matching.single['standalone_only'] == true ||
              matching.single['has_private_input'] == true ||
              targets.any(
                (t) =>
                    _file(t) == model.scope &&
                    _strings(t['surfaces']).isNotEmpty,
              )) {
            throw const FormatException(
              'Choose public functions without registrations or private inputs.',
            );
          }
          if (node['kind'] == 'table') {
            // The canvas includes generated public fields that a general
            // function listing cannot safely offer as output columns.
            final declared = _strings(
              scope?['visual']?['results']?['${model.scope}:$name']?['columns'],
            );
            final columns = _strings(node['columns']);
            if (declared.length != columns.length ||
                columns.indexed.any((e) => declared[e.$1] != e.$2)) {
              throw const FormatException(
                'Reopen the module and check each public table column.',
              );
            }
          } else {
            names.add(name);
          }
        }
      }
      if (!mounted ||
          !await _confirm(
            context,
            title: table != null
                ? 'Create a public form and table?'
                : forms
                ? 'Create public forms in a new page?'
                : 'Copy group to a new Python page?',
            message: table != null
                ? 'Anyone who reaches this page can submit ${names.single}. Opening the page automatically calls ${table["target"]["name"]} from ${model.scope} and reads again after each success. '
                      '${passive ? "This replaces a passive list display with a function call. Rows start at the beginning instead of newest first. " : ""}'
                      'All columns remain public at every size (${_strings(table["columns"]).join(", ")}). '
                      '${model.design["results"]?[reader] == null ? "" : "Flutter views copy independently into hug.layout.toml. HTML keeps the table. "}'
                      'Check access and effects. The page keeps the button and success settings, uses default field styling and shows 20 rows per page.'
                : forms
                ? 'Anyone who reaches the page can invoke ${names.join(', ')} from ${model.scope}. Check each action and its effects. Only placed forms, saved button captions and explicit content copy over. The new page uses default field order, labels, help, text rows, titles and result formatting. Automatic siblings and module styles stay in the original layout.'
                : 'Copy the text and nesting into an independent page. The original layout stays in place. The new page has its own route, access rules and styles. Later changes will not sync.',
            accept: 'Set up page',
          ))
        return;
    }
    if (!mounted) return;
    final wrote = await editPages(
      context,
      widget.request,
      project,
      sketchRoot: root,
      promotion: table == null
          ? null
          : {'scope': model.scope, 'revision': model.source['revision']},
    );
    if (mounted && wrote == true) Navigator.of(context).pop();
  });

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
    final restored = model.excluded.where((key) => !model.hidden.contains(key));
    if (!curated &&
        !await _confirm(
          context,
          title: 'Return to automatic membership?',
          message: [
            restored.isEmpty
                ? 'The current tools will stay the same.'
                : 'Tools that will reappear\n${restored.join("\n")}',
            if (model.hidden.isNotEmpty)
              'Still excluded\n${model.hidden.join("\n")}',
            ...model.membershipReview(returningToAutomatic: true),
            'Future eligible tools will appear automatically. Review the changes before saving.',
          ].join('\n\n'),
          accept: 'Use automatic',
        ))
      return;
    if (mounted)
      setState(() {
        model.curate(curated);
        _checkReaderField();
      });
  }

  Future<void> moveLayer(String key) async {
    if (busy) return;
    final gap = await _pickLayerGap(context, model, key, label);
    if (mounted && gap != null) drop(key, gap.parent, gap.gap);
  }

  void drop(String key, String? parent, int gap) {
    if (busy) return;
    if (key.startsWith('new:')) {
      final inserted = model.insert(key.substring(4), parent: parent, gap: gap);
      chooseGroup(model.rejection == null ? inserted : null);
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
          message: blank
              ? 'The sketch lives only on this canvas. Bind Python and save the layout to keep it. Files already saved will stay on disk.'
              : 'Review and save first to keep these changes.',
          accept: 'Discard edits',
        ))
      return;
    if (mounted) Navigator.of(context).pop(target);
  }

  Future<void> guard(Future<void> Function() task) async {
    if (busy) return;
    final origin = FocusManager.instance.primaryFocus;
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      await task();
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) {
        setState(() => busy = false);
        // ExcludeFocus prevents mutations while the reviewed draft is in
        // flight. Once unlocked, return keyboard users to the same control.
        WidgetsBinding.instance.addPostFrameCallback((_) {
          final anchor = origin?.context;
          if (!mounted ||
              busy ||
              anchor == null ||
              !anchor.mounted ||
              ModalRoute.of(context)?.isCurrent != true ||
              ModalRoute.of(anchor) != ModalRoute.of(context))
            return;
          if (origin!.canRequestFocus) origin.requestFocus();
        });
      }
    }
  }

  Future<void> reload({bool compare = false}) async {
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
    if (compare) {
      if (!await _confirm(
            context,
            title: 'Compare draft with disk',
            message: [
              model.scope,
              if (model.source['revision'] != fresh.source['revision']) 'The source or settings changed. Check Python and companion files separately.',
              if (fresh.source['result_reset'] != null) 'Disk shows a proposed result reset because the saved mapping is invalid.',
              'Reloading replaces your draft. Cancel to keep your edits.',
            ].join('\n\n'),
            diff: model.compareLayout(fresh),
            accept: 'Reload from disk',
          ) ||
          !mounted)
        return;
    }
    setState(() {
      final previous = VisualDesign.flatten(model.visible)
          .where((b) => b['id'] == id)
          .firstOrNull;
      plan = next!;
      originalSketch = null;
      originalRecord = null;
      keyboardLayer = null;
      model = fresh;
      generation++;
      final updated = VisualDesign.flatten(model.visible)
          .where((b) => b['id'] == id)
          .firstOrNull;
      // Disk edits can reuse a placement ID for a different function.
      // Never transfer a Run destination based on the ID alone.
      if (updated == null ||
          previous == null ||
          previous['kind'] != updated['kind'] ||
          previous['target'] != updated['target'] ||
          (selectedResult &&
              model.tools[updated['target']]?['scalar_result'] != true)) {
        selection = null;
      } else if (!selectedResult &&
          selection!.contains('/') &&
          model.inputAt(selection) == null) {
        selection = id;
      }
      _checkReaderField();
    });
  }

  Future<void> editLabel(String record, String field, String label) =>
      editModel(record, field, label: label);
  Future<void> editModel(
    String record,
    String field, {
    String? label,
    String? alias,
  }) => guard(() async {
    if (blank || creating || !VisualProperties.commitFocused() || model.dirty)
      return;
    final edit = <String, dynamic>{
      'op': alias == null ? 'reference_label' : 'reference_link',
      'scope': model.scope,
      'visual_revision': model.source['revision'],
      'record': record,
      'field': field,
      if (label != null) 'label': label,
      if (alias != null) 'alias': alias,
    };
    final review = await widget.request(edit);
    if (!mounted ||
        !await _confirmModel(
          context,
          review,
          scope: model.scope,
          link: alias != null,
        ) ||
        !mounted)
      return;
    final response = await widget.request({
      ...edit,
      'digest': review['digest'],
      'acknowledged': true,
    });
    if (response['saved'] != true)
      throw const FormatException(
        'Check the reference in Python before trying again.',
      );
    await reload();
  });

  Future<void> editRefresh(_RefreshLinks links) => guard(() async {
    if (blank || creating || !VisualProperties.commitFocused() || model.dirty)
      return;
    final selection = await links.choose(context);
    if (!mounted || selection == null) return;
    final request = <String, dynamic>{
      'op': 'adaptive_refresh',
      'scope': model.scope,
      'visual_revision': model.source['revision'],
      'reader': selection.reader,
      'writers': selection.writers,
    };
    final reply = await widget.request(request);
    if (!mounted) return;
    if (!await _confirmRefresh(context, reply, scope: model.scope) || !mounted)
      return;
    final response = await widget.request({
      ...request,
      'digest': reply['digest'],
      'acknowledged': true,
    });
    if (response['saved'] != true) {
      throw const FormatException(
        'Save not confirmed. Check Python before trying again.',
      );
    }
    await reload();
  });

  Future<void> refresh() => guard(() => reload(compare: model.dirty));

  Future<void> review({bool history = false}) => guard(() async {
    if (!history && (!VisualProperties.commitFocused() || !model.dirty)) return;
    if (creating && model.source['attach_only'] == true && !history) {
      await _connectRecord();
      return;
    }
    if (blank && !history) {
      if (model.unbound != null || attachOnly) {
        await _bind();
        return;
      }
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
    final refreshHistory = history && reply['refresh_history'] == true;
    final fields = _fieldReview(
      reply,
      history: history,
      direction: plan['history'],
      editing: model.scope,
    );
    final membership = _membershipReview(
      reply,
      editing: history ? null : model.scope,
    );
    final sharedFields = fields != null;
    if (!history && sharedFields != model.stagedFields.isNotEmpty) {
      throw const FormatException(
        'The review did not match the field draft. Check your installed studio version.',
      );
    }
    final modelHistory =
        history &&
        (reply['label_change'] == true || reply['link_change'] == true);
    final approved = modelHistory
        ? await _confirmModel(context, reply, direction: plan['history'])
        : refreshHistory
        ? await _confirmRefresh(context, reply, history: plan['history'])
        : await _confirm(
            context,
            title:
                fields?.title ??
                (creating
                    ? 'Review Python and layout'
                    : history
                    ? 'Review saved changes'
                    : 'Review hug.layout.toml'),
            message: [
              fields?.module ?? membership?.module ?? model.scope,
              ..._strings(reply["review"]),
              if (membership != null)
                ...membership.notes
              else if (!creating && !history)
                ...model.membershipReview(),
              if (!history)
                for (final e in model.resultSources.entries)
                  '${e.key} follows the appearance of ${e.value}. Each reader still loads its own records.',
              if (!history && repairNotice != null) repairNotice!,
              if (reply['adaptive'] != null &&
                  (fields == null || (!history && fields.layout)))
                _reason(reply['adaptive']),
              if (!creating && !history && fields?.layout != false) 'Visibility changes only this interface. Python and access controls stay the same.',
            ].join('\n\n'),
            diff: diff,
            accept:
                fields?.accept ??
                (history
                    ? (plan['history'] == 'undo'
                          ? 'Undo layout'
                          : 'Redo layout')
                    : 'Save changes'),
          );
    if (!approved || !mounted) return;
    final response = await widget.request({
      ...change,
      'digest': digest,
      if (creating) 'mode': 'save',
      if (creating || refreshHistory || modelHistory) 'acknowledged': true,
    });
    if (response['saved'] != true)
      throw const FormatException(
        'Save not confirmed. Check the file before trying again.',
      );
    if (sharedFields) fieldUndo = null;
    if (creating) {
      sketch = null;
      model.saved = '';
    }
    if (history &&
        (blank || unfinished != null || response["removed_module"] == true)) {
      if (mounted) Navigator.of(context).pop();
      return;
    }
    await reload();
  });

  void step(bool redo) {
    if (busy) return;
    if ((redo ? model.future : model.past).isNotEmpty) {
      setState(() {
        keyboardLayer = null;
        model.step(redo: redo);
        generation++;
        if (!VisualDesign.flatten(model.visible).any((b) => b['id'] == id))
          selection = null;
        _checkReaderField();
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
  bool _automaticReader(String target) =>
      model.results[target]?['page_size'] != null ||
      model.writers(target).any(model.members.contains);

  // A manual reader field becomes a filter when its writer returns. The
  // saved module supports focusing the result, not a standalone filter.
  void _checkReaderField() {
    if (selectedResult || selection?.contains('/') != true) return;
    final input = model.inputAt(selection);
    if (input != null && _automaticReader(input.tool)) selection = id;
  }

  Future<void> runDetails(List<Data> tree) async {
    final selected = id;
    final path = selected == null ? null : VisualDesign.path(tree, selected);
    final members = model.members.toSet();
    final dependencies = <String>[];
    for (final reader in members) {
      final after = model.writers(reader).where(members.contains).toList();
      if (after.isEmpty) continue;
      final explicit = model.results[reader]?['after'] != null;
      dependencies.add(
        [
          if (explicit)
            'Showing this result can call $reader.'
          else
            'Showing this result can read a list snapshot for $reader without calling it.',
          'Refresh after success · ${after.join(", ")}',
        ].join('\n'),
      );
    }
    final references = [
      for (final member in members)
        for (final field in _items(model.tools[member]['fields']))
          if (field['reference'] == true) '$member.${field["name"]}',
    ];
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: const Text('Run context'),
        content: SizedBox(
          width: 470,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              Text(
                '${model.dirty ? "Draft" : "Saved"} preview · ${model.scope}',
                style: Theme.of(context).textTheme.titleSmall,
              ),
              if (model.dirty)
                const Text(
                  'Run uses saved Python and settings. Choose Review changes and save, or undo your edits first. An already running app keeps its current version.',
                ),
              if (path != null)
                Text(
                  [
                    model.scope,
                    for (final step in path)
                      if (step.node['kind'] == 'tool')
                        model.tools[step.node['target']]['name']
                      else
                        '${step.node["kind"]} ${step.node["id"]}',
                    if (selectedResult)
                      'Result'
                    else if (selection!.contains('/'))
                      selection!.split('/').last,
                  ].join(' › '),
                ),
              const Text(
                'Run app opens the whole module. Select a layer or a field in Preview to see Run from options. These focus the selection in that same app without submitting a form.',
              ),
              const Text(
                'Choose Desktop or Browser, then review before starting. Previews use sample data. Opening the app can import Python and read live data.',
              ),
              if (dependencies.isNotEmpty) ...[
                Text(
                  'Automatic reads',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
                for (final note in dependencies) Text(note),
              ],
              if (references.isNotEmpty)
                Text(
                  'Searching these pickers can read records · ${references.join(", ")}',
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  Iterable<Data> destinations() sync* {
    final block = VisualDesign.flatten(model.preview)
        .where((b) => b['id'] == id)
        .firstOrNull;
    if (block == null || blank || creating || unfinished != null) return;
    if (block['kind'] != 'tool') {
      yield {'kind': 'block', 'name': block['id']};
      return;
    }
    final name = model.tools[block['target']]?['name'];
    if (name == null) return;
    if (selectedResult) {
      if (block['form']?['scalar_result'] == true) {
        yield {'kind': 'result', 'name': name};
      }
      return;
    }
    if (selection!.contains('/')) {
      yield {
        'kind': 'field',
        'name': name,
        'field': selection!.split('/').last,
      };
      return;
    }
    if (block['result'] != null) {
      yield {'kind': 'result', 'name': name};
      // A linked table has filters but no form action to focus.
      if (_automaticReader(block['target'])) return;
    }
    // Like the preview, show the manual submit action even when a reader
    // takes no inputs. An empty copy_columns list still identifies a reader.
    if (block['result'] == null ||
        block['result']['copy_columns'] != null ||
        (block['form']?['fields'] as List? ?? []).isNotEmpty) {
      yield {'kind': 'tool', 'name': name};
      yield {'kind': 'action', 'name': name};
    }
  }

  // The trail follows the selected placement, including a linked copy.
  // Never navigate by title: siblings may intentionally have the same one.
  Widget selectionPath(List<Data> tree) {
    final style = Theme.of(context).textTheme.titleSmall;
    final selected = id;
    final path = selected == null ? null : VisualDesign.path(tree, selected);
    if (path == null)
      return Text(
        model.scope,
        style: style,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
      );
    String title(Data node) {
      final value = label(node).replaceAll(RegExp(r'\s+'), ' ').trim();
      return value.characters.length <= 48
          ? value
          : '${value.characters.take(47)}…';
    }

    final suffix = selectedResult
        ? 'Result'
        : selection!.contains('/')
        ? selection!.split('/').last
        : null;
    final names = [model.scope, for (final step in path) title(step.node)];
    return PopupMenuButton<String>(
      key: pathKey,
      tooltip: 'Selection path',
      onSelected: (key) {
        if (key.isNotEmpty) {
          select(key);
        } else {
          setState(() {
            model.editing = null;
            selection = null;
            tab = 2;
          });
        }
      },
      itemBuilder: (_) => [
        PopupMenuItem(value: '', child: Text(model.scope)),
        for (final step in path)
          PopupMenuItem(
            value: step.node['id'],
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('${step.index + 1}. ${title(step.node)}'),
                  Text(
                    '${step.node['kind']} · ${step.node['id']}',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          ),
        if (suffix != null) PopupMenuItem(enabled: false, child: Text(suffix)),
      ],
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxWidth: (MediaQuery.sizeOf(context).width * .41).clamp(
            190.0,
            420.0,
          ),
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 7),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(
                child: Text(
                  names.join(' › '),
                  style: style,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              if (suffix != null)
                Flexible(
                  child: Text(
                    ' / $suffix',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              const Icon(Icons.arrow_drop_down, size: 18),
            ],
          ),
        ),
      ),
    );
  }

  // Reordering a focused tile can leave its accessible name unchanged.
  // Announce its visible position without changing the command names.
  Widget status(List<Data> tree) {
    final state = blank || model.dirty ? 'Draft' : 'Saved';
    final key = keyboardLayer;
    final path = key != null && key == selection
        ? VisualDesign.path(tree, key)
        : null;
    String? position;
    if (path != null) {
      final parent = path.length == 1 ? null : path[path.length - 2].node;
      final siblings = parent == null ? tree : VisualDesign.children(parent);
      final where = parent == null ? 'Top level' : label(parent);
      position =
          '$where, position ${path.last.index + 1} of ${siblings.length}';
    }
    return Semantics(
      container: true,
      liveRegion: position != null,
      child: Text(
        state,
        semanticsLabel: position == null ? null : '$state. $position',
        style: Theme.of(context).textTheme.labelMedium,
      ),
    );
  }

  Widget toolbar(List<Data> tree) => Material(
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
              selectionPath(tree),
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
                  child: status(tree),
                ),
              ),
              if (!blank && !creating && unfinished == null)
                TextButton.icon(
                  icon: const Icon(Icons.info_outline, size: 17),
                  label: Text(model.dirty ? 'Save before Run' : 'Run details'),
                  onPressed: busy ? null : () => runDetails(tree),
                ),
            ],
          ),
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (model.source['modeling']?['records'] case final List records
                  when records.isNotEmpty)
                DataModel(
                  records: records.cast<Data>(),
                  groups:
                      ((model.source['modeling']['groups'] as List?) ??
                              const [])
                          .cast<Data>(),
                  links:
                      ((model.source['reference_links'] as List?) ?? const [])
                          .cast<Data>(),
                  onLink: blank || creating || busy || model.dirty
                      ? null
                      : (choice) => editModel(
                          choice['record'],
                          choice['field'],
                          alias: choice['alias'],
                        ),
                  onLabel:
                      blank ||
                          creating ||
                          busy ||
                          model.dirty ||
                          model.scope.contains('/')
                      ? null
                      : editLabel,
                  collections: ((model.source['storage'] as List?) ?? const [])
                      .cast<Data>(),
                ),
              if (model.source['storage'] case final List collections
                  when collections.isNotEmpty)
                StorageInspector(
                  collections: collections.cast<Data>(),
                  tools: {
                    for (final block in VisualDesign.flatten(model.visible))
                      if (block['kind'] == 'tool' &&
                          model.tools[block['target']]?['name'] is String)
                        model.tools[block['target']]['name']: block['id'],
                  },
                  outputs: {
                    for (final key in model.members)
                      if (model.results[key]?['columns']
                          case final List columns)
                        key.split(':').last: columns.cast<String>(),
                  },
                  onSelect: select,
                ),
              if (originalSketch != null)
                TextButton(
                  onPressed: detachSketch,
                  child: const Text('Back to sketch'),
                ),
              if (!blank && !creating && unfinished == null && model.canPinPair)
                OutlinedButton.icon(
                  onPressed: () => setState(model.pinPair),
                  icon: const Icon(Icons.push_pin_outlined),
                  label: const Text('Pin form and table'),
                )
              else if (!blank &&
                  !creating &&
                  model.placedForms &&
                  !model.scope.contains('/') &&
                  unfinished == null)
                OutlinedButton.icon(
                  onPressed: model.dirty && model.placedReader
                      ? () => review()
                      : () => createPage(forms: true),
                  icon: const Icon(Icons.post_add),
                  label: Text(
                    model.placedReader && model.dirty
                        ? 'Review layout before copying'
                        : model.placedReader
                        ? 'Copy form and table to page'
                        : 'Copy forms to page',
                  ),
                ),
              if (blank && batch != null)
                TextButton(
                  onPressed: () => guard(_functions),
                  child: const Text('Generated functions'),
                ),
              if (blank && model.blocks.isNotEmpty)
                OutlinedButton.icon(
                  onPressed: bind,
                  icon: const Icon(Icons.link),
                  label: const Text('Bind Python'),
                ),
              if (blank &&
                  !attachOnly &&
                  model.unbound == null &&
                  model.blocks.isNotEmpty)
                OutlinedButton.icon(
                  onPressed: createPage,
                  icon: const Icon(Icons.article_outlined),
                  label: const Text('Create page from sketch'),
                ),
              if (creating)
                OutlinedButton.icon(
                  onPressed: () => guard(_connectRecord),
                  icon: const Icon(Icons.link),
                  label: const Text('Connect to existing module'),
                ),
              if ((blank && model.unbound == null) || creating)
                FilledButton.icon(
                  onPressed: collection,
                  icon: const Icon(Icons.dataset_outlined),
                  label: Text(blank ? 'Add collection' : 'Edit collection'),
                )
              else if (!blank && unfinished != null)
                FilledButton.icon(
                  onPressed: implement,
                  icon: const Icon(Icons.code),
                  label: Text("Implement ${unfinished!['name']}"),
                )
              else if (!blank)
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
              for (final focus in destinations())
                TextButtonTheme(
                  key: ValueKey(focus.toString()),
                  data: MediaQuery.sizeOf(context).width < 1450
                      ? TextButtonThemeData(
                          style: TextButton.styleFrom(
                            textStyle: Theme.of(context).textTheme.labelMedium,
                            padding: const EdgeInsets.symmetric(horizontal: 6),
                            iconSize: 16,
                          ),
                        )
                      : Theme.of(context).textButtonTheme,
                  child: LaunchActions.module(
                    call: widget.request,
                    scope: model.scope,
                    visualRevision: model.source['revision'],
                    functions: [
                      for (final key in model.members) model.tools[key]['name'],
                    ],
                    focus: focus,
                    dirty: model.dirty,
                    busy: busy || model.dirty,
                  ),
                ),
              if (id case final String selected when selection == id)
                action(
                  'Move layer',
                  Icons.drive_file_move_outline,
                  () => moveLayer(selected),
                ),
              if (!blank && !creating)
                action(
                  model.dirty ? 'Compare draft with disk' : 'Refresh from disk',
                  model.dirty ? Icons.difference_outlined : Icons.refresh,
                  refresh,
                ),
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
              if (!blank)
                FilledButton(
                  onPressed: model.dirty ? () => review() : null,
                  child: const Text('Review changes'),
                ),
            ],
          ),
        ],
      ),
    ),
  );

  String label(Data b) => visualLayerName(b);

  // In compact mode the Layers tab is the only visible drop destination.
  // The middle of a container appends a child, while the edges target peers.
  Widget zone(
    String key,
    String? parent,
    List<Data> siblings,
    int gap,
    String hint,
    Widget child,
  ) {
    bool accepts(String data) {
      if (data.startsWith('new:'))
        return visualItems.containsKey(data.substring(4));
      final from = siblings.indexWhere((item) => item['id'] == data);
      if (from >= 0 && (from == gap || from + 1 == gap)) return false;
      return model.canMove(data, parent);
    }

    return DragTarget<String>(
      key: ValueKey('layer-drop:$key'),
      onWillAcceptWithDetails: (details) => accepts(details.data),
      onAcceptWithDetails: (details) {
        if (accepts(details.data)) drop(details.data, parent, gap);
      },
      builder: (context, accepted, rejected) => Stack(
        fit: StackFit.passthrough,
        children: [
          child,
          if (accepted.isNotEmpty)
            Positioned.fill(
              child: IgnorePointer(
                child: ColoredBox(
                  color: Theme.of(context).colorScheme.primary,
                  child: Center(
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        hint,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.onPrimary,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget layer(
    Data b,
    List<Data> siblings,
    String? parent,
    int index,
    int depth,
  ) {
    final container = VisualDesign.containers.contains(b['kind']);
    final children = VisualDesign.children(b);
    final name = label(b);
    final String role = b.containsKey('result')
        ? 'Result'
        : b['kind'] == 'tool'
        ? 'Form'
        : b['kind'] == 'draft'
        ? 'Unbound form'
        : b['kind'] == 'reuse'
        ? 'Linked group'
        : b['kind'];
    // The tile merges title and subtitle into a single accessible name.
    final lower = name.toLowerCase();
    final redundant =
        lower == role.toLowerCase() || lower.endsWith(' ${role.toLowerCase()}');
    final tile = ListTile(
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
            child: Text(name, maxLines: 1),
          ),
        ),
        child: const Icon(Icons.drag_indicator),
      ),
      title: Text(name, maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: redundant ? null : Text(role),
      trailing: b['kind'] == 'tool'
          ? action(
              'Exclude ${label(b)}',
              Icons.visibility_outlined,
              () => setState(() {
                model.remove(b);
                if (id == b['id']) selection = null;
              }),
            )
          : container
          ? PopupMenuButton<String>(
              tooltip: 'Add inside ${label(b)}',
              icon: const Icon(Icons.add),
              itemBuilder: (_) => [
                for (final item in visualItems.entries)
                  PopupMenuItem(
                    value: item.key,
                    child: Row(
                      children: [
                        Icon(item.value.$2, size: 18),
                        const SizedBox(width: 10),
                        Text(item.value.$1),
                      ],
                    ),
                  ),
              ],
              onSelected: (kind) => drop('new:$kind', b['id'], children.length),
            )
          : null,
      onTap: () => select(b['id']),
    );
    return Stack(
      children: [
        tile,
        if (container)
          Positioned(
            left: 0,
            right: 0,
            top: 16,
            bottom: 16,
            child: zone(
              'inside:${b['id']}',
              b['id'],
              children,
              children.length,
              'Add inside',
              const IgnorePointer(child: SizedBox.expand()),
            ),
          ),
        Positioned(
          left: 0,
          right: 0,
          top: 0,
          height: 16,
          child: zone(
            'before:${b['id']}',
            parent,
            siblings,
            index,
            'Insert before',
            const IgnorePointer(child: SizedBox.expand()),
          ),
        ),
        Positioned(
          left: 0,
          right: 0,
          bottom: 0,
          height: 16,
          child: zone(
            'after:${b['id']}',
            parent,
            siblings,
            index + 1,
            'Insert after',
            const IgnorePointer(child: SizedBox.expand()),
          ),
        ),
      ],
    );
  }

  VoidCallback? nestLayer(List<Data> blocks, int index) {
    if (index == 0) return null;
    final previous = blocks[index - 1];
    final String key = blocks[index]['id'];
    if (!VisualDesign.containers.contains(previous['kind']) ||
        !model.canMove(key, previous['id']))
      return null;
    return () =>
        drop(key, previous['id'], VisualDesign.children(previous).length);
  }

  // A single step preserves reading order relative to the parent's peers.
  // Gaps count visible siblings, including inferred placements, just as drag does.
  VoidCallback? liftLayer(String key, String? parent) {
    if (parent == null) return null;
    final root = model.visible;
    final peers = model.owner(root, parent);
    if (peers == null) return null;
    final outer =
        VisualDesign.flatten(root)
                .where(
                  (b) =>
                      VisualDesign.children(b)
                          .any((child) => child['id'] == parent),
                )
                .firstOrNull?['id']
            as String?;
    if (!model.canMove(key, outer)) return null;
    return () =>
        drop(key, outer, peers.indexWhere((b) => b['id'] == parent) + 1);
  }

  // Layers and the compact Properties panel must offer the same moves,
  // including the placement checks for a linked group or hidden tool.
  List<(String, IconData, VoidCallback?)> layerMoves(
    List<Data> blocks,
    String? parent,
    int index,
  ) {
    final String key = blocks[index]['id'];
    final nest = nestLayer(blocks, index);
    final lift = liftLayer(key, parent);
    return [
      (
        'Move up',
        Icons.arrow_upward,
        index > 0 ? () => drop(key, parent, index - 1) : null,
      ),
      (
        'Move down',
        Icons.arrow_downward,
        index + 1 < blocks.length ? () => drop(key, parent, index + 2) : null,
      ),
      if (parent != null)
        (
          'Move to top level',
          Icons.unfold_less,
          () => drop(key, null, model.visible.length),
        ),
      if (lift != null)
        ('Move out one level', Icons.subdirectory_arrow_left, lift),
      if (nest != null)
        ('Nest in previous container', Icons.subdirectory_arrow_right, nest),
    ];
  }

  // Moving a focused semantics node can drop browser focus, even while
  // Flutter still considers the keyed tile focused. Reacquire the same
  // control after the new tree has been laid out, without moving to a peer.
  void keyboardMove(VoidCallback? perform) {
    if (busy || perform == null) return;
    final focus = FocusManager.instance.primaryFocus;
    focus?.unfocus();
    perform();
    keyboardLayer = model.rejection == null ? selection : null;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final tile = focus?.context;
      if (!mounted ||
          busy ||
          tile == null ||
          !tile.mounted ||
          ModalRoute.of(tile)?.isCurrent != true)
        return;
      focus!.requestFocus();
      Scrollable.ensureVisible(
        tile,
        alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
      );
      Scrollable.ensureVisible(
        tile,
        alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtStart,
      );
    });
  }

  // Rebuild the menu for the focused placement, which may not be the
  // current selection. Both shortcuts work without traversing the previews.
  void openLayerMenu(String layerId, {bool actions = false}) {
    if (busy) return;
    select(layerId);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted ||
          busy ||
          selection != layerId ||
          ModalRoute.of(context)?.isCurrent != true)
        return;
      if (actions) {
        layerMenuKey.currentState?.showButtonMenu();
      } else {
        pathKey.currentState?.showButtonMenu();
      }
    });
  }

  List<Widget> layerRows(
    List<Data> blocks, {
    String? parent,
    int depth = 0,
  }) => [
    for (final (index, b) in blocks.indexed) ...[
      KeyedSubtree(
        key: ValueKey("layer:${b['id']}"),
        child: CallbackShortcuts(
          bindings: {
            if (VisualDesign.containers.contains(b['kind']))
              const SingleActivator(
                LogicalKeyboardKey.f10,
                shift: true,
                includeRepeats: false,
              ): () =>
                  openLayerMenu(b['id'], actions: true),
            const SingleActivator(
              LogicalKeyboardKey.keyP,
              alt: true,
              shift: true,
              includeRepeats: false,
            ): () =>
                openLayerMenu(b['id']),
            const SingleActivator(
              LogicalKeyboardKey.keyM,
              alt: true,
              shift: true,
            ): () =>
                moveLayer(b['id']),
            const SingleActivator(
              LogicalKeyboardKey.arrowLeft,
              alt: true,
              shift: true,
            ): () {
              keyboardMove(liftLayer(b['id'], parent));
            },
            const SingleActivator(
              LogicalKeyboardKey.arrowRight,
              alt: true,
              shift: true,
            ): () {
              keyboardMove(nestLayer(blocks, index));
            },
            const SingleActivator(LogicalKeyboardKey.arrowUp, alt: true): () {
              if (index > 0)
                keyboardMove(() => drop(b['id'], parent, index - 1));
            },
            const SingleActivator(LogicalKeyboardKey.arrowDown, alt: true): () {
              if (index + 1 < blocks.length)
                keyboardMove(() => drop(b['id'], parent, index + 2));
            },
          },
          child: layer(b, blocks, parent, index, depth),
        ),
      ),
      if (id == b['id'])
        Wrap(
          alignment: WrapAlignment.center,
          children: [
            for (final (name, icon, perform) in layerMoves(
              blocks,
              parent,
              index,
            ))
              action(name, icon, perform),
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
        const Text(
          'Layers',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
        ),
        const Text(
          'Alt + ↑ ↓ to reorder. Alt + Shift + → to nest, ← to move out, M to move, P for path. Shift + F10 for container actions.',
        ),
        const SizedBox(height: 6),
        VisualPalette(onInsert: (kind) => insert(kind)),
        if (blank && model.unbound != null)
          OutlinedButton.icon(
            onPressed: () => sketchInputs(add: true),
            icon: const Icon(Icons.add),
            label: const Text('Add another form'),
          ),
        if (blank && model.unboundForms.length <= 1)
          OutlinedButton.icon(
            onPressed: sketchInputs,
            icon: const Icon(Icons.input),
            label: Text(
              model.unbound == null ? 'Sketch a form' : 'Edit inputs',
            ),
          ),
        const SizedBox(height: 12),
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
        if (blocks.isEmpty)
          zone(
            'empty',
            null,
            blocks,
            0,
            'Add here',
            const SizedBox(
              height: 58,
              child: Center(child: Text('Drop content here')),
            ),
          ),
        ...layerRows(blocks),
        if (model.layers.isNotEmpty)
          TextButton.icon(
            icon: const Icon(Icons.palette_outlined),
            label: const Text('Application style'),
            onPressed: () => setState(() {
              selection = null;
              tab = 2;
            }),
          ),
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
                () => setState(() {
                  model.exclude(key);
                  _checkReaderField();
                }),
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
              : 'New eligible tools appear automatically. Turn on curated membership to keep only the current tools. Python access stays unchanged.',
          style: const TextStyle(fontSize: 12, color: Color(0xff48647c)),
        ),
        if (VisualDesign.flatten(model.blocks).any((b) => b['kind'] == 'reuse'))
          const Text(
            'Detach or remove linked copies before resetting the layout.',
          )
        else if (model.prefills.isNotEmpty)
          Text(
            'Disconnect prefill on ${model.prefills.keys.join(", ")} before resetting content and views.',
          )
        else if (model.blocks.isNotEmpty ||
            (model.design['results'] as Map).isNotEmpty)
          TextButton.icon(
            onPressed: () => setState(() {
              model.edit(
                () => model.draft['visual'] = <String, dynamic>{
                  if (model.curated) 'members': model.design['members'],
                  if (model.design['forms'] != null)
                    'forms': model.design['forms'],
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
  bool get canStageFields =>
      !blank && !creating && model.source['shared_fields'] == true;
  bool get reviewFirst => model.dirty && !canStageFields;

  Future<void> editInput(VisualInput input, {FieldUndo? undo}) => guard(
    () async {
      if (reviewFirst || creating || model.inputAt(selection) != input) return;
      final doc = await widget.request({'op': 'open', 'target': input.target});
      if (!mounted || reviewFirst || model.inputAt(selection) != input) return;
      final field = FieldDraft.read(input, doc);
      final shown = (model.tools[input.tool]['fields'] as List).singleWhere(
        (f) => f['name'] == input.name,
      );
      if ((undo != null &&
              (undo.input != input || undo.revision != field.revision)) ||
          shown['label'] != field.presentation['label'] ||
          (shown['hint'] ?? '') != (field.presentation['hint'] ?? '') ||
          shown['rows'] != field.presentation['rows']) {
        throw const FormatException(
          'The input changed on disk. Refresh the canvas before editing.',
        );
      }
      final prior = model.stagedFields[input.tool]?[input.name];
      if (prior != null) field.resume(prior);
      if (undo != null) {
        field.inverse = undo;
        field.values = undo.before;
      }
      fieldDraft = field;
    },
  );

  Widget editField(FieldDraft field) => VisualFieldEditor(
    draft: field,
    stage: !model.dirty || !canStageFields
        ? null
        : () => setState(() {
            model.stageField(
              field.input,
              field.revision,
              field.matchesDisk ? null : field.values,
              field.presentation,
            );
            fieldDraft = null;
            generation++;
          }),
    request: widget.request,
    preview: (values) => VisualPreview(
      key: previewKey,
      blocks: model.fieldPreview(field.input, values, field.values),
      layout: model.layout,
      layers: model.layers,
      selected: selection,
      onSelect: (_) {},
      onMove: (_, _) {},
      canMove: (_, _) => false,
    ),
    close: () => setState(() => fieldDraft = null),
    confirm: (diff) => diff == null
        ? _confirm(
            context,
            title: 'Discard field changes?',
            message: 'Cancel to keep editing ${field.input.name}.',
            accept: 'Discard edits',
          )
        : _confirm(
            context,
            title: 'Review ${field.settings}',
            message:
                '${field.input.tool} · ${field.input.name}\n\nOnly the presentation file changes. The function may be shown in other views.',
            diff: diff,
            accept: 'Save field change',
          ),
    onSaved: (undo) async {
      await reload();
      if (!mounted) return;
      setState(() {
        fieldUndo = undo;
        fieldDraft = null;
        if (model.inputAt(selection) != field.input) selection = null;
      });
    },
  );

  void chooseGroup(String? newId) {
    if (newId == null) {
      setState(() {});
      return;
    }
    select(newId);
  }

  Widget? groupActions(
    Data block,
    VisualGroups groups,
    VoidCallback? duplicate,
    VoidCallback? remove,
  ) {
    final id = block['id'] as String;
    final usage = block['kind'] == 'reuse';
    final source = usage ? groups.nodes[block['target']] : null;
    final originals = groups.ownersOf(id).toList();
    final canLink = groups.canLink(id);
    final container = VisualDesign.containers.contains(block['kind']);
    if (!container && !usage && originals.isEmpty) return null;
    String name(Data group) => group['label'] == null
        ? group['id']
        : '${group['label']} · ${group['id']}';
    Widget dependents(Data original) {
      final copies = groups.copies[original['id']]!;
      final count = copies.length;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            original['id'] == id
                ? 'Detach the copies before ungrouping.'
                : 'Part of ${name(original)}',
          ),
          PopupMenuButton<String>(
            tooltip: 'Show copies of ${name(original)}',
            onSelected: select,
            itemBuilder: (_) => [
              if (original['id'] != id)
                PopupMenuItem(
                  value: original['id'],
                  child: const Text('Edit original'),
                ),
              for (final copy in copies)
                PopupMenuItem(value: copy['id'], child: Text(name(copy))),
            ],
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 9),
              child: Row(
                children: [
                  const Icon(Icons.link, size: 18),
                  const SizedBox(width: 6),
                  Flexible(
                    child: Text(
                      '$count linked ${count == 1 ? 'copy' : 'copies'}',
                    ),
                  ),
                  const Icon(Icons.arrow_drop_down),
                ],
              ),
            ),
          ),
        ],
      );
    }

    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (container)
            PopupMenuButton<VoidCallback>(
              key: layerMenuKey,
              tooltip: 'Arrange, copy or ungroup',
              onSelected: (perform) => perform(),
              itemBuilder: (_) {
                final siblings = model.owner(model.visible, id)!;
                final index = siblings.indexWhere((item) => item['id'] == id);
                final parent = groups.nodes.values
                    .where(
                      (b) =>
                          VisualDesign.children(b)
                              .any((child) => child['id'] == id),
                    )
                    .firstOrNull;
                final empty = VisualDesign.children(groups.nodes[id]!).isEmpty;
                return [
                  for (final (name, icon, perform) in [
                    ...layerMoves(siblings, parent?['id'], index),
                    ('Duplicate', Icons.copy_outlined, duplicate),
                    (
                      empty ? 'Remove container' : 'Ungroup and keep children',
                      empty ? Icons.delete_outline : Icons.unarchive_outlined,
                      remove,
                    ),
                  ])
                    PopupMenuItem(
                      enabled: perform != null,
                      value: perform,
                      child: Row(
                        children: [
                          Icon(icon, size: 18),
                          const SizedBox(width: 10),
                          Flexible(child: Text(name)),
                        ],
                      ),
                    ),
                ];
              },
              child: const Padding(
                padding: EdgeInsets.symmetric(vertical: 10),
                child: Row(
                  children: [
                    Icon(Icons.layers_outlined, size: 18),
                    SizedBox(width: 8),
                    Flexible(child: Text('Layer actions')),
                    Icon(Icons.arrow_drop_down),
                  ],
                ),
              ),
            ),
          if (source != null) ...[
            Text(
              'Linked to ${name(source)}',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const Text(
              'Edit this copy here. Styles follow the original unless you override the same property for the same target.',
            ),
            TextButton.icon(
              icon: const Icon(Icons.edit_outlined, size: 18),
              label: const Text('Edit original'),
              onPressed: () => select(source['id']),
            ),
            TextButton.icon(
              icon: const Icon(Icons.link_off, size: 18),
              label: const Text('Detach copy'),
              onPressed: () => chooseGroup(model.detach(id)),
            ),
          ] else if (usage)
            const Text('Original missing. Refresh or remove this link.'),
          if (canLink)
            OutlinedButton.icon(
              icon: const Icon(Icons.add_link, size: 18),
              label: const Text('Make linked copy'),
              onPressed: () => chooseGroup(model.link(id)),
            ),
          for (final original in originals) dependents(original),
          const Divider(height: 8),
        ],
      ),
    );
  }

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
            Text(
              blank
                  ? 'Add a heading or group, then choose Bind Python to connect your sketch to a function. Nothing runs while you design.'
                  : 'Select a field, form or result in either preview. Use Insert content in Layers to add text and groups.',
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
            if (model.layers.isNotEmpty)
              const Padding(
                padding: EdgeInsets.only(top: 12),
                child: Text(
                  'For screen-specific changes, open Style and choose Target filters.',
                ),
              ),
            for (final (i, layer) in model.layers.indexed)
              VisualStyle(
                scope: layer['scope'],
                rules: layer['rules'],
                ancestors: model.layers.take(i).toList(),
                onChange: (rules) =>
                    setState(() => model.style(layer['scope'], rules)),
              ),
          ],
        ),
      );
    final target = model.tools[block['target']]?['target'] as int?;
    final input = creating ? null : model.inputAt(selection);
    final groups = VisualGroups(model.complete);
    final VoidCallback? remove = groups.copies.containsKey(block['id'])
        ? null
        : () => setState(() {
            model.remove(block);
            selection = null;
            tab = 1;
          });
    final VoidCallback? duplicate = !model.duplicable(block)
        ? null
        : () => insert(block['kind'], copy: block);
    final actions = groupActions(block, groups, duplicate, remove);
    void visitTool(String tool) {
      final node = VisualDesign.flatten(model.visible)
          .where((b) => b['kind'] == 'tool' && b['target'] == tool)
          .firstOrNull;
      if (node != null) select(node['id']);
    }

    final resultKey = '${model.scope}/${block['target']}';
    final panel = VisualInspector(
      initialResultTarget: _resultTargets[resultKey] ?? 'shared',
      onResultTarget: (value) =>
          setState(() => _resultTargets[resultKey] = value),
      connections:
          !blank &&
              !creating &&
              unfinished == null &&
              const {'row', 'column'}.contains(block['kind'])
          ? OutlinedButton.icon(
              icon: const Icon(Icons.article_outlined),
              label: const Text('Copy group to page'),
              onPressed: () => createPage(group: block['id']),
            )
          : block['kind'] == 'draft'
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${block['signature']['name']} · ${block['signature']['result'] ?? "No return annotation"}',
                ),
                const Text(
                  'Simulated only. Bind to matching Python or create a typed stub to keep this form.',
                ),
                TextButton(
                  onPressed: sketchInputs,
                  child: const Text('Edit signature'),
                ),
                FilledButton(
                  onPressed: bind,
                  child: Text(
                    model.unboundForms.length > 1
                        ? 'Connect forms'
                        : 'Connect form',
                  ),
                ),
              ],
            )
          : block['kind'] == 'snapshot'
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Source · ${block["target"]}'),
                const Text(
                  'Shows the same loaded page and visible fields. Searching the original does not filter this view.',
                ),
                Wrap(
                  spacing: 6,
                  children: [
                    for (final view in VisualDesign.snapshotViews.entries)
                      ChoiceChip(
                        label: Text(view.value),
                        selected: block['view'] == view.key,
                        onSelected: (_) => setState(
                          () => model.update({...block, 'view': view.key}),
                        ),
                      ),
                  ],
                ),
                TextButton(
                  onPressed: () => visitTool(block['target']),
                  child: const Text('Show original result'),
                ),
              ],
            )
          : block['kind'] == 'tool'
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (!blank &&
                    !creating &&
                    unfinished == null &&
                    model.canShowSnapshot(block['target']))
                  MenuAnchor(
                    menuChildren: [
                      for (final view in VisualDesign.snapshotViews.entries)
                        MenuItemButton(
                          onPressed: () => chooseGroup(
                            model.addSnapshot(block['target'], view.key),
                          ),
                          child: Text('Add ${view.value.toLowerCase()} view'),
                        ),
                    ],
                    builder: (_, controller, child) => OutlinedButton.icon(
                      onPressed: () => controller.isOpen
                          ? controller.close()
                          : controller.open(),
                      icon: const Icon(Icons.add_to_photos_outlined),
                      label: const Text('Add second view'),
                    ),
                  ),
                _Connections(
                  model,
                  block['target'],
                  (link) =>
                      setState(() => model.prefill(block['target'], link)),
                  (source) => setState(() {
                    if (source == null) {
                      model.detachView(block['target']);
                    } else {
                      model.followView(block['target'], source);
                    }
                  }),
                  visitTool,
                  blank || creating ? null : editRefresh,
                ),
              ],
            )
          : null,
      key: ValueKey('$generation-${block['id']}'),
      block: block,
      ancestors: model.ancestors(block['id']),
      originalStyle: groups.originalStyle(block),
      tab: groups.nodes.values.any(
        (node) =>
            node['kind'] == 'tabs' &&
            VisualDesign.children(node)
                .any((child) => child['id'] == block['id']),
      ),
      field: !selectedResult && selection?.contains('/') == true
          ? selection!.split('/').last
          : null,
      reviewLayoutFirst: reviewFirst,
      stagedField:
          input != null && model.stagedFields[input.tool]?[input.name] != null,
      redoField: fieldUndo?.redo == true,
      onEditField: input == null
          ? null
          : reviewFirst
          ? () => review()
          : () => editInput(input),
      onUndoField: input != null && !model.dirty && fieldUndo?.input == input
          ? () => editInput(input, undo: fieldUndo)
          : null,
      onChange: (value) => setState(() => model.update(value)),
      onEditFunction: creating || target == null ? null : () => leave(target),
      onRemove: remove,
      onDuplicate: duplicate,
    );
    return Material(
      color: Colors.white,
      child: actions == null
          ? panel
          : LayoutBuilder(
              builder: (_, space) => Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  ConstrainedBox(
                    constraints: BoxConstraints(
                      maxHeight: space.maxHeight * .4,
                    ),
                    child: SingleChildScrollView(
                      primary: false,
                      child: actions,
                    ),
                  ),
                  Expanded(child: panel),
                ],
              ),
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (fieldDraft case final FieldDraft field) return editField(field);
    final blocks = model.preview;
    final block = VisualDesign.flatten(blocks)
        .where((b) => b['id'] == id)
        .firstOrNull;
    final tree = KeyedSubtree(key: layersKey, child: layers(blocks));
    final details = PreviewSizing(
      key: inspectorKey,
      read: () => previewKey.currentState?.selectedSize,
      child: inspector(block),
    );
    final result = block?['result'] as Data?;
    final key = '${model.scope}/${block?['target']}';
    final center = VisualPreview(
      resultFooter:
          result == null || result['view_source'] != null || selection != id
          ? null
          : (width, axes) => ResultScope(
              result: result,
              width: width,
              axes: axes,
              editing: _resultTargets[key] ?? 'shared',
              select: () => setState(() {
                _resultTargets[key] = width;
                if (!pinned) tab = 2;
              }),
            ),
      key: previewKey,
      blocks: blank ? sketchPreview(blocks) : blocks,
      layout: model.layout,
      selected: selection,
      onSelect: select,
      onMove: move,
      onMoveInto: drop,
      onResize: busy || block == null
          ? null
          : (key, changes) {
              if (busy || selection != key || block['id'] != key) return;
              final next = {...block};
              for (final axis in changes.entries) {
                for (final bound in ['min', 'max']) {
                  final property = '${bound}_${axis.key}';
                  if (axis.value == null) {
                    next.remove(property);
                  } else {
                    next[property] = axis.value;
                  }
                }
              }
              setState(() => model.update(next));
            },
      canMove: model.canMove,
      layers: model.layers,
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
              review();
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
            child: ExcludeFocus(
              excluding: busy,
              child: AbsorbPointer(
                absorbing: busy,
                // Spatial traversal can loop between a scrolling layer list
                // and scaled panes as focused controls scroll into view.
                child: FocusTraversalGroup(
                  policy: WidgetOrderTraversalPolicy(),
                  child: Column(
                    children: [
                      SizedBox(width: double.infinity, child: toolbar(blocks)),
                      const Divider(height: 1),
                      if (busy) const LinearProgressIndicator(),
                      if (problem ?? model.rejection ?? repairNotice
                          case final String notice)
                        Flexible(
                          flex: 1,
                          child: SingleChildScrollView(
                            child: _Notice(notice, error: true),
                          ),
                        ),
                      Expanded(
                        flex: 5,
                        child: pinned
                            ? Row(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  SizedBox(width: 220, child: tree),
                                  Expanded(
                                    child: Padding(
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 12,
                                      ),
                                      child: center,
                                    ),
                                  ),
                                  SizedBox(width: 292, child: details),
                                ],
                              )
                            : IndexedStack(
                                index: tab,
                                children: [tree, center, details],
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
        ),
      ),
    );
  }
}
