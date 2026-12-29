part of 'pages.dart';

/// Local only until the whole module is reviewed. Keep destination identity
/// separate from the page's position so text input survives reordering.
class _Destination {
  _Destination(this.ordinal);
  final int ordinal;
  String label = '', name = '', route = '', body = '';
  String get slug {
    final key = label
        .toLowerCase()
        .replaceAll(RegExp('[^a-z0-9]+'), '_')
        .replaceAll(RegExp(r'^_|_$'), '');
    return key.isEmpty ? 'page_$ordinal' : key;
  }

  String get path => route.isEmpty ? '/${slug.replaceAll('_', '-')}' : route;
  String get function => name.isEmpty ? 'show_$slug' : name;
  Data page(String file, List<Data> placed) => {
    'kind': 'create_page',
    'path': file,
    'name': function,
    'route': path,
    'root': {
      'kind': 'column',
      'children': [
        {
          'kind': 'heading',
          'level': 1,
          'text': _required(label, 'a destination label'),
        },
        if (body.trim().isNotEmpty) {'kind': 'text', 'text': body},
        ...placed,
      ],
    },
  };
}

class _NavigationSketch {
  _NavigationSketch({required this.ordinary});
  final bool ordinary;
  bool get separated => placement['form'] != placement['table'];
  String home = 'Home';
  int serial = 0;
  final destinations = <_Destination>[];
  _Destination? selected;
  // Destinations keep their identity through title and order changes.
  // Sketch children have fixed positions. Ordinary form and table slots
  // can shift as the author adds an introduction or removes a control.
  final placement = <Object, _Destination>{};
  List<Data> content(Data root, _Destination? page) => [
    for (final entry in _items(root['children']).indexed)
      if (placement[ordinary ? entry.$2['kind'] : entry.$1] == page) entry.$2,
  ];
  Data first(Data root) {
    if (placement.isEmpty) return root;
    final children = content(root, null);
    if (children.isEmpty)
      throw const FormatException(
        'Keep at least one canvas item on the first page.',
      );
    return {...root, 'children': children};
  }

  String? limit(_Draft draft) {
    if (draft.promotion != null)
      return 'Keep the copied form and its table on one page. Add navigation after saving.';
    if (draft.actor != null || draft.kind != 'create')
      return 'Use a new public page without an access provider.';
    if (draft.writer != null &&
        draft.reader != null &&
        separated &&
        draft.table.binding.isNotEmpty) {
      return 'Keep a connected form and table on the same page.';
    }
    final targets = _items(draft.catalog['targets']);
    final tools = [draft.writer, draft.reader];
    if (draft.sketchHasControls) {
      final candidates = draft.sources;
      for (final node in _items(draft.sketchRoot!['children'])) {
        if (node['kind'] != 'form') continue;
        final target = node['target'];
        final matching = candidates.where(
          (s) => s['name'] == target['name'] && s['file'] == target['path'],
        );
        if (matching.length != 1)
          return 'Reopen the project to check the source for each copied form.';
        tools.add(matching.single);
      }
    }
    for (final tool in tools) {
      if (tool == null) continue;
      final fields = _names(tool['fields']);
      if (tool['has_private_input'] != false ||
          (fields.length == 1 && fields.single == 'request') ||
          targets.any(
            (s) =>
                s['file'] == tool['file'] && _names(s['surfaces']).isNotEmpty,
          )) {
        return 'Linked pages require public functions from a sibling module without registered routes.';
      }
    }
    if (draft.reader case final Data reader) {
      if (_names(reader['filters']).isNotEmpty ||
          _names(reader['table_columns']).isEmpty) {
        return 'For linked pages choose an unfiltered reader with declared public record columns.';
      }
    }
    return null;
  }

  Data changes(_Draft draft, Data root) {
    if (destinations.isEmpty) return {};
    final problem = limit(draft);
    if (problem != null) throw FormatException(problem);
    return {
      if (draft.writer != null ||
          draft.reader != null ||
          draft.sketchHasControls)
        'include_controls': true,
      'siblings': [
        for (final page in destinations)
          page.page(draft.filename, content(root, page)),
      ],
      'navigation': [
        [_required(home, 'a label for the first page'), draft.route],
        for (final page in destinations) [page.label, page.path],
      ],
    };
  }
}

