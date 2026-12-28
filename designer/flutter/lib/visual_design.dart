import 'dart:convert';

import 'projection.dart';
import 'visual_rules.dart';

/// The target comes from the current module, never from a canvas index.
typedef VisualInput = ({String tool, int target, String name, String control});

/// Edit only the sparse presentation. The source facts never travel back in
/// the change, and no synthetic sample can become a saved default.
class VisualDesign {
  VisualDesign(this.source) {
    if (source['version'] != 1 ||
        source['editable'] != true ||
        source['revision'] is! String ||
        source['scope'] is! String) {
      throw const FormatException('Refresh this module before designing it.');
    }
    final organization = source['organization'] as Data? ?? {};
    final initial = <String, dynamic>{
      'visual': source['design'],
      'organization': {
        'hidden': organization['hidden'] ?? <String>[],
        'groups': organization['groups'] ?? <String, String>{},
      },
      'layout': source['preference'] ?? 'inherit',
    };
    saved = jsonEncode(initial);
    draft = jsonDecode(saved);
    // This is a validated proposal. The saved version cannot be rendered.
    if (source['result_reset'] != null) {
      // The repair changes result settings only. Keep its membership as
      // the comparison point even while the repair forces a dirty draft.
      _repairBase = saved;
      saved = '';
    }
  }

  final Data source;
  late String saved;
  String? _repairBase;
  late Data draft;
  final past = <String>[], future = <String>[];
  String? editing, rejection;
  String get scope => source['scope'];
  List<Data> get layers => [
    for (final layer in source['appearance'] ?? const [])
      <String, dynamic>{
        'scope': layer['scope'],
        'rules': draft['appearance']?[layer['scope']] ?? layer['rules'],
      },
  ];
  static List<({Data node, int index})>? path(List<Data> nodes, String id) {
    for (final (index, node) in nodes.indexed) {
      final step = (node: node, index: index);
      if (node['id'] == id) return [step];
      final child = path(children(node), id);
      if (child != null) return [step, ...child];
    }
    return null;
  }

  // Disambiguate human labels on the selected path, including a block
  // named after a scope. Keep IDs out of the common unambiguous case.
  static List<Data> styleLayers(List<Data> scopes, Iterable<Data> nodes) {
    final labels = <String, int>{};
    String label(Data node) => node['label'] ?? node['id'];
    for (final name in [
      for (final scope in scopes) scope['scope'] as String,
      for (final node in nodes) label(node),
    ]) {
      labels[name] = (labels[name] ?? 0) + 1;
    }
    return [
      ...scopes,
      for (final node in nodes)
        if (node['style'] != null)
          {
            'scope': labels[label(node)] == 1
                ? label(node)
                : '${label(node)} (layer ${node['id']})',
            'rules': node['style'],
          },
    ];
  }

  List<Data> ancestors(String id) {
    final trail = path(complete, id);
    if (trail == null) return layers;
    return styleLayers(
      layers,
      trail.take(trail.length - 1).map((step) => step.node),
    );
  }

  void style(String name, Data values) => edit(() {
    final changed = (draft['appearance'] ??= <String, dynamic>{}) as Data;
    final original = (source['appearance'] as List).firstWhere(
      (row) => row['scope'] == name,
    )['rules'];
    if (jsonEncode(original) == jsonEncode(values)) {
      changed.remove(name);
    } else {
      changed[name] = values;
    }
    if (changed.isEmpty) draft.remove('appearance');
  });
  Data get tools => source['tools'];
  Data get results => source['results'] ?? <String, dynamic>{};
  Data get design => draft['visual'];
  List<Data> get blocks => (design['blocks'] as List).cast<Data>();
  List<String> get hidden =>
      (draft['organization']['hidden'] as List).cast<String>();
  bool get dirty => jsonEncode(draft) != saved;
  String get layout => switch (draft['layout']) {
    'grid' || 'stack' || 'sidebar' => draft['layout'],
    _ => source['layout'],
  };

  void edit(void Function() apply, {String? typing}) {
    rejection = null;
    final before = jsonEncode(draft);
    try {
      apply();
      final shown = members.toSet();
      for (final tool in stagedFields.keys) {
        if (!shown.contains(tool)) {
          draft = jsonDecode(before);
          rejection =
              'Save or undo staged field changes before excluding $tool.';
          return;
        }
      }
      for (final pair in resultSources.entries) {
        if (!shown.contains(pair.key) ||
            !shown.contains(pair.value) ||
            usesPrefill(pair.key) ||
            usesPrefill(pair.value) ||
            design['results'][pair.key] != null ||
            (design['results'][pair.value] as Data?)?.isNotEmpty != true) {
          draft = jsonDecode(before);
          rejection =
              'Detach the view on ${pair.key} first. It follows ${pair.value}.';
          return;
        }
      }
      for (final reader in shown) {
        if (results[reader]?['page_size'] != null &&
            !writers(reader).any(shown.contains)) {
          draft = jsonDecode(before);
          rejection = 'Keep a linked writer visible or exclude $reader first.';
          return;
        }
      }
      for (final b in flatten(blocks)) {
        if (b['kind'] == 'snapshot' && !canShowSnapshot(b['target'])) {
          draft = jsonDecode(before);
          rejection =
              'Remove the second view of ${b["target"]} before changing its fields, view type or connections.';
          return;
        }
        if (b['kind'] == 'tool' &&
            (b['variants'] as Data?)?.values.any((v) => v['visible'] != null) ==
                true &&
            !_manual(b)) {
          draft = jsonDecode(before);
          rejection = 'Reset target visibility on this form before changing its connections, success settings or navigation.';
          return;
        }
      }
    } catch (_) {
      draft = jsonDecode(before);
      rethrow;
    }
    if (before == jsonEncode(draft)) return;
    if (typing == null || typing != editing) {
      past.add(before);
      if (past.length > 80) past.removeAt(0);
    }
    editing = typing;
    future.clear();
  }

  void step({required bool redo}) {
    rejection = null;
    final from = redo ? future : past;
    if (from.isEmpty) return;
    (redo ? past : future).add(jsonEncode(draft));
    draft = jsonDecode(from.removeLast());
    editing = null;
  }

  String nextId(String prefix, Iterable<Data> used) {
    final ids = used.map((b) => b['id']).toSet();
    var n = 1;
    while (ids.contains('${prefix}_$n')) {
      n++;
    }
    return '${prefix}_$n';
  }

