part of 'pages.dart';

String _describe(Data node) {
  final name =
      _property(node, 'text') ?? _property(node, 'section') ?? node['target'];
  return name == null ? node['kind'] : '${node['kind']} · $name';
}

Widget _identity(Data doc) {
  final actor = doc['actor'];
  return _banner(
    'Identity provider · ${actor['name']} in ${actor['path']} at line ${actor['line']}. Verify authorization in each action and reader.',
  );
}

class _Sources extends StatelessWidget {
  const _Sources(this.sources, this.select);
  final List<Data> sources;
  final ValueChanged<_Function> select;

  @override
  Widget build(BuildContext context) => ExpansionTile(
    tilePadding: EdgeInsets.zero,
    title: const Text('Project functions'),
    subtitle: const Text(
      'Drag a function to a matching slot or choose its role.',
    ),
    children: [
      for (final target in sources)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Row(
            children: [
              Expanded(child: Text(_title(target))),
              Flexible(
                child: Wrap(
                  alignment: WrapAlignment.end,
                  children: [
                    for (final role in ['form', if (_reader(target)) 'table'])
                      _chip(target, role),
                  ],
                ),
              ),
            ],
          ),
        ),
    ],
  );

  Widget _chip(Data target, String role) {
    final item = (target: target, role: role);
    final label = 'Use ${_title(target)} as $role';
    return Draggable<_Function>(
      data: item,
      feedback: Material(
        elevation: 3,
        borderRadius: BorderRadius.circular(8),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Text('$role · ${target['name']}'),
        ),
      ),
      child: Tooltip(
        message: label,
        child: TextButton.icon(
          onPressed: () => select(item),
          icon: const Icon(Icons.drag_indicator),
          label: Text(role == 'form' ? 'Form' : 'Table', semanticsLabel: label),
        ),
      ),
    );
  }
}

class _Drop extends StatelessWidget {
  const _Drop({required this.child, required this.accept, this.role});
  final String? role;
  final Widget child;
  final ValueChanged<_Function> accept;
  @override
  Widget build(BuildContext context) => DragTarget<_Function>(
    onWillAcceptWithDetails: (d) => role == null || d.data.role == role,
    onAcceptWithDetails: (d) => accept(d.data),
    builder: (context, hits, _) => ColoredBox(
      color: hits.isEmpty ? Colors.transparent : const Color(0xffc9e4ff),
      child: child,
    ),
  );
}

// Visible, fixed composed routes come from the same catalog as site links.
// The Rust planner verifies access, ownership and signatures again at save.
Map<String, String> _destinations(Data doc) => {
  for (final page in _items(doc['site_routes']))
    if (page['guarded'] == false &&
        page['name'] != doc['name'] &&
        page['route'] != doc['page']?['route'])
      page['route']: "${page['name']} · ${page['route']}",
};

bool _shareable(Data doc, Data root) {
  final routes = _items(doc['site_routes']);
  final mounts = _names(doc['asset_prefixes']);
  return _layers(root).every((layer) {
    final node = layer.node;
    final path = _property(node, 'path');
    return switch (node['kind']) {
      'text' || 'heading' => true,
      'column' || 'row' => _items(node['children']).isNotEmpty,
      'image' =>
        path != null &&
            _property(node, 'alt') != null &&
            mounts.any((prefix) => path.startsWith('$prefix/')),
      'link' => path != null && routes.any((route) => route['route'] == path),
      _ => false,
    };
  });
}

class _Canvas extends StatelessWidget {
  const _Canvas(
    this.doc, {
    this.run,
    this.sectionRoot,
    this.catalog,
    this.edit,
    this.connections,
    this.routes,
  });
  final Data doc;
  final _PageConnections? connections;
  final _PageRoutes? routes;
  final Data? catalog;
  final _EditPage? edit;
  final Widget Function(String?)? run;
  final String? sectionRoot;
  bool get editable =>
      doc['page_parameter'] == null &&
      edit != null &&
      doc['site_repair'] == null &&
      (doc['readonly'] == null ||
          doc['actor'] != null ||
          doc['edit_display'] == true);
  Data get root => doc['page']['root'];
  bool get canWire =>
      editable &&
      !_layers(root).any(
        (layer) =>
            const {
              'opaque',
              'table_section',
              'form_section',
            }.contains(layer.node['kind']) ||
            doc['actor'] != null && layer.node['kind'] == 'section',
      );
  bool get display =>
      editable && (doc['readonly'] == null || doc['edit_display'] == true);