extension _SketchLinks on _EditorState {
  List<Widget> _controlMoves(
    _Destination current,
    String Function(_Destination) label,
  ) {
    final nav = d.links;
    if (d.writer == null && d.reader == null) return [];
    List<Widget> move(String title, List<String> roles) => [
      check(title, nav.placement[roles.first] == current, (on) {
        for (final role in roles) {
          if (on) {
            nav.placement[role] = current;
          } else {
            nav.placement.remove(role);
          }
        }
      }),
      if (nav.placement[roles.first] case final _Destination owner)
        Text('On ${label(owner)}')
      else
        Text('On ${nav.home}'),
    ];
    return [
      _heading('Move controls here'),
      const Text(
        'Uncheck to return to the first page. Removing this destination also returns its controls.',
      ),
      if (d.reader != null)
        const Text(
          'Opening the page with the table calls its reader. Forms run only on submission.',
        ),
      if (d.table.binding.isNotEmpty)
        ...move('Move connected form and table', ['form', 'table'])
      else ...[
        if (d.writer != null)
          ...move('Move form · ${d.writer!['name']}', ['form']),
        if (d.reader != null)
          ...move('Move table · ${d.reader!['name']}', ['table']),
      ],
    ];
  }

  List<Widget> controlPreview(Data node) {
    final target = node['target'];
    final source = d.sources
        .where(
          (s) => s['file'] == target['path'] && s['name'] == target['name'],
        )
        .firstOrNull;
    final inputs = _names(source?['success_inputs']);
    final clear = _names(node['clear_on_success']);
    final interval = node['refresh_every'];
    return [
      Text(target['path']),
      if (node['kind'] == 'form') ...[
        if (inputs.isNotEmpty) Text('Inputs · ${inputs.join(', ')}'),
        FilledButton(
          onPressed: null,
          child: Text(node['button'] ?? defaultCaption(target['name'])),
        ),
        if (clear.isNotEmpty) Text('Clear on success · ${clear.join(', ')}'),
        if (node['focus_on_success'] != null)
          Text('Focus on success · ${node['focus_on_success']}'),
      ] else ...[
        Text('Columns · ${_names(node['columns']).join(', ')}'),
        Text('Rows per page · ${node['page_size']}'),
        if (interval != null && interval != '')
          Text('Refresh every $interval seconds'),
        if (node['refresh_on'] != null)
          Text('Refresh after ${node['refresh_on']}.success'),
      ],
    ];
  }