  List<String> get members {
    final order = <String>{
      ...(source['targets'] as List? ?? const []).whereType<String>(),
      ...tools.keys,
    };
    final groups = draft['organization']['groups'] as Map;
    final shown = _included(draft);
    if (groups.isEmpty) return order.where(shown.contains).toList();

    // Saved sections omit excluded tools. Rebuild in adaptive::sections
    // order, skipping hidden tools before grouping and curating afterwards.
    final omitted = hidden.toSet();
    final sections = <String?, List<String>>{};
    for (final id in order) {
      if (!tools.containsKey(id) || omitted.contains(id)) continue;
      (sections[groups[id]] ??= []).add(id);
    }
    return [
      for (final section in sections.values) ...section.where(shown.contains),
    ];
  }

  bool get curated => design['members'] != null;
  Set<String> _included(Data settings) {
    final only = (settings['visual']['members'] as List?)?.toSet();
    final hidden = (settings['organization']['hidden'] as List).toSet();
    return {
      for (final key in tools.keys)
        if (!hidden.contains(key) && (only == null || only.contains(key))) key,
    };
  }

  List<String> get excluded {
    final shown = _included(draft);
    return tools.keys.where((key) => !shown.contains(key)).toList();
  }

  // Compare qualified IDs, not labels or result record types. A hidden
  // writer may turn an automatic result back into a manual form and vice versa.
  List<String> membershipReview({bool returningToAutomatic = false}) {
    final baseline = saved.isEmpty ? _repairBase : saved;
    if (!returningToAutomatic && baseline == null) return [];
    final before = returningToAutomatic ? draft : jsonDecode(baseline!) as Data;
    return membershipEffects(
      previous: _included(before),
      next: returningToAutomatic
          ? (tools.keys.toSet()..removeAll(hidden))
          : _included(draft),
      wasCurated: before['visual']['members'] != null,
      curated: !returningToAutomatic && curated,
      results: results,
      returningToAutomatic: returningToAutomatic,
    );
  }

  // Undo and redo can affect a different module. Use only the qualified
  // IDs and reader links for the actual transaction in either direction.
  static List<String> membershipEffects({
    required Set<String> previous,
    required Set<String> next,
    required bool wasCurated,
    required bool curated,
    required Data results,
    bool returningToAutomatic = false,
  }) {
    final added = next.difference(previous);
    final removed = previous.difference(next);
    final notes = [
      if (!returningToAutomatic) ...[
        if (wasCurated != curated)
          curated
              ? 'Curated membership keeps new functions out until you include them.'
              : 'Automatic membership includes new eligible functions.',
        if (added.isNotEmpty) 'Added to this view\n${added.join("\n")}',
        if (removed.isNotEmpty) 'Removed from this view\n${removed.join("\n")}',
      ],
    ];
    if (added.isEmpty && removed.isEmpty) return notes;
    for (final reader in results.keys) {
      final links = _writers(results[reader]).toSet();
      if (links.isEmpty) continue;
      final was = previous.contains(reader)
          ? links.intersection(previous)
          : <String>{};
      final now = next.contains(reader) ? links.intersection(next) : <String>{};
      if (was.length == now.length && was.containsAll(now)) continue;
      final explicit = results[reader]['after'] != null;
      final changes = [
        if (was.isEmpty && now.isNotEmpty)
          explicit
              ? 'Opening the app can call $reader.'
              : 'Opening the app can read a list snapshot for $reader without calling the function.',
        if (now.isEmpty && was.isNotEmpty)
          'Automatic reads for $reader stop in this view.',
        if (now.isNotEmpty)
          'Refresh $reader after a successful submission to ${now.join(", ")}.',
        if (now.isNotEmpty && was.difference(now).isNotEmpty)
          'Stop refreshing $reader after ${was.difference(now).join(", ")}.',
      ];
      notes.add(changes.join(' '));
    }
    return notes;
  }

  void curate(bool enabled) => edit(() {
    if (enabled) {
      design['members'] = members;
    } else {
      design.remove('members');
    }
  });
  static const containers = {
    'row',
    'column',
    'card',
    'tabs',
    'group',
    'grid',
    'stack',
  };
  static List<Data> children(Data b) =>
      (b['children'] as List? ?? []).cast<Data>();
  static Iterable<Data> flatten(List<Data> items) sync* {
    for (final item in items) {
      yield item;
      yield* flatten(children(item));
    }
  }

  // Edits use the complete tree. Filtering hidden placements is display-only.
  List<Data> get complete {
    final remaining = members.toSet();
    final taken = <String>{};
    for (final b in flatten(blocks)) {
      taken.add(b['id']);
      if (b['kind'] == 'tool') remaining.remove(b['target']);
    }
    final out = <Data>[...blocks];
    for (final target in remaining) {
      final prefix = 'tool_${tools[target]['target']}';
      var n = 1;
      while (!taken.add('${prefix}_$n')) {
        n++;
      }
      out.add({'kind': 'tool', 'target': target, 'id': '${prefix}_$n'});
    }
    return out;
  }

  bool shown(Data b) => b['kind'] != 'tool' || members.contains(b['target']);
  List<Data> filtered(List<Data> items) => [
    for (final b in items)
      if (shown(b))
        {
          ...b,
          if (b.containsKey('children')) 'children': filtered(children(b)),
        },
  ];
  List<Data> get visible => filtered(complete);
  List<Data> get preview {
    // Match adaptive::sections before curated membership is applied. Resolve
    // again for unsaved exclusions so restoring a tool also restores its label.
    final groups = draft['organization']['groups'] as Map;
    final hidden = (draft['organization']['hidden'] as List).toSet();
    final labels = {
      for (final key in tools.keys)
        if (!hidden.contains(key) && groups[key] != null) groups[key],
    };
    var other = 'Other tools';
    while (labels.contains(other)) {
      other += ' +';
    }
    return visible
        .map((item) => _enrich(item, labels.isEmpty ? null : other))
        .toList();
  }