  void _add(_Layer parent, _Function choice) => edit!(
    'insert',
    parent,
    function: {'role': choice.role, 'target': choice.target},
  );

  @override
  Widget build(BuildContext context) {
    final page = doc['page'];
    final base = (node: root, path: <int>[]);
    final site = doc['site'];
    final links = site?['navigation'] as List? ?? [];
    final settings = catalog == null
        ? null
        : _items(catalog!['targets'])
              .where(
                (t) =>
                    t['name'] == page['name'] && t['file'] == doc['settings'],
              )
              .firstOrNull;
    final functions = settings == null
        ? <Data>[]
        : _sources(catalog!, settings['file']);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (edit != null) ...[
          Text('${doc['settings']} · ${page['route'] ?? 'Route unavailable'}'),
          if (routes != null) ...routes!.incoming(),
          if (doc['readonly'] != null) _banner(doc['readonly']),
          if (doc['actor'] != null) _identity(doc),
          if (editable &&
              !canWire &&
              _layers(root).any((l) => l.node['kind'] == 'table'))
            const Text(
              'This page includes shared components or dynamic content. Edit table connections in Python.',
            ),
          for (final c in _items(doc['controls']))
            Text(
              "${c['kind']} · ${c['target']} in ${c['path']} · ${c['receives_actor'] == true ? 'receives identity' : 'no identity parameter'}",
            ),
          if (doc['site_error'] != null)
            _banner(doc['site_error'], error: true),
          if (doc['site_unavailable'] != null) Text(doc['site_unavailable']),
          if (doc['placement_warning'] case final String message)
            _banner(message, error: true),
          if (doc['website_error'] != null)
            _banner(doc['website_error'], error: true),
          Wrap(
            spacing: 6,
            children: [
              if (doc['modeling']?['records'] case final List records
                  when records.isNotEmpty)
                DataModel(
                  records: records.cast<Data>(),
                  groups: _items(doc['modeling']?['groups']),
                  module: doc['modeling']?['module'],
                  collections: ((doc['storage'] as List?) ?? const [])
                      .cast<Data>(),
                ),
              if (_items(doc['storage']).isNotEmpty)
                StorageInspector(
                  collections: _items(doc['storage']),
                  guarded: doc['actor'] != null,
                ),
              _ComparePage(doc, connections: connections),
              if (doc['page_parameter'] == null &&
                  _PageStyles.from(doc) != null)
                TextButton(
                  onPressed: () => edit!('page_style', base),
                  child: const Text('Page styles'),
                ),
              if (editable) ...[
                TextButton(
                  onPressed: () => edit!('route', base),
                  child: const Text('Change route'),
                ),
                if (catalog?['can_create'] == true)
                  TextButton(
                    onPressed: () => edit!('attach', base),
                    child: const Text('Add page to file'),
                  ),
              ],
              if ((editable || doc['site_repair'] != null) &&
                  doc['site_routes'] != null)
                TextButton(
                  onPressed: () => edit!('site', base),
                  child: const Text('Appearance and navigation'),
                ),
              if (editable && doc.containsKey('website'))
                TextButton(
                  onPressed: () => edit!('website', base),
                  child: const Text('Website CSS'),
                ),
            ],
          ),
          if (editable && functions.isNotEmpty && _group(root))
            _Sources(functions, (choice) => _add(base, choice)),
        ],
        if (site != null) ...[
          if (links.isNotEmpty)
            Wrap(
              spacing: 10,
              children: [
                for (final link in links)
                  Chip(label: Text('${link[0]} · ${link[1]}')),
              ],
            ),
          Text(
            'Accent ${site['accent'] ?? 'default'} · Font ${site['font'] ?? 'default'} · Spacing ${site['spacing'] ?? 'default'}',
          ),
        ],
        const Padding(
          padding: EdgeInsets.symmetric(vertical: 8),
          child: Text(
            'Static preview · Forms are disabled. Readers do not run.',
          ),
        ),
        _layer(base),
      ],
    );
  }

  /// Table paths are structural. Matching by callable name alone would
  /// redirect a repeated reader or a second placement of the same form.
  Iterable<Widget> _effects(String form) sync* {
    final available = <String, _Layer>{};
    for (final table in _layers(root).where((l) => l.node['kind'] == 'table')) {
      final node = table.node;
      final id = '${node["target"]} · ${_address(table.path)}';
      final event = _property(node, 'refresh_on');
      final notice = _property(node, 'invalidate_on');
      final refresh = event?.split(', ').contains('$form.success') == true;
      final invalidates = notice?.split(', ').contains('$form.success') == true;
      if (refresh) yield Text('On success · Read $id again');
      if (invalidates)
        yield Text('On success · Mark $id stale without reading');
      if (node['row_edit']?['form'] == form) {
        yield Text(
          'Edit a row in $id to fill this form. Saving requires a separate submission.',
        );
        if (canWire)
          yield TextButton(
            onPressed: () => edit!('set_row_edit', table),
            child: Text('Edit mapping from $id'),
          );
      }
      if (canWire && _canConnect(node) && !refresh && notice == null)
        available[id] = table;
      if (canWire && _canConnect(node) && (refresh || invalidates)) {
        yield TextButton.icon(
          icon: const Icon(Icons.sync, size: 18),
          onPressed: () => edit!('connect', table, sourceForm: form),
          label: Text(
            refresh ? 'Edit refresh of $id' : 'Edit stale notice of $id',
          ),
        );
      }
    }
    if (available.isNotEmpty) {
      yield PopupMenuButton<_Layer>(
        tooltip: 'Choose a table to refresh after $form succeeds',
        onSelected: (table) => edit!('connect', table, sourceForm: form),
        itemBuilder: (_) => [
          for (final entry in available.entries)
            PopupMenuItem(value: entry.value, child: Text(entry.key)),
        ],
        child: const Padding(
          padding: EdgeInsets.symmetric(vertical: 12),
          child: Text('Connect a table…'),
        ),
      );
    }
  }

  List<String> get bindings => [
    for (final l in _layers(root))
      if (l.node['kind'] == 'form' && l.node['binding'] is String)
        l.node['binding'],
  ];

  bool _canConnect(Data node) {
    final columns = _names(node['fields']);
    final event = _property(node, 'refresh_on');
    final stale = _property(node, 'invalidate_on');
    final writers = bindings;
    final sources = event?.split(', ') ?? [if (stale != null) stale];
    return writers.isNotEmpty &&
        writers.toSet().length == writers.length &&
        (event == null || stale == null) &&
        sources.toSet().length == sources.length &&
        sources.every(
          (source) => writers.any((name) => source == '$name.success'),
        ) &&
        columns.isNotEmpty &&
        columns.toSet().length == columns.length &&
        _property(node, 'notify_peers') == null;
  }

  Widget _layer(_Layer layer) {
    final node = layer.node;
    final kind = node['kind'];
    final formKey = run == null
        ? null
        : connections?.formKeys[_address(layer.path)];
    final actions = <Widget>[
      if ((formKey == null || layer.path.isEmpty) &&
          run != null &&
          sectionRoot != _address(layer.path) &&
          ((sectionRoot == null && doc['page_parameter'] == null) ||
              layer.path.isEmpty ||
              connections?.placements.containsKey(_address(layer.path)) ==
                  true) &&
          kind != 'opaque')
        run!(layer.path.isEmpty ? null : _address(layer.path)),
    ];
    final names = _names(doc['success_inputs']?[_address(layer.path)]);
    final clear = _property(node, 'clear_on_success') ?? '';
    final focus = _property(node, 'focus_on_success');
    final destination = _property(node, 'navigate_on_success');
    final columns = _names(node['fields']);
    final event = _property(node, 'refresh_on');
    void action(String op, String label) => actions.add(
      TextButton(onPressed: () => edit!(op, layer), child: Text(label)),
    );
    if (editable && _PageStyles.from(doc) != null) {
      final key = _placementKey(doc, layer);
      if (key != null) action('placement_style', 'Style $kind · $key');
    }
    final sectionName = _property(node, 'section');
    final section = sectionName == null
        ? null
        : _items(doc['sections'])
              .where((s) => s['name'] == sectionName)
              .firstOrNull;
    if (section != null &&
        doc['page_parameter'] == null &&
        edit != null &&
        doc['site_repair'] == null &&
        ((kind == 'section' && section['partial'] != true) ||
            _items(section['parameters'])
                .any((p) => _property(node, 'arg.${p["name"]}') != null))) {
      if (_SectionEdit(doc, layer).scopes.isNotEmpty) {
        action('edit_section', 'Edit shared section');
      }
      if (display &&
          doc['actor'] == null &&
          kind == 'section' &&
          layer.path.isNotEmpty &&
          section['partial'] != true &&
          section['reader'] == null &&
          section['writer'] == null &&
          section['root'] is Data) {
        action('detach_section', 'Detach section');
      }
    }
    if (editable && kind != 'opaque') {
      if (display &&
          (kind == 'text' || kind == 'heading') &&
          _property(node, 'text') != null) {
        action('text', 'Edit text');
        if (kind == 'heading') action('level', 'Heading level');
      }
      if (kind == 'link' &&
          _property(node, 'path') != null &&
          _property(node, 'label') != null &&
          _items(doc['site_routes']).isNotEmpty) {
        action('set_link', 'Edit link');
      }
      if (kind == 'image' &&
          _property(node, 'path') != null &&
          _property(node, 'alt') != null &&
          _names(doc['asset_prefixes']).isNotEmpty) {
        action('set_image', 'Edit image');
      }
      if (kind == 'form') {
        if (display && node['target'] is String) {
          action(
            'button',
            _property(node, 'button') == null
                ? 'Add button caption'
                : 'Edit button',
          );
        }
        if (names.isNotEmpty &&
            names.every(columns.contains) &&
            (clear.isEmpty || clear.split(', ').every(names.contains)) &&
            (focus == null || names.contains(focus))) {
          action('set_form_success', 'After success');
        }
        if (doc['actor'] == null &&
            _property(node, 'destructive') != 'true' &&
            focus == null &&
            (destination != null || _destinations(doc).isNotEmpty)) {
          action('set_success_destination', 'Success destination');
        }
      }
      if (kind == 'table' &&
          columns.isNotEmpty &&
          columns.toSet().length == columns.length) {
        final mapped = _placementKey(doc, layer, result: true) != null;
        action('set_table_options', 'Table settings');
        if (mapped) action('reset_result', 'Reset table view');
        if (_PageFilters.read(doc, layer) != null)
          action('set_table_filters', 'Filters');
        if (canWire &&
            !mapped &&
            (node['row_edit'] != null ||
                (columns.length >= 3 &&
                    _RowCorrection(root, node).forms.isNotEmpty))) {
          action('set_row_edit', 'Row editing');
        }
        if (canWire && _canConnect(node)) {
          action(
            'connect',
            bindings.length == 1 && _property(node, 'invalidate_on') == null
                ? 'Connect form'
                : 'Table events',
          );
        }
      }
      if (_group(node)) {
        if (_items(doc['sections']).any((item) => _availableSection(doc, item)))
          action('insert_section', 'Insert shared section');
        if (layer.path.isNotEmpty &&
            doc['actor'] == null &&
            _shareable(doc, node)) {
          action('extract_section', 'Create shared section');
        }
      }
      if (layer.path.isNotEmpty) {
        action('move_component', 'Move');
        actions.addAll(_copies(layer));
        action('remove_component', 'Remove');
      }
    }
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 6),
      child: Padding(
        padding: EdgeInsets.all(layer.path.isEmpty ? 10 : 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (sectionRoot != _address(layer.path))
              if (connections?.header(layer) case final Widget header) header,
            if (section != null)
              _placedSection(layer, section)
            else if (_group(node)) ...[
              if (editable)
                _Drop(
                  accept: (item) => _add(layer, item),
                  child: OutlinedButton.icon(
                    icon: const Icon(Icons.add),
                    onPressed: () => edit!('insert', layer),
                    label: Text('Insert in $kind ${_address(layer.path)}'),
                  ),
                ),
              _groupPreview(layer),
            ] else if (kind == 'heading')
              HugHeading(
                _property(node, 'text') ?? 'Dynamic text · inspect in Python',
                level: _headingLevel(node),
              )
            else if (kind == 'text')
              Text(
                _property(node, 'text') ?? 'Dynamic text · inspect in Python',
              )
            else if (kind == 'form') ...[
              if (formKey == null)
                _form(layer)
              else
                _FocusedForm(key: formKey, layer: layer, canvas: this),
              if (node['binding'] != null)
                Text('Success event · ${node['binding']}.success'),
              if (node['binding'] case final String writer) ..._effects(writer),
              if (clear.isNotEmpty) Text('Clear · $clear'),
              if (focus != null) Text('Focus · $focus'),
              if (destination != null)
                Text('On success · Open $destination in Flutter'),
            ] else if (kind == 'table') ...[
              _heading('Table · ${node['target']}'),
              Semantics(
                label: "Public columns · ${columns.join(', ')}",
                excludeSemantics: true,
                child: Wrap(
                  spacing: 6,
                  children: [
                    for (final column in columns) Chip(label: Text(column)),
                  ],
                ),
              ),
              Text('Rows per page · ${_property(node, 'page_size') ?? '20'}'),
              if (event != null) Text('Refresh after $event'),
              if (_property(node, 'invalidate_on') case final String events)
                Text(
                  'Mark stale after $events. Reading again is a separate choice.',
                ),
              if (_property(node, 'notify_peers') case final String audience)
                Text(
                  'Notify signed-in peers · $audience. Review the audience in Python.',
                ),
              if (event?.contains(',') == true &&
                  (!canWire || !_canConnect(node)))
                const Text('Edit these refresh sources together in Python.'),
              if (node['row_edit'] != null)
                ..._correctionSummary(node['row_edit']),
              if (_property(node, 'refresh_every') != null)
                Text(
                  'Refresh every ${_property(node, 'refresh_every')} seconds',
                ),
              for (final filter in _items(node['preview_filters']))
                Text("Filter · ${filter['name']} (${filter['default']})"),
            ] else if (kind == 'link')
              Text('${_property(node, 'label')} · ${_property(node, 'path')}')
            else if (kind == 'image')
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.image_outlined),
                title: Text(switch (_property(node, 'alt')) {
                  null => 'Image · Check Python for a text alternative',
                  '' => 'Decorative image',
                  final alt => 'Image · $alt',
                }),
                subtitle: Text(
                  "${_property(node, 'path') ?? 'Image'} · Not loaded in preview",
                ),
              )
            else
              Text('${_describe(node)} · inspect in Python'),
            if (routes?.destination(node, _address(layer.path))
                case final Widget destinationButton)
              destinationButton,
            if (connections?.links(layer) case final Widget links) links,
            if (actions.isNotEmpty) Wrap(spacing: 4, children: actions),
          ],
        ),
      ),
    );
  }

  Widget _placedSection(_Layer layer, Data definition) {
    final call = layer.node;
    Widget destination(Data use) {
      final address = _address((use['path'] as List).cast<int>());
      final label = '${use["page"]} · $address';
      if (use['page'] != doc['name'])
        return routes?.placement(use, call) ?? Text(label);
      if (address == _address(layer.path) || connections == null)
        return Text(label);
      return TextButton.icon(
        icon: const Icon(Icons.link),
        label: Text('Show ${definition["name"]} on $label'),
        onPressed: () => connections!.focus(address),
      );
    }

    final uses = _items(definition['uses']);
    final projected = definition['root'] is Data
        ? _projectSection(call, definition['root'])
        : null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Shared · ${definition['name']}',
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        if (definition['help'] case final String help) Text(help),
        if (uses.isNotEmpty)
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: Text(
              '${uses.length} visible placement${uses.length == 1 ? "" : "s"}${definition["partial"] == true ? " · partial view" : ""}',
            ),
            children: [for (final use in uses) destination(use)],
          ),
        if (routes != null && projected != null)
          ...routes!.sharedLinks(definition, _address(layer.path)),
        if (projected != null)
          _Canvas(
            {
              'page': {'root': projected},
            },
            sectionRoot: _address(layer.path),
            run: run,
            connections: connections,
          )._layer((node: projected, path: layer.path)),
      ],
    );
  }

  Widget _groupPreview(_Layer layer) {
    final children = [
      for (final (index, node) in _items(layer.node['children']).indexed)
        _layer((node: node, path: [...layer.path, index])),
    ];
    return LayoutBuilder(
      builder: (context, size) {
        if (layer.node['kind'] == 'row' &&
            children.isNotEmpty &&
            size.maxWidth >= 300 * children.length) {
          return Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [for (final child in children) Expanded(child: child)],
          );
        }
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        );
      },
    );
  }

  Widget _form(_Layer layer, {Widget Function(String, Widget)? wrap}) {
    final node = layer.node;
    final inputs = _items(node['preview_inputs']);
    final names = _names(node['fields']);
    final fields = <Data>[];
    for (final (index, input) in inputs.indexed) {
      final kind = inputKind({
        ...input,
        if (input['integer'] == true) 'type': 'int',
        'choices': input['choices'] ?? [],
      });
      if (kind == null ||
          index >= names.length ||
          names[index] != input['name'])
        break;
      fields.add({
        'name': input['name'],
        ...fieldHints(input),
        if (input['rows'] != null) 'rows': input['rows'],
        'label': defaultFieldLabel(input['name']),
        'required': input['required'] == true,
        'kind': kind,
        'nullable': input['control'].startsWith('nullable_'),
        'choices': inputChoices(input),
        'default': null,
      });
    }
    final destructive = _property(node, 'destructive') == 'true';
    if (fields.length != names.length || fields.length != inputs.length) {
      if (destructive)
        return _banner(
          "Destructive action · ${node['target']} · Review this form in Python before running.",
          error: true,
        );
      return Text(
        'Form · ${node['target']} (${names.join(', ')}) · inspect controls in Python',
      );
    }
    final form = HugForm(
      key: ObjectKey(node),
      actionBuilder: wrap == null ? null : (child) => wrap('action', child),
      fieldBuilder: wrap == null
          ? null
          : (name, child) => wrap('field/$name', child),
      inert: true,
      form: {
        'id': _address(layer.path),
        'title': _defaultCaption(node),
        'button': _property(node, 'button') ?? _defaultCaption(node),
        if (destructive) 'destructive': true,
        'fields': fields,
      },
      submit: (_) => throw StateError('Disabled editor preview'),
    );
    if (wrap == null) return form;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        form,
        wrap(
          'result',
          const Padding(
            padding: EdgeInsets.all(12),
            child: Text('Result · No submission in preview'),
          ),
        ),
      ],
    );
  }
}

Data _projectSection(Data call, Data root) {
  // Resolve literal public arguments only. Never route a child edit
  // or Run to the definition using a placement-relative address.
  Data project(Data node) {
    final parameter = _property(node, 'parameter');
    final value = parameter == null ? null : _property(call, 'arg.$parameter');
    return {
      ...node,
      if (value != null)
        'properties': {
          ...?node['properties'] as Data?,
          'text': {'value': value},
        },
      'children': [
        for (final child in _items(node['children'])) project(child),
      ],
    };
  }

  return project(root);
}
