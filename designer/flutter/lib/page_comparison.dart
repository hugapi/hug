part of 'pages.dart';

/// Only inspected content and unsaved display choices enter the simulator.
class _ComparePage extends StatelessWidget {
  const _ComparePage(this.doc, {this.draft, this.connections});
  final Data doc;
  final _Draft? draft;
  final _PageConnections? connections;

  Data _site() {
    final edit = draft;
    if (edit == null || edit.kind != 'site')
      return doc['site'] ?? <String, dynamic>{};
    if (edit.resetSite) return {};
    return {
      ...edit.siteAppearance,
      'navigation': [
        for (final entry in edit.navigation.entries) [entry.value, entry.key],
      ],
    };
  }

  Data _project(Data node, List<int> path) {
    final kind = node['kind'];
    if (const {'section', 'form_section', 'table_section'}.contains(kind)) {
      final name = _property(node, 'section');
      final section = _items(doc['sections'])
          .where((s) => s['name'] == name)
          .firstOrNull;
      if (section?['root'] is Data)
        return _project(_projectSection(node, section!['root']), path);
    }
    final edit = draft;
    final here =
        edit != null &&
        edit.kind != 'site' &&
        _address(path) == _address(edit.path);
    final children = _items(node['children']);
    return {
      ...node,
      '_path': path,
      if (_placementKey(doc, (node: node, path: path)) case final key?)
        'style': doc['placement_styles'][key],
      if (kind == 'table' && !(here && edit.kind == 'reset_result'))
        if (_placementKey(doc, (node: node, path: path), result: true)
            case final key?)
          'presentation': doc['placement_results'][key],
      if (kind == 'heading')
        'level': here && edit.kind == 'level'
            ? (edit.resetDisplay ? 1 : edit.level)
            : _headingLevel(node),
      if (kind == 'heading' || kind == 'text')
        'text': here && edit.kind == 'text'
            ? edit.text
            : _property(node, 'text') ?? 'Dynamic text',
      if (here && edit.kind == 'set_table_options') ...{
        'fields': edit.table.selected,
        'properties': {
          ...?node['properties'] as Data?,
          'page_size': {'value': edit.table.rows.toString()},
        },
      },
      if (here && edit.kind == 'set_table_filters')
        'preview_filters': edit.filters.preview,
      if (here && edit.kind == 'button')
        'properties': {
          ...?node['properties'] as Data?,
          'button': {'value': edit.resetDisplay ? null : edit.text},
        },
      if (children.isNotEmpty)
        'children': [
          for (final (index, child) in children.indexed)
            _project(child, [...path, index]),
        ],
    };
  }