  VisualInput? inputAt(String? selection) {
    final path = selection?.split('/');
    if (path == null || path.length != 2) return null;
    final block = flatten(visible)
        .where((b) => b['id'] == path.first)
        .firstOrNull;
    if (block?['kind'] != 'tool') return null;
    final key = block!['target'] as String;
    final tool = tools[key];
    final field = (tool['fields'] as List)
        .where((f) => f['name'] == path.last)
        .firstOrNull;
    if (field == null ||
        tool['target'] is! int ||
        field['control'] is! String ||
        path.last
            .split('.')
            .any((part) => part.isEmpty || part.startsWith('_')))
      return null;
    return (
      tool: key,
      target: tool['target'] as int,
      name: path.last,
      control: field['control'] as String,
    );
  }

  // The same snapshot history restores a field and its surrounding layout.
  // Only sparse values and source identity go to the planner.
  Data get stagedFields => draft['_fields'] ?? const <String, dynamic>{};
  Data get _layout => {...draft}..remove('_fields');

  void stageField(
    VisualInput input,
    String revision,
    Data? values,
    Data presentation,
  ) => edit(() {
    final fields = draft['_fields'] ??= <String, dynamic>{};
    final edits = fields[input.tool] ??= <String, dynamic>{};
    if (values == null) {
      edits.remove(input.name);
      if (edits.isEmpty) fields.remove(input.tool);
      if (fields.isEmpty) draft.remove('_fields');
      return;
    }
    edits[input.name] = {
      'preview': presentation,
      'request': <String, dynamic>{
        'target': input.target,
        'control': input.control,
        'revision': revision,
        'name': input.name,
        'values': values,
      },
    };
  });

  // Editing temporarily overlays any already staged values.
  List<Data> fieldPreview(
    VisualInput input,
    Data presentation,
    Data overrides,
  ) {
    final result = preview;
    for (final block in flatten(result)) {
      if (block['kind'] != 'tool' || block['target'] != input.tool) continue;
      for (final field in block['form']['fields']) {
        if (field['name'] == input.name) {
          field['draft'] = overrides;
          for (final key in ['label', 'hint', 'rows']) {
            if (presentation.containsKey(key)) field[key] = presentation[key];
          }
        }
      }
    }
    return result;
  }

  bool _manual(Data item) {
    final target = item['target'];
    return tools[target]?['manual_visibility'] == true &&
        layout != 'sidebar' &&
        design['forms']?[target] == null &&
        !prefills.values.any((link) => link['target'] == target) &&
        !flatten(complete)
            .where((b) => b['kind'] == 'tabs')
            .any(
              (tab) => flatten(children(tab)).any((b) => b['id'] == item['id']),
            );
  }

  Data _enrich(Data item, String? other) {
    if (item['kind'] == 'reuse') return item;
    final key = item['target'];
    if (key == null)
      return {
        ...item,
        if (item.containsKey('children'))
          'children': children(item)
              .map((child) => _enrich(child, other))
              .toList(),
      };
    final tool = tools[key] as Data;
    final result = results[key];
    if (item['kind'] == 'snapshot') {
      return {
        ...item,
        'snapshot': {
          ...result as Data,
          'presentation': design['results']?[key] ?? <String, dynamic>{},
          'title': tool['title'],
        },
      };
    }
    return <String, dynamic>{
      ...item,
      if (_manual(item)) 'manual_visibility': true,
      if (source['form_options'] == true &&
          result == null &&
          tool['fields'].isNotEmpty)
        'options': design['forms']?[key] ?? <String, dynamic>{},
      'form': {
        ...tool,
        'id': key,
        if ((draft['organization']['groups'][key] ?? other)
            case final String group)
          'group': group,
        'description': tool['description'] ?? '',
        'fields': [
          for (final f in (tool['fields'] as List).cast<Data>())
            {
              ...f,
              'kind': inputKind(f),
              ...fieldHints(f),
              if (stagedFields[key]?[f['name']] case final Data staged) ...{
                ...staged['preview'] as Data,
                'draft': staged['request']['values'],
              },
              'choices': inputChoices(f),
              'default':
                  f['reference'] == true ||
                      (f['nullable'] == true && f['required'] == false)
                  ? null
                  : switch (inputKind(f)) {
                      'date' => '2026-01-17',
                      'time' => '09:15',
                      'datetime' => '2026-01-17T09:15',
                      'strings' => ['Example'],
                      'records' => const [],
                      'choice' => inputChoices(f).firstOrNull,
                      'bool' => false,
                      'float' || 'int' => 10,
                      _ => 'Example',
                    },
            },
        ],
      },
      if (result != null)
        'result': {
          ...result as Data,
          'presentation':
              design['results']?[resultSources[key] ?? key] ??
              <String, dynamic>{},
          if (resultSources.containsKey(key)) 'view_source': resultSources[key],
        },
    };
  }

  List<Data>? owner(List<Data> list, String id) {
    for (final b in list) {
      if (b['id'] == id) return list;
      final found = owner(children(b), id);
      if (found != null) return found;
    }
    return null;
  }

  List<Data>? slot(List<Data> root, String? parent) {
    if (parent == null) return root;
    final b = flatten(root).where((b) => b['id'] == parent).firstOrNull;
    if (b == null || !containers.contains(b['kind'])) return null;
    b['children'] ??= <Data>[];
    return children(b);
  }

  // Orders address immediate siblings by placement ID. A copied subtree
  // must follow its own children, not those in the original definition.
  static void remapOrder(Data node, Map<String, String> names) {
    final variants = node['variants'] as Data?;
    if (variants == null || names.isEmpty) return;
    for (final rule in variants.values.cast<Data>()) {
      if (rule['order'] case final List order) {
        rule['order'] = [for (final id in order) names[id] ?? id];
      }
    }
  }

  void arrange(List<Data> list) {
    final explicit = blocks.map((b) => b['id']).toSet();
    // Drop only an unchanged automatic suffix, after accounting for nested placements.
    final remaining = members.toSet();
    for (final b in list) {
      for (final child in flatten(children(b))) {
        if (child['kind'] == 'tool') remaining.remove(child['target']);
      }
    }
    int keep = 0;
    for (final (index, b) in list.indexed) {
      if (b['kind'] != 'tool' ||
          explicit.contains(b['id']) ||
          b.length > 3 ||
          remaining.firstOrNull != b['target'])
        keep = index + 1;
      if (b['kind'] == 'tool') remaining.remove(b['target']);
    }
    final next = list.take(keep).toList();
    // A shared removal or reparenting must retire the old reference in
    // the same undo step. Exclusion never removes a child from this tree.
    for (final node in flatten(next)) {
      final variants = node['variants'] as Data?;
      if (variants == null || !variants.values.any((v) => v['order'] != null))
        continue;
      final ids = children(node).map((child) => child['id']).toSet();
      for (final rule in variants.values.cast<Data>()) {
        if (rule['order'] case final List order) {
          final keep = order.where(ids.contains).toList();
          if (keep.isEmpty) {
            rule.remove('order');
          } else {
            rule['order'] = keep;
          }
        }
      }
      variants.removeWhere((key, value) => (value as Data).isEmpty);
      if (variants.isEmpty) node.remove('variants');
    }
    rejection = VisualGroups(next).check();
    if (rejection == null) design['blocks'] = next;
  }

