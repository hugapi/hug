import 'dart:convert';

import 'projection.dart';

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
  }

  final Data source;
  late String saved;
  late Data draft;
  final past = <String>[], future = <String>[];
  String? editing;
  String get scope => source['scope'];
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
    final before = jsonEncode(draft);
    try {
      apply();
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
    final names = <String>{};
    if ((draft['organization']['groups'] as Map).isNotEmpty)
      for (final section in (source['sections'] as List? ?? [])) {
        for (final name in section['names']) {
          names.add('$scope:$name');
        }
      }
    for (final id in (source['targets'] as List? ?? [])) {
      if (id is String) names.add(id);
    }
    names.addAll(tools.keys);
    return names
        .where((name) => tools.containsKey(name) && !hidden.contains(name))
        .toList();
  }

  /// Unplaced eligible tools stay automatic. Keep their IDs stable even
  /// while inserting and removing siblings.
  List<Data> get visible {
    final remaining = members.toSet();
    final out = <Data>[];
    for (final b in blocks) {
      if (b['kind'] != 'tool' || remaining.remove(b['target'])) out.add(b);
    }
    final taken = blocks.map((b) => b['id']).toSet();
    for (final target in remaining) {
      final prefix = 'tool_${tools[target]['target']}';
      var n = 1;
      while (!taken.add('${prefix}_$n')) {
        n++;
      }
      final id = '${prefix}_$n';
      out.add({'kind': 'tool', 'target': target, 'id': id});
    }
    return out;
  }

  List<Data> get preview => visible.map((item) {
    final key = item['target'];
    if (key == null) return item;
    final tool = tools[key] as Data;
    final result = results[key];
    return <String, dynamic>{
      ...item,
      'form': {
        ...tool,
        'id': key,
        'description': tool['description'] ?? '',
        'fields': [
          for (final f in (tool['fields'] as List).cast<Data>())
            {
              ...f,
              'kind': inputKind(f),
              'choices': f['choices'] ?? <String>[],
              'default': switch (inputKind(f)) {
                'strings' => ['Example'],
                'choice' => (f['choices'] as List?)?.firstOrNull,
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
          'presentation': design['results']?[key] ?? <String, dynamic>{},
        },
    };
  }).toList();

  /// Preserve the automatic suffix. A heading above the first form only
  /// needs one content block, never a snapshot of every discovered function.
  void arrange(List<Data> order) {
    final rest = members.toSet();
    int keep = 0;
    for (var i = 0; i < order.length; i++) {
      final item = order[i];
      if (item['kind'] != 'tool') {
        keep = i + 1;
        continue;
      }
      if (item['target'] != rest.first ||
          blocks.any((b) => b['id'] == item['id']))
        keep = i + 1;
      rest.remove(item['target']);
    }
    // A hidden placement retains its slot when visible siblings move.
    final next = order.take(keep).toList();
    for (final (index, b) in blocks.indexed) {
      if (hidden.contains(b['target']))
        next.insert(index.clamp(0, next.length), b);
    }
    design['blocks'] = next;
  }

  void move(String id, int gap) {
    final list = visible;
    final from = list.indexWhere((b) => b['id'] == id);
    if (from < 0 ||
        gap < 0 ||
        gap > list.length ||
        gap == from ||
        gap == from + 1)
      return;
    final item = list.removeAt(from);
    list.insert(from < gap ? gap - 1 : gap, item);
    edit(() => arrange(list));
  }

  String insert(String kind, {String? after, Data? copy}) {
    final list = visible;
    final id = nextId(kind, [...blocks, ...list]);
    final index = after == null
        ? 0
        : list.indexWhere((b) => b['id'] == after) + 1;
    list.insert(index, {
      'id': id,
      'kind': kind,
      if (kind != 'spacer')
        'text':
            copy?['text'] ??
            (kind == 'heading' ? 'Heading' : 'Add instructions'),
    });
    edit(() => arrange(list));
    return id;
  }

  void update(Data item) {
    final id = item['id'];
    if (item['kind'] == 'tool') {
      final value = item['result']?['presentation'] as Data?;
      if (value == null) return;
      edit(() {
        final views = design['results'] as Data;
        if (value.isEmpty) {
          views.remove(item['target']);
        } else {
          views[item['target']] = value;
        }
      });
    } else {
      edit(
        () => blocks.firstWhere((b) => b['id'] == id)['text'] = item['text'],
        typing: id,
      );
    }
  }

  void exclude(String key) {
    if (!tools.containsKey(key)) return;
    edit(() {
      if (hidden.contains(key)) {
        hidden.remove(key);
      } else {
        hidden.add(key);
      }
    });
  }

  void remove(Data item) {
    if (item['kind'] == 'tool') {
      exclude(item['target']);
      return;
    }
    edit(() => blocks.removeWhere((b) => b['id'] == item['id']));
  }

  Data proposal() => {
    'op': 'adaptive_layout',
    'scope': scope,
    'visual_revision': source['revision'],
    'order': source['order'] ?? <int>[],
    ...draft,
  };
}