  Future<void> _open(BuildContext context, {bool terminal = false}) async {
    final style = _site();
    final warning = doc['appearance_error'] as String?;
    final accent = style['accent'];
    if (accent != null && !RegExp(r'^#[a-fA-F0-9]{6}$').hasMatch(accent)) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Enter a six-digit accent such as #225e98, or leave it blank.',
          ),
        ),
      );
      return;
    }
    final Data root;
    try {
      root = _project(doc['page']['root'], []);
    } on FormatException catch (error) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(error.message)));
      return;
    }
    final placements = connections?.placements ?? const <String, String>{};
    String? selected;
    Data? controlLayer() {
      String? key = doc['inspecting_key'];
      String? table;
      if (selected != null) {
        final position = selected!.split('/').first;
        final layer = _layers(doc['page']['root'])
            .where((item) => _address(item.path) == position)
            .firstOrNull;
        key = layer == null ? null : _placementKey(doc, layer);
        if (layer != null) table = _placementKey(doc, layer, result: true);
      }
      final scope = _items(doc['appearance']).lastOrNull?['scope'];
      if (scope == null || (key == null && table == null)) return null;
      final owner = '$scope/${key ?? table}';
      return {
        'scope': owner,
        'rules': doc['placement_styles']?[key] ?? <String, dynamic>{},
        if (table != null)
          'result': {
            'presentation': doc['placement_results'][table],
            'page_scope': owner,
          },
      };
    }

    final route = MaterialPageRoute<String>(
      fullscreenDialog: true,
      builder: (context) => StatefulBuilder(
        builder: (context, update) {
          void select(String address) => update(() => selected = address);
          return Scaffold(
            appBar: AppBar(
              leading: IconButton(
                tooltip: 'Close page preview',
                icon: const Icon(
                  Icons.close,
                  semanticLabel: kIsWeb ? null : 'Close page preview',
                ),
                onPressed: () => Navigator.pop(context),
              ),
              title: const Text('Page preview'),
            ),
            body: SafeArea(
              child: Column(
                children: [
                  if (placements.isNotEmpty)
                    _PlacementBar(placements, selected, select),
                  Expanded(
                    child: VisualPreview(
                      layout: 'single',
                      terminalFirst: terminal,
                      terminalRoot: root,
                      terminalSelect: select,
                      layers: warning == null
                          ? _items(doc['appearance'])
                          : const [],
                      appearanceWarning: warning ?? doc['placement_warning'],
                      pageSite: style,
                      pageControl: controlLayer(),
                      blocks: const [],
                      selected: null,
                      onSelect: (_) =>
                          throw StateError('Page preview is inert'),
                      onMove: (_, _) =>
                          throw StateError('Page preview is inert'),
                      pageBuilder: (context, scene) {
                        final theme = hugSiteTheme(context, style);
                        return Theme(
                          data: theme,
                          child: Material(
                            color: theme.scaffoldBackgroundColor,
                            child: _PageScreen(
                              root,
                              style,
                              scene,
                              placements,
                              selected,
                              select,
                            ),
                          ),
                        );
                      },
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
    final address = await Navigator.push(context, route);
    if (address == null || !placements.containsKey(address)) return;
    // Allow the previous route to restore its focus before the deliberate jump.
    await route.completed;
    if (context.mounted) connections!.focus(address);
  }

  @override
  Widget build(BuildContext context) => Wrap(
    children: [
      TextButton.icon(
        onPressed: () => _open(context),
        icon: const Icon(Icons.devices),
        label: const Text('Compare page sizes'),
      ),
      TextButton.icon(
        onPressed: () => _open(context, terminal: true),
        icon: const Icon(Icons.terminal),
        label: const Text('Terminal preview'),
      ),
    ],
  );
}

class _PageScreen extends StatelessWidget {
  const _PageScreen(
    this.root,
    this.site,
    this.scene,
    this.placements,
    this.selected,
    this.select,
  );
  final Map<String, String> placements;
  final String? selected;
  final ValueChanged<String> select;
  final Data root, site;
  final String scene;

  @override
  Widget build(BuildContext context) {
    final links = site['navigation'] as List? ?? [];
    return SingleChildScrollView(
      primary: false,
      child: Column(
        children: [
          if (links.isNotEmpty)
            Wrap(
              spacing: 8,
              children: [
                for (final link in links)
                  TextButton(onPressed: null, child: Text(link[0])),
              ],
            ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
            child: ConstrainedBox(
              constraints: BoxConstraints(
                maxWidth: root['kind'] == 'form' ? 600 : 1040,
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (scene == 'denied')
                    const Text('You do not have access to this example.')
                  else ...[
                    if (scene == 'offline')
                      const Text('Offline · Showing example content'),
                    if (scene == 'invalid')
                      const Text(
                        'Invalid input · Check the values before submitting.',
                      ),
                    if (scene == 'failed')
                      const Text('Unable to load this example.'),
                    if (scene == 'stale')
                      const Text(
                        'Saved. Refresh failed. Showing previous examples.',
                      ),
                    HugVisualBlock(
                      node: root,
                      spacing: site['spacing'] == null
                          ? null
                          : hugSiteSpacing(site),
                      render: (node) => _control(context, node),
                      present: placements.isEmpty
                          ? null
                          : (node, child) {
                              final address = _address(
                                node['_path'] as List<int>,
                              );
                              if (!placements.containsKey(address))
                                return child;
                              return _Placement(
                                selected: selected == address,
                                address: address,
                                onTap: () => select(address),
                                child:
                                    _group(node) ||
                                        placements.containsKey(
                                          '$address/action',
                                        )
                                    ? child
                                    : IgnorePointer(child: child),
                              );
                            },
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _control(BuildContext context, Data node) {
    switch (node['kind']) {
      case 'form':
        final path = node['_path'] as List<int>;
        final address = _address(path);
        return const _Canvas({})._form(
          (node: node, path: path),
          wrap: !placements.containsKey('$address/action')
              ? null
              : (part, child) {
                  final here = '$address/$part';
                  return _Placement(
                    address: here,
                    selected: selected == here,
                    onTap: () => select(here),
                    child: IgnorePointer(child: child),
                  );
                },
        );
      case 'link':
        return TextButton(
          onPressed: null,
          child: Text(_property(node, 'label') ?? 'Link'),
        );
      case 'image':
        final alt = _property(node, 'alt');
        return Text(
          'Image · ${alt == null || alt.isEmpty ? 'Decorative' : alt} · Not loaded',
        );
      case 'actor_text':
        return const Text('Personalized text · Hidden in preview');
      case 'table':
        final columns = _names(node['fields']).map(defaultCaption).toList();
        final key = _property(node, 'key') ?? node['target'] ?? 'Table';
        final count = scene == 'single' ? 1 : 3;
        final limit = int.tryParse(_property(node, 'page_size') ?? '') ?? 20;
        final rows = [
          for (int i = 1; i <= count && i <= limit; i++)
            [
              for (final column in columns)
                scene == 'long'
                    ? 'Example $i · Long sample for $column showing how the value wraps on a smaller screen.'
                    : 'Example $i',
            ],
        ];
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    defaultCaption(key),
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                TextButton(onPressed: null, child: const Text('Refresh')),
              ],
            ),
            for (final filter in _items(node['preview_filters']))
              _previewFilter(filter, defaultCaption(key)),
            if (scene == 'empty')
              const Text('No entries yet.')
            else if (scene == 'loading')
              const Text('Loading examples…')
            else if (scene != 'failed')
              if (node['presentation'] != null)
                HugRecords(
                  inert: true,
                  fieldNames: _names(node['fields']),
                  columns: columns,
                  rows: rows,
                  presentation: node['presentation'],
                )
              else
                for (final (index, row) in rows.indexed) ...[
                  HugRecordFields(columns: columns, row: row),
                  if (node['row_edit'] != null)
                    OutlinedButton(
                      onPressed: null,
                      child: Text('Edit example ${index + 1}'),
                    ),
                ],
          ],
        );
      default:
        return const Text('Dynamic content · Inspect in Python');
    }
  }
}

class _PlacementBar extends StatelessWidget {
  const _PlacementBar(this.placements, this.selected, this.select);

  final Map<String, String> placements;
  final String? selected;
  final ValueChanged<String> select;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 12),
    child: Wrap(
      spacing: 12,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        PopupMenuButton<String>(
          tooltip: 'Select layer',
          initialValue: selected,
          itemBuilder: (_) => [
            for (final entry in placements.entries)
              PopupMenuItem(value: entry.key, child: Text(entry.value)),
          ],
          onSelected: select,
          child: const SizedBox(
            height: 48,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [Text('Select layer'), Icon(Icons.arrow_drop_down)],
            ),
          ),
        ),
        Semantics(
          liveRegion: true,
          child: Text(
            selected == null
                ? 'Click a component to select it.'
                : 'Selected · ${placements[selected]}',
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
          ),
        ),
        TextButton.icon(
          onPressed: selected == null
              ? null
              : () => Navigator.pop(context, selected),
          icon: const Icon(Icons.my_location),
          label: const Text('Show in page'),
        ),
      ],
    ),
  );
}

/// Paint the outline over the same bounds used by the running application.
/// Selection never requests focus from either viewport or the keyboard menu.
class _Placement extends StatefulWidget {
  const _Placement({
    required this.address,
    required this.selected,
    required this.onTap,
    required this.child,
  });
  final String address;
  final bool selected;
  final VoidCallback onTap;
  final Widget child;

  @override
  State<_Placement> createState() => _PlacementState();
}

class _PlacementState extends State<_Placement> {
  @override
  void initState() {
    super.initState();
    if (widget.selected) reveal();
  }

  @override
  void didUpdateWidget(_Placement oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.selected &&
        (!oldWidget.selected || widget.address != oldWidget.address))
      reveal();
  }

  void reveal() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && widget.selected)
        Scrollable.ensureVisible(context, alignment: 0.15);
    });
  }

  @override
  Widget build(BuildContext context) => MouseRegion(
    cursor: SystemMouseCursors.click,
    child: GestureDetector(
      excludeFromSemantics: true,
      behavior: HitTestBehavior.opaque,
      onTap: widget.onTap,
      child: DecoratedBox(
        position: DecorationPosition.foreground,
        decoration: BoxDecoration(
          border: widget.selected
              ? Border.all(
                  color: Theme.of(context).colorScheme.primary,
                  width: 3,
                )
              : null,
        ),
        child: widget.child,
      ),
    ),
  );
}