  List<Data> fresh() => (jsonDecode(jsonEncode(complete)) as List).cast<Data>();

  // Check the complete subtree, including excluded writers that can be
  // restored later. A decorative stack cannot own an interactive layer.
  static bool canPlace(List<Data> root, String id, String? parent) {
    if (parent == null) return true;
    final item = flatten(root).where((b) => b['id'] == id).firstOrNull;
    if (item == null) return false;
    if (VisualGroups.hasVisibility(item) &&
        flatten(root).any((b) => b['id'] == parent && b['kind'] == 'tabs')) {
      return false;
    }
    final subtree = flatten([item]);
    if (subtree.any((b) => b['id'] == parent)) return false;
    final tool = subtree.any(
      (b) =>
          b['kind'] == 'tool' ||
          b['kind'] == 'draft' ||
          b['kind'] == 'snapshot',
    );
    if ((tool || subtree.any((b) => b['kind'] == 'reuse')) &&
        VisualGroups(root).ownersOf(parent).isNotEmpty)
      return false;
    if (!tool) return true;
    return !flatten(root)
        .where((b) => b['kind'] == 'stack')
        .any((stack) => flatten([stack]).any((b) => b['id'] == parent));
  }

  bool canMove(String id, String? parent) => canPlace(complete, id, parent);

  void move(String id, int gap, {String? parent}) {
    final list = fresh();
    final from = owner(list, id);
    final dest = slot(list, parent);
    if (from == null || dest == null) return;
    final item = from.firstWhere((b) => b['id'] == id);
    if (!canPlace(list, id, parent)) return;
    final shownItems = dest.where(shown).toList();
    if (gap < 0 || gap > shownItems.length) return;
    final i = shownItems.indexOf(item);
    if (i >= 0 && (i == gap || i + 1 == gap)) return;
    from.remove(item);
    dest.insert(
      gap == shownItems.length ? dest.length : dest.indexOf(shownItems[gap]),
      item,
    );
    edit(() => arrange(list));
  }

  // New copies sit beside the outermost shared parent so a linked group can
  // never acquire another link in its definition.
  String? link(String id) {
    final list = fresh(), groups = VisualGroups(list);
    if (!groups.canLink(id)) return null;
    final anchor = groups.ownersOf(id).firstOrNull?['id'] ?? id;
    final peers = owner(list, anchor)!;
    final key = nextId('reuse', groups.nodes.values);
    peers.insert(peers.indexWhere((node) => node['id'] == anchor) + 1, {
      'kind': 'reuse',
      'id': key,
      'target': id,
    });
    edit(() => arrange(list));
    return rejection == null ? key : null;
  }

  Data _clone(Data source, List<Data> used) {
    final copy = jsonDecode(jsonEncode(source)) as Data;
    final remap = <String, String>{};
    for (final node in flatten([copy])) {
      final id = nextId(node['kind'], used);
      remap[node['id']] = id;
      node['id'] = id;
      used.add(node);
    }
    // Links internal to the duplicated subtree follow its own original.
    for (final node in flatten([copy])) {
      remapOrder(node, remap);
      if (node['kind'] == 'reuse')
        node['target'] = remap[node['target']] ?? node['target'];
    }
    return copy;
  }

  String? detach(String id) {
    final list = fresh(), groups = VisualGroups(list);
    final link = groups.nodes[id];
    if (link == null ||
        link['kind'] != 'reuse' ||
        !groups.canLink(link['target']))
      return null;
    final detached = _clone(groups.resolve(link), groups.nodes.values.toList());
    final peers = owner(list, id)!;
    peers[peers.indexWhere((node) => node['id'] == id)] = detached;
    for (final node in flatten(list)) {
      remapOrder(node, {id: detached['id']});
    }
    edit(() => arrange(list));
    return rejection == null ? detached['id'] : null;
  }

  List<Data> get unboundForms =>
      flatten(blocks).where((b) => b['kind'] == 'draft').toList();
  Data? get unbound => unboundForms.firstOrNull;

  // A sketch lives only in local undo history until explicit binding.
  String sketchForm(
    Data signature, {
    String? after,
    String? id,
    bool add = false,
  }) {
    if (source['blank'] != true) throw StateError('Start with a sketch.');
    if (!add) {
      final current = id == null
          ? unbound
          : unboundForms.where((form) => form['id'] == id).firstOrNull;
      if (current != null) {
        update({...current, 'signature': signature});
        return current['id'];
      }
      if (id != null) {
        throw const FormatException('Select a current unbound form to edit.');
      }
    }
    return insert('draft', after: after, signature: signature);
  }

  bool duplicable(Data b) {
    final raw = flatten(complete).firstWhere((x) => x['id'] == b['id']);
    return !flatten([raw])
        .any((x) => x['kind'] == 'tool' || x['kind'] == 'draft');
  }