  List<Widget> links() {
    final nav = d.links;
    final pages = nav.destinations;
    final root = d.root(preview: true);
    final problem = nav.limit(d);
    final homeItems = nav.content(root, null);
    final current = nav.selected;
    final route = current?.path ?? d.route;
    String label(_Destination p) =>
        p.label.trim().isEmpty ? 'Page ${p.ordinal}' : p.label;
    return [
      _heading('Navigation'),
      if (problem != null) _banner(problem, error: pages.isNotEmpty),
      if (pages.isEmpty && problem == null)
        const Text(
          'Add another public page and link both pages in the same Python file.',
        )
      else if (pages.isNotEmpty) ...[
        const Text(
          'Try the links here. Saving creates public routes and a shared navigation menu. This preview does not read data or submit forms.',
        ),
        input('First page label', nav.home, (v) => update(() => nav.home = v)),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: [
            ChoiceChip(
              label: Text(nav.home.isEmpty ? 'First page' : nav.home),
              selected: current == null,
              onSelected: (_) => update(() => nav.selected = null),
            ),
            for (final page in pages)
              ChoiceChip(
                label: Text(label(page)),
                selected: current == page,
                onSelected: (_) => update(() => nav.selected = page),
              ),
          ],
        ),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: Text(
            'Preview · $route',
            style: Theme.of(context).textTheme.labelLarge,
          ),
        ),
        if (current == null)
          for (final layer in _layers({...root, 'children': homeItems}))
            _sketchLayer(layer)
        else ...[
          Text(
            label(current),
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          if (current.body.isNotEmpty) Text(current.body),
          for (final (index, node) in nav.content(root, current).indexed)
            for (final layer in _layers(node, [
              index + (current.body.trim().isEmpty ? 1 : 2),
            ]))
              _sketchLayer(layer),
          const Divider(),
          input(
            'Destination title',
            current.label,
            (v) => update(() => current.label = v),
            key: (current, 'label'),
          ),
          input(
            'Page text',
            current.body,
            (v) => update(() => current.body = v),
            key: (current, 'text'),
            multiline: true,
          ),
          if (nav.ordinary)
            ..._controlMoves(current, label)
          else if (_items(root['children']).length > 1) ...[
            _heading('Move canvas items here'),
            const Text(
              'Check an item to move it with its children. Uncheck it to return it to the first page.',
            ),
            for (final (index, node) in _items(root['children']).indexed)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                title: Text(
                  [
                    'Item ${index + 1}',
                    node['kind'],
                    if (node['target']?['name'] != null) node['target']['name'],
                  ].join(' · '),
                ),
                subtitle: Text(
                  [
                    if (node['target'] != null)
                      node['target']['path']
                    else if (node['text'] is String)
                      node['text'] as String
                    else
                      '${_items(node["children"]).length} children',
                    if (nav.placement[index] case final _Destination owner)
                      'On ${label(owner)}'
                    else if (homeItems.length == 1)
                      'Keep one item on the first page',
                  ].join(' · '),
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                ),
                value: nav.placement[index] == current,
                onChanged:
                    !nav.placement.containsKey(index) && homeItems.length == 1
                    ? null
                    : (next) => update(() {
                        if (next == true) {
                          nav.placement[index] = current;
                        } else {
                          nav.placement.remove(index);
                        }
                      }),
              ),
          ],
          input(
            'Destination route',
            current.route,
            (v) => update(() => current.route = v),
            key: (current, 'route'),
            hint: 'Uses ${current.path}',
          ),
          input(
            'Destination function',
            current.name,
            (v) => update(() => current.name = v),
            key: (current, 'function'),
            hint: 'Uses ${current.function}',
          ),
          Wrap(
            spacing: 8,
            children: [
              for (final offset in [-1, 1])
                TextButton(
                  onPressed:
                      pages.asMap().containsKey(pages.indexOf(current) + offset)
                      ? () => update(() {
                          final at = pages.indexOf(current);
                          pages.removeAt(at);
                          pages.insert(at + offset, current);
                        })
                      : null,
                  child: Text(offset < 0 ? 'Move earlier' : 'Move later'),
                ),
              TextButton(
                onPressed: () async {
                  if (nav.placement.containsValue(current) ||
                      (current.label +
                              current.body +
                              current.name +
                              current.route)
                          .isNotEmpty) {
                    final remove = await showDialog<bool>(
                      context: context,
                      builder: (context) => AlertDialog(
                        title: Text('Remove ${label(current)}?'),
                        content: const Text(
                          'This discards the draft page and its navigation link. Moved canvas items return to the first page.',
                        ),
                        actions: [
                          TextButton(
                            autofocus: true,
                            onPressed: () => Navigator.pop(context, false),
                            child: const Text('Keep page'),
                          ),
                          FilledButton(
                            onPressed: () => Navigator.pop(context, true),
                            child: const Text('Discard page'),
                          ),
                        ],
                      ),
                    );
                    if (remove != true || !mounted) return;
                  }
                  update(() {
                    nav.placement.removeWhere((_, owner) => owner == current);
                    pages.remove(current);
                    nav.selected = null;
                  });
                },
                child: const Text('Remove destination'),
              ),
            ],
          ),
        ],
      ],
      if (pages.length < 15 && problem == null)
        OutlinedButton.icon(
          onPressed: () => update(() {
            final next = _Destination(++nav.serial);
            pages.add(next);
            nav.selected = next;
          }),
          icon: const Icon(Icons.add),
          label: const Text('Add linked page'),
        ),
    ];
  }
}
