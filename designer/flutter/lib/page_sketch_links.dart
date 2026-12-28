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
  String home = 'Home';
  int serial = 0;
  final destinations = <_Destination>[];
  _Destination? selected;
  // Destinations keep their identity through title and order changes.
  final placement = <int, _Destination>{};
  List<Data> content(Data root, _Destination? page) => [
    for (final entry in _items(root['children']).indexed)
      if (placement[entry.$1] == page) entry.$2,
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

  Data changes(_Draft draft) {
    if (destinations.isEmpty) return {};
    if (draft.actor != null || draft.sketchRoot == null) {
      throw const FormatException(
        'Create linked pages from a public canvas sketch.',
      );
    }
    return {
      'siblings': [
        for (final page in destinations)
          page.page(draft.filename, content(draft.sketchRoot!, page)),
      ],
      'navigation': [
        [_required(home, 'a label for the first page'), draft.route],
        for (final page in destinations) [page.label, page.path],
      ],
    };
  }
}

extension _SketchLinks on _EditorState {
  List<Widget> links() {
    final nav = d.links;
    final pages = nav.destinations;
    final homeItems = nav.content(d.sketchRoot!, null);
    final current = nav.selected;
    final route = current?.path ?? d.route;
    String label(_Destination p) =>
        p.label.trim().isEmpty ? 'Page ${p.ordinal}' : p.label;
    return [
      _heading('Navigation'),
      if (pages.isEmpty)
        const Text(
          'Add another public page and link both pages in the same Python file.',
        )
      else ...[
        const Text(
          'Try the links here. Saving creates these public routes and a shared navigation menu.',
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
          for (final layer in _layers({
            ...d.sketchRoot!,
            'children': homeItems,
          }))
            _sketchLayer(layer)
        else ...[
          Text(
            label(current),
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          if (current.body.isNotEmpty) Text(current.body),
          for (final node in nav.content(d.sketchRoot!, current))
            for (final layer in _layers(node)) _sketchLayer(layer),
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
          if (_items(d.sketchRoot!['children']).length > 1) ...[
            _heading('Move canvas items here'),
            const Text(
              'Check an item to move it with its children. Uncheck it to return it to the first page.',
            ),
            for (final (index, node) in _items(
              d.sketchRoot!['children'],
            ).indexed)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                title: Text('Item ${index + 1} · ${node["kind"]}'),
                subtitle: Text(
                  [
                    if (node['text'] is String)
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
      if (pages.length < 15)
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