  String insert(
    String kind, {
    String? after,
    Data? signature,
    Data? copy,
    String? parent,
    int? gap,
  }) {
    final list = fresh();
    final used = flatten(list).toList();
    if (kind == 'reuse' && copy == null) {
      rejection = 'Use Make linked copy on a display group.';
      return after ?? '';
    }
    final id = nextId(kind, used);
    final peers = after == null ? null : owner(list, after);
    final dest = peers ?? slot(list, parent) ?? list;
    final shownItems = dest.where(shown).toList();
    final index = peers != null
        ? dest.indexWhere((b) => b['id'] == after) + 1
        : gap == null
        ? 0
        : gap >= shownItems.length
        ? dest.length
        : dest.indexOf(shownItems[gap]);
    final raw = copy == null
        ? null
        : used.firstWhere((x) => x['id'] == copy['id']);
    final item = <String, dynamic>{
      'id': id,
      'kind': kind,
      if (signature != null) 'signature': signature,
      if (kind == 'icon') 'icon': 'info',
      if ({'text', 'heading', 'label', 'help'}.contains(kind))
        'text': switch (kind) {
          'heading' => 'Heading',
          'label' => 'Label',
          'help' => 'Helpful tip',
          _ => 'Add instructions',
        },
    };
    if (raw != null) {
      if (!duplicable(raw)) return raw['id'];
      item.addAll(_clone(raw, used));
    }
    if (kind == 'draft' && signature == null) {
      throw const FormatException('Design the inputs before adding this form.');
    }
    dest.insert(index, item);
    if (kind == 'draft') {
      final parentId = flatten(list)
          .where((b) => children(b).contains(item))
          .firstOrNull?['id'];
      if (!canPlace(list, id, parentId)) {
        // Keep all entered fields. Place the form after the outer group
        // instead of inserting interactive content into a linked definition.
        dest.remove(item);
        final group = list.indexWhere(
          (node) => flatten([node]).any((b) => b['id'] == parentId),
        );
        list.insert(group < 0 ? list.length : group + 1, item);
      }
    }
    edit(() => arrange(list));
    return id;
  }

  void update(Data item) {
    final id = item['id'];
    final list = fresh();
    final peers = owner(list, id);
    if (peers == null) return;
    final idx = peers.indexWhere((b) => b['id'] == id);
    final raw = peers[idx];
    if (item['kind'] != raw['kind'] || item['target'] != raw['target']) return;
    final link = item['kind'] == 'tool' ? prefills[item['target']] : null;
    if (link != null) {
      final allowed = copyColumns(
        item['target'],
        item['result']?['presentation'],
      );
      if (!(link['fields'] as Map).values.every(allowed.contains)) {
        rejection = 'Disconnect prefill before changing Selection or hiding mapped fields.';
        return;
      }
    }
    peers[idx] = {
      for (final pair in item.entries)
        if (!{
              'form',
              'options',
              'result',
              'children',
              'manual_visibility',
              'snapshot',
            }.contains(pair.key) &&
            pair.value != null)
          pair.key: pair.value,
      if (raw.containsKey('children')) 'children': raw['children'],
    };
    edit(() {
      if (item['options'] case final Data options) {
        final settings = (design['forms'] ??= <String, dynamic>{}) as Data;
        if (options.isEmpty) {
          settings.remove(item['target']);
        } else {
          settings[item['target']] = options;
        }
        if (settings.isEmpty) design.remove('forms');
      }
      final value = item['result']?['presentation'] as Data?;
      if (value != null && !resultSources.containsKey(item['target'])) {
        final views = design['results'] as Data;
        if (value.isEmpty) {
          views.remove(item['target']);
        } else {
          views[item['target']] = value;
        }
      }
      if (jsonEncode(raw) != jsonEncode(peers[idx])) arrange(list);
    }, typing: item['text'] != raw['text'] ? id : null);
  }

  static const snapshotViews = {
    'table': 'Table',
    'cards': 'Cards',
    'list': 'List',
    'grid': 'Grid',
  };

  bool canShowSnapshot(String reader) {
    if (source['snapshots'] != true ||
        results[reader] == null ||
        !members.contains(reader) ||
        !writers(reader).any(members.contains) ||
        usesPrefill(reader) ||
        resultSources.containsKey(reader) ||
        resultSources.containsValue(reader))
      return false;
    final views = design['results']?[reader] as Data? ?? {};
    for (final view in [
      for (final key in ['shared', 'narrow', 'wide']) views[key],
      ...?(views['targets'] as Data?)?.values,
    ]) {
      final kind = view?['kind'] ?? 'auto';
      if (kind != 'auto' && !snapshotViews.containsKey(kind)) return false;
    }
    return true;
  }

  String? addSnapshot(String reader, String view) {
    if (!canShowSnapshot(reader) || !snapshotViews.containsKey(view))
      return null;
    final list = fresh();
    final used = flatten(list);
    final original = used.firstWhere(
      (b) => b['kind'] == 'tool' && b['target'] == reader,
    );
    final peers = owner(list, original['id'])!;
    final id = nextId('snapshot', used);
    peers.insert(peers.indexOf(original) + 1, <String, dynamic>{
      'kind': 'snapshot',
      'id': id,
      'target': reader,
      'view': view,
    });
    edit(() => arrange(list));
    return rejection == null ? id : null;
  }

  Data get resultSources => design['result_sources'] ?? <String, dynamic>{};

  bool usesPrefill(String id) =>
      prefills.containsKey(id) || prefills.values.any((p) => p['target'] == id);

  List<String> following(String source) => [
    for (final e in resultSources.entries)
      if (e.value == source) e.key,
  ];

  // Match only the ordered, public result shape. Reader settings, paging
  // and links to writers always stay with the original function.
  List<String> compatibleViews(String destination) {
    final result = results[destination];
    if (result == null ||
        usesPrefill(destination) ||
        resultSources.containsKey(destination) ||
        resultSources.containsValue(destination) ||
        !members.contains(destination))
      return [];
    String shape(Data row) => jsonEncode([
      row['columns'],
      [
        for (final f in row['fields'] ?? const []) [f['name'], f['kind']],
      ],
    ]);
    final expected = shape(result);
    return [
      for (final key in members)
        if (key != destination &&
            !usesPrefill(key) &&
            !resultSources.containsKey(key) &&
            results[key] != null &&
            (design['results'][key] as Data?)?.isNotEmpty == true &&
            shape(results[key]) == expected)
          key,
    ];
  }

  void followView(String destination, String source) {
    if (!compatibleViews(destination).contains(source)) {
      rejection =
          'Choose a visible reader with the same ordered fields and types.';
      return;
    }
    edit(() {
      design['results'].remove(destination);
      (design['result_sources'] ??= <String, dynamic>{})[destination] = source;
    });
  }

  void detachView(String destination) {
    final source = resultSources[destination];
    if (source == null) return;
    edit(() {
      design['results'][destination] = jsonDecode(
        jsonEncode(design['results'][source]),
      );
      resultSources.remove(destination);
      if (resultSources.isEmpty) design.remove('result_sources');
    });
  }

  Data get prefills => design['prefills'] ?? <String, dynamic>{};

  static List<String> _writers(Data? data) =>
      ((data?['after'] ?? data?['passive_after'] ?? const []) as List)
          .cast<String>();

  List<String> writers(String reader) => _writers(results[reader]);

  List<String> copyColumns(String reader, Data? views) {
    if (views == null ||
        views.length != 1 ||
        views['shared']?['kind'] != 'selection')
      return [];
    final fields = views['shared']['fields'] ?? results[reader]['columns'];
    return [
      for (final col in results[reader]['copy_columns'] ?? const [])
        if (fields.contains(col)) col,
    ];
  }

  void prefill(String reader, Data? mapping) => edit(() {
    if (mapping == null) {
      prefills.remove(reader);
      if (prefills.isEmpty) design.remove('prefills');
    } else {
      (design['prefills'] ??= <String, dynamic>{})[reader] = mapping;
    }
  });

  void exclude(String key) {
    if (!tools.containsKey(key)) return;
    if (members.contains(key)) {
      for (final link in prefills.entries) {
        if (key == link.key ||
            key == link.value['target'] ||
            !writers(link.key).any((w) => w != key && members.contains(w))) {
          rejection =
              'Disconnect prefill on ${link.key} before excluding this tool.';
          return;
        }
      }
    }
    edit(() {
      if (members.contains(key)) {
        if (curated) {
          design['members'].remove(key);
        } else {
          hidden.add(key);
        }
      } else {
        hidden.remove(key);
        if (curated && !design['members'].contains(key))
          design['members'].add(key);
      }
    });
  }

  void remove(Data item) {
    if (item['kind'] == 'tool') {
      exclude(item['target']);
      return;
    }
    final list = fresh();
    final peers = owner(list, item['id']);
    if (peers == null) return;
    final at = peers.indexWhere((b) => b['id'] == item['id']);
    final old = peers.removeAt(at);
    peers.insertAll(at, children(old));
    edit(() => arrange(list));
  }

  // The generator has exactly two roles. Retarget their references together
  // on a detached copy before asking the host to validate a renamed sketch.
  // Never infer renamed fields or rewrite labels, prose or user-entered text.
  Data collectionDraft(Data? previous, Data next) {
    if (previous == null) return draft;
    final replacements = {
      for (final role in ['writer', 'reader'])
        '${previous['path']}:${previous[role]}':
            '${next['path']}:${next[role]}',
    };
    String rename(String key) => replacements[key] ?? key;
    Data remap(Data table) => {
      for (final e in table.entries) rename(e.key): e.value,
    };
    final updated = jsonDecode(jsonEncode(draft)) as Data;
    final visual = updated['visual'] as Data;
    for (final item in flatten((visual['blocks'] as List).cast<Data>())) {
      if (item['kind'] == 'tool' || item['kind'] == 'snapshot')
        item['target'] = rename(item['target']);
    }
    if (visual['members'] case final List members) {
      visual['members'] = members.cast<String>().map(rename).toList();
    }
    if (visual['forms'] != null) visual['forms'] = remap(visual['forms']);
    if (updated['appearance'] case final Data rules) {
      if (rules.containsKey(previous['path']))
        rules[next['path']] = rules.remove(previous['path']);
    }
    if (visual['prefills'] case final Data links) {
      visual['prefills'] = remap(links);
      for (final link in links.values) {
        link['target'] = rename(link['target']);
      }
    }
    if (visual['result_sources'] case final Data linked) {
      visual['result_sources'] = {
        for (final e in linked.entries) rename(e.key): rename(e.value),
      };
    }
    visual['results'] = remap(visual['results']);
    final org = updated['organization'] as Data;
    org['hidden'] = (org['hidden'] as List).cast<String>().map(rename).toList();
    org['groups'] = remap(org['groups']);
    return updated;
  }

  Data? _displayedField(String tool, String name) {
    final field =
        stagedFields[tool]?[name]?['preview'] ??
        (tools[tool]?['fields'] as List? ?? const [])
            .where((f) => f['name'] == name)
            .firstOrNull;
    if (field == null) return null;
    return {
      for (final key in ['label', 'hint', 'rows']) key: field[key],
    };
  }

  /// Compare only editable settings. Never include signatures, samples,
  /// approval IDs or implementation text in the presentation diff.
  String compareLayout(VisualDesign disk) {
    final changes = StringBuffer();
    void compare(String path, dynamic before, dynamic after) {
      if (before is Map && after is Map) {
        for (final key in {...before.keys, ...after.keys}) {
          compare(path.isEmpty ? key : '$path / $key', before[key], after[key]);
        }
        return;
      }
      if (before is List && after is List && before.length == after.length) {
        for (var i = 0; i < before.length; i++) {
          compare('$path [${i + 1}]', before[i], after[i]);
        }
        return;
      }
      if (before == after) return;
      changes.writeln(path);
      changes.writeln(
        '  Disk   ${before == null ? "unset" : jsonEncode(before)}',
      );
      changes.writeln(
        '  Draft  ${after == null ? "unset" : jsonEncode(after)}',
      );
    }

    Data settings(VisualDesign m) => {
      ...m._layout,
      for (final tool in stagedFields.keys)
        for (final name in stagedFields[tool].keys)
          '$tool / $name': m._displayedField(tool, name),
      'appearance': {
        for (final layer in m.layers) layer['scope']: layer['rules'],
      },
      'Resolved layout': m.layout,
      'tools': m.source['targets'],
    };
    compare('', settings(disk), settings(this));
    return changes.isEmpty
        ? 'No differences in editable layout settings.'
        : changes.toString();
  }

  /// Copy only explicitly placed controls. Automatic siblings may appear in
  /// the module at any time and must never become endpoints by accident.
  bool get placedForms => flatten(
    blocks,
  ).any((b) => b['kind'] == 'tool' && shown(b) && results[b['target']] == null);

  bool get placedReader =>
      flatten(blocks)
          .any((b) => b['kind'] == 'tool' && results[b['target']] != null);

  // Saving the automatic order is a layout edit. It must never grant
  // permission to create a page or include any other discovered functions.
  bool get canPinPair {
    if (placedForms && placedReader ||
        members.length != 2 ||
        scope.contains('/'))
      return false;
    final pair = complete;
    if (flatten(pair)
            .where((b) => b['kind'] == 'tool' && results[b['target']] != null)
            .length !=
        1)
      return false;
    try {
      _pageNodes(pair);
      return VisualGroups(pair).check() == null;
    } on FormatException {
      return false;
    }
  }

  void pinPair() {
    if (!canPinPair) return;
    final pair = fresh();
    edit(() => design['blocks'] = pair);
  }

  Data _pageTable(String key, String name, List<Data> placements) {
    final shape = results[key];
    final linked = shape['after'] == null
        ? _writers(shape).where(members.contains).toList()
        : _writers(shape);
    final views = design['results']?[key] as Data?;
    if (views != null &&
        views.entries.any((entry) {
          if (!const {'shared', 'narrow', 'wide'}.contains(entry.key))
            return true;
          final view = entry.value as Data;
          return !const {
                null,
                'auto',
                'cards',
                'table',
              }.contains(view['kind']) ||
              view.keys.any(
                (k) =>
                    !const {'kind', 'fields', 'title', 'subtitle'}.contains(k),
              );
        })) {
      throw const FormatException(
        'Copy automatic, table or cards layouts with fields, title and subtitle. Reset other result options first.',
      );
    }
    final toolsPlaced = placements.where((b) => b['kind'] == 'tool');
    final columns = (shape['columns'] as List? ?? const []).cast<String>();
    if (toolsPlaced.length != 2 ||
        linked.length != 1 ||
        !toolsPlaced.any(
          (b) => b['target'] == linked.single && results[linked.single] == null,
        ) ||
        shape['page_size'] != null ||
        (shape['filters'] as List? ?? []).isNotEmpty ||
        (tools[key]['fields'] as List).isNotEmpty ||
        columns.isEmpty) {
      throw const FormatException(
        'Place one form and its unfiltered list reader. Connect them with Refresh connections and save first. A public page calls the reader on opening.',
      );
    }
    return {
      'kind': 'table',
      'target': {'path': scope, 'name': name},
      'columns': columns,
      'page_size': 20,
      'refresh_every': null,
      'refresh_on': '${tools[linked.single]['name']}_form',
    };
  }

  Data formPage() {
    if (dirty ||
        scope.contains('/') ||
        source['blank'] == true ||
        source['unfinished'] != null ||
        !placedForms) {
      throw const FormatException(
        'Save a complete root module with a placed form first.',
      );
    }
    return _pageNodes(blocks);
  }

  Data _pageNodes(List<Data> placements, {List<Data>? all}) {
    final placed = all ?? flatten(placements).toList();
    final nodes = <Data>[];
    final connected = placed.any(
      (b) => b['kind'] == 'tool' && results[b['target']] != null,
    );
    for (final block in placements) {
      if (const {'row', 'column'}.contains(block['kind'])) {
        if (children(block).isEmpty ||
            block.keys.any(
              (k) => !const {'kind', 'id', 'children'}.contains(k),
            )) {
          throw const FormatException(
            'Only plain, nonempty rows and columns can be copied. Reset extra layout options first.',
          );
        }
        nodes.add({
          ..._pageNodes(children(block), all: placed),
          'kind': block['kind'],
        });
        continue;
      }
      if (block['kind'] != 'tool') {
        nodes.add(_literalSection(block));
        continue;
      }
      final key = block['target'];
      final name = tools[key]?['name'];
      if (!shown(block) ||
          name is! String ||
          key != '$scope:$name' ||
          usesPrefill(key) ||
          resultSources.containsKey(key) ||
          (design['forms']?[key] != null &&
              (!connected || design['forms'][key]['confirmation'] != null)) ||
          block.keys.any((k) => !const {'kind', 'id', 'target'}.contains(k))) {
        throw const FormatException(
          'Copy only visible placements. Reset extra settings or keep this layout in the module. The new page cannot carry over confirmation, prefill or linked views.',
        );
      }
      if (results[key] != null) {
        nodes.add(_pageTable(key, name, placed));
        continue;
      }
      final tool = tools[key];
      if (connected &&
          (tool['fields'] as List).any(
            (f) =>
                f['reference'] == true ||
                (f['name'] as String).split('.').length > 2 ||
                f['control'] == 'repeatable_record',
          )) {
        throw const FormatException(
          'Choose scalar inputs or one level of record fields without reference pickers.',
        );
      }
      final options = design['forms']?[key];
      final caption = tool['button_saved'] == true ? tool['button'] : null;
      if (tool['button_saved'] == true &&
          (caption is! String || caption.trim().isEmpty)) {
        throw const FormatException(
          'Check the saved button caption before copying this form.',
        );
      }
      nodes.add({
        'kind': 'form',
        'target': {'path': scope, 'name': name},
        'binding': '${name}_form',
        'button': caption,
        'clear_on_success': options?['clear_on_success'] ?? <String>[],
        'focus_on_success': options?['focus_on_success'],
      });
    }
    return {'kind': 'column', 'children': nodes};
  }

  /// Lower only the literal subset supported by the ordinary page planner.
  /// The canvas stays intact until the author approves the generated Python.
  Data pageSketch({String? group}) {
    if (group != null) {
      final selected = flatten(blocks)
          .where((b) => b['id'] == group)
          .firstOrNull;
      if (selected == null ||
          !const {'row', 'column'}.contains(selected['kind'])) {
        throw const FormatException(
          'Choose a row or column from the current layout.',
        );
      }
      // Work from the full layer so we cannot silently publish hidden tools.
      return {
        'kind': 'column',
        'children': [_literalSection(selected)],
      };
    }
    if (source['blank'] != true || blocks.isEmpty) {
      throw const FormatException(
        'Start with a heading or paragraph on a blank canvas.',
      );
    }
    if (!{'stack', 'inherit'}.contains(draft['layout']) ||
        draft['appearance'] != null) {
      throw const FormatException(
        'Use inherited or stacked layout and reset appearance before creating a Python page.',
      );
    }
    return {'kind': 'column', 'children': blocks.map(_literalSection).toList()};
  }

  static Data _literalSection(Data b) {
    final kind = b['kind'];
    final group = kind == 'row' || kind == 'column';
    if (!group && kind != 'heading' && kind != 'text') {
      throw FormatException(
        'A $kind layer needs a visual layout. Choose a section with only headings, paragraphs, rows and columns.',
      );
    }
    final allowed = {'id', 'kind', if (group) 'children' else 'text'};
    if (b.keys.any((k) => !allowed.contains(k))) {
      throw FormatException(
        'Reset additional properties on ${b["id"]} to avoid losing presentation choices.',
      );
    }
    if (group && children(b).isEmpty) {
      throw FormatException(
        'Add content to the empty $kind before creating the page.',
      );
    }
    if (!group && (b['text'] as String).trim().isEmpty) {
      throw const FormatException(
        'Fill in each heading and paragraph before creating the page.',
      );
    }
    return {
      'kind': kind,
      if (group)
        'children': children(b).map(_literalSection).toList()
      else
        'text': b['text'],
      if (kind == 'heading') 'level': 1,
    };
  }

  Data proposal() => {
    'op': 'adaptive_layout',
    'scope': scope,
    'visual_revision': source['revision'],
    'order': source['order'] ?? <int>[],
    ..._layout,
    if (stagedFields.isNotEmpty)
      'shared_fields': [
        for (final tool in stagedFields.values)
          for (final field in tool.values) field['request'],
      ],
  };
}

/// Links stay shallow in the draft. The original owns every child, including
/// excluded placements. Only the two inert previews need expanded nodes.
class VisualGroups {
  VisualGroups(this.tree) {
    for (final node in VisualDesign.flatten(tree)) {
      nodes[node['id']] = node;
      if (node['kind'] == 'reuse') {
        (copies[node['target']] ??= <Data>[]).add(node);
      }
    }
  }

  final List<Data> tree;
  final nodes = <String, Data>{};
  final copies = <String, List<Data>>{};

  bool canLink(String id) {
    final node = nodes[id];
    return node != null &&
        VisualDesign.containers.contains(node['kind']) &&
        !VisualDesign.flatten([node]).any(
          (b) =>
              b['kind'] == 'tool' ||
              b['kind'] == 'draft' ||
              b['kind'] == 'reuse' ||
              b['kind'] == 'snapshot',
        );
  }

  Iterable<Data> ownersOf(String id) sync* {
    for (final node in nodes.values) {
      if (copies.containsKey(node['id']) &&
          VisualDesign.flatten([node]).any((child) => child['id'] == id))
        yield node;
    }
  }

  Data? originalStyle(Data node) {
    if (node['kind'] != 'reuse') return null;
    final source = nodes[node['target']];
    if (source == null || source['style'] == null) return null;
    return {
      'scope':
          'Original ${source['label'] ?? source['id']} (layer ${source['id']})',
      'rules': source['style'],
    };
  }

  Data resolve(Data link) => {
    ...nodes[link['target']]!,
    if (link['style'] case final Data local)
      'style': linkedRules(nodes[link['target']]!['style'] ?? {}, local),
    for (final key in [
      'id',
      'label',
      'padding',
      'flex',
      'min_width',
      'max_width',
      'min_height',
      'max_height',
    ])
      if (link.containsKey(key)) key: link[key],
  };

  static bool hasVisibility(Data child) =>
      (child['variants'] as Data?)?.values.any(
        (rule) => rule['visible'] != null,
      ) ==
      true;

  String? check({bool projected = false}) {
    if (!copies.keys.every(canLink)) {
      return 'Detach linked copies first. Originals must remain display-only groups without tools or other links.';
    }
    int count = 0;
    String? visit(List<Data> items, int depth) {
      for (final item in items) {
        // The preview also contains inferred tools outside the saved tree.
        if (!projected || item['kind'] != 'tool') count++;
        if (depth > 12 || count > 512) {
          return 'Keep the layout within 12 levels and 512 layers, including linked content.';
        }
        final node = item['kind'] == 'reuse' ? resolve(item) : item;
        if (item['kind'] == 'reuse') {
          final problem = linkedConflict(
            nodes[item['target']]!['style'] ?? {},
            item['style'] ?? {},
          );
          if (problem != null)
            return 'Copy ${item['label'] ?? item['id']}: $problem';
          for (final axis in ['width', 'height']) {
            if ((node['min_$axis'] ?? 0) > (node['max_$axis'] ?? 4096))
              return 'Check $axis limits on the original and its linked copy.';
          }
        }
        if (node['kind'] == 'tabs' &&
            VisualDesign.children(node).any(hasVisibility)) {
          return 'Wrap content with target visibility in a column before moving it into tabs.';
        }
        final error = visit(VisualDesign.children(node), depth + 1);
        if (error != null) return error;
      }
      return null;
    }

    return visit(tree, 1);
  }

  List<Data> display() {
    if (copies.isEmpty) return tree;
    // Do not follow an invalid reference even in a stale projection.
    final error = check(projected: true);
    Data expand(Data item, [String? prefix]) {
      final link = item['kind'] == 'reuse';
      if (link && error != null) {
        return {'id': item['id'], 'kind': 'help', 'text': error};
      }
      final node = link ? resolve(item) : item;
      return {
        ...node,
        if (prefix != null) 'id': '$prefix/${node['id']}',
        if (link) 'linked': true,
        if (node.containsKey('children'))
          'children': <Data>[
            for (final child in VisualDesign.children(node))
              expand(child, link ? node['id'] : prefix),
          ],
      };
    }

    return tree.map((b) => expand(b)).toList();
  }
}

/// Project inert controls without copying the proposed stub's values, file
/// name or field defaults. The editable tree still holds an unbound layer.
List<Data> sketchPreview(List<Data> blocks) {
  Data input(Data spec) {
    final required = spec['initial']['kind'] == 'required';
    final choices =
        spec['choices'] ??
        (spec['kind'] == 'bool' && required ? ['true', 'false'] : null);
    return {
      'name': spec['name'],
      'label': spec['name'],
      'kind': choices == null ? spec['kind'] : 'choice',
      if (choices != null) 'choices': choices,
      'required': required,
    };
  }

  return [
    for (final b in blocks)
      if (b['kind'] == 'draft')
        {
          for (final pair in b.entries)
            if (pair.key != 'signature') pair.key: pair.value,
          'kind': 'tool',
          'form': {
            'id': b['id'],
            'title': b['signature']['name'],
            'description': 'Unbound form',
            'button': 'Submit',
            'fields': [for (final f in b['signature']['fields']) input(f)],
            if (b['signature']['result'] case final String type) ...{
              'scalar_result': true,
              'result_label': 'Result · $type',
              'result_hint': 'Connect Python to run this form.',
            },
          },
        }
      else if (b.containsKey('children'))
        {...b, 'children': sketchPreview(VisualDesign.children(b))}
      else
        b,
  ];
}
