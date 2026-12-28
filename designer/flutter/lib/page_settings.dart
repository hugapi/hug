part of 'pages.dart';

bool _availableSection(Data doc, Data section) =>
    section['reader'] != null ||
    section['writer'] != null ||
    section['root'] == null ||
    _shareable(doc, section['root']);

Iterable<Widget> _sectionMedia(Data doc, Data root) sync* {
  for (final layer in _layers(root)) {
    final node = layer.node;
    final path = _property(node, 'path');
    if (node['kind'] == 'image' && path != null) {
      final alt = _property(node, 'alt') ?? '';
      yield Text(
        'Image · ${alt.isEmpty ? "Decorative" : alt} · $path · Not loaded',
      );
      if (!path.toLowerCase().endsWith('.png')) {
        yield const Text(
          'Flutter apps require PNG. Other image formats are for HTML.',
        );
      }
    } else if (node['kind'] == 'link' && path != null) {
      final guarded = _items(doc['site_routes'])
          .any((item) => item['route'] == path && item['guarded'] == true);
      yield Text('Link · ${_property(node, "label")} · $path');
      if (guarded)
        yield const Text('The destination checks access independently.');
    }
  }
}

extension _Settings on _EditorState {
  List<Widget> settings() {
    if (d.kind == 'reset_result') {
      return [
        const Text(
          'Restore the default Flutter table at every width. This removes only this table’s field mapping and view choices. The public columns, original module, appearance and refresh connections stay unchanged.',
        ),
        _ComparePage(d.doc!, draft: d),
      ];
    }
    if (d.kind == 'page_style') {
      return d.styles.controls(
        d.doc!,
        (rules) => update(() => d.styles.rules = rules),
      );
    }
    final node = d.layer!.node;
    return [
      _heading(_describe(node)),
      if (const {
        'text',
        'level',
        'button',
        'site',
        'set_table_options',
      }.contains(d.kind))
        _ComparePage(d.doc!, draft: d),
      ...switch (d.kind) {
        'site' => site(),
        'set_link' => linkSettings(),
        'set_image' => imageSettings(),
        'website' => website(),
        'text' => [input('Text', d.text, (s) => d.text = s, multiline: true)],
        'button' || 'level' => [
          if (_property(node, d.kind) != null &&
              _property(node, 'destructive') != 'true')
            check(
              d.kind == 'button'
                  ? 'Use default caption · ${_defaultCaption(node)}'
                  : 'Use default level · 1',
              d.resetDisplay,
              (v) => d.resetDisplay = v,
            ),
          if (!d.resetDisplay)
            if (d.kind == 'button')
              input('Button caption', d.text, (s) => d.text = s)
            else
              _pick('Level', d.level, {
                for (int i = 1; i <= 6; i++) i: 'Level $i',
              }, (i) => update(() => d.level = i)),
          if (d.kind == 'level')
            HugHeading(
              _property(node, 'text')!,
              level: d.resetDisplay ? 1 : d.level,
            ),
        ],
        'route' => [
          input('Route', d.route, (s) => d.route = s),
          const Text('Check callers and links before changing the address.'),
        ],
        'set_form_success' => success(),
        'set_success_destination' => [
          const Text(
            'Flutter can open another public page after this form succeeds. The destination may read data. If it fails to open, the submission is not repeated. HTML visitors stay on the current page.',
          ),
          _pick<String>('Destination after success', d.destination, {
            '': 'Stay on this page',
            ..._destinations(d.doc!),
          }, (value) => update(() => d.destination = value)),
          if (d.destination.isNotEmpty)
            Text(
              'Review the route ${d.destination} and its data access before saving.',
            ),
        ],
        'set_table_options' => columns([]),
        'set_table_filters' => tableFilters(),
        'set_row_edit' => rowSettings(),
        'connect' => tableEvents(),
        'move_component' => destinations(),
        'copy_component' || 'duplicate_here' => copySettings(),
        'remove_component' => [
          const Text(
            'Remove this placement and its contents from the page. Check callers and connections in the review.',
          ),
        ],
        'extract_section' => [
          const Text(
            'Replace this group with a call to a new public helper in the same file. Its shared definition stays in Python.',
          ),
          ..._sectionMedia(d.doc!, node),
          input('Section function name', d.text, (s) => d.text = s),
        ],
        'insert_section' => shared(),
        'edit_section' => sectionSettings(),
        'detach_section' => detachSettings(),
        _ => throw StateError('Unknown page operation'),
      },
    ];
  }

  List<Widget> linkSettings() {
    final pages = d.linkPages;
    final selected = pages[d.linkRoute];
    return [
      input('Link label', d.linkLabel, (text) => d.linkLabel = text),
      _pick<String>('Link destination', d.linkRoute, {
        for (final entry in pages.entries)
          entry.key:
              "${entry.value['name']} · ${entry.key}${entry.value['guarded'] ? ' · Guarded' : ''}",
      }, (s) => update(() => d.linkRoute = s)),
      if (selected != null)
        _banner(
          selected['guarded']
              ? 'Visitors can see this link to ${d.linkRoute}. The destination checks its own access provider. The link grants no access.'
              : 'The page at ${d.linkRoute} has no access provider. Check what visitors can read and do there.',
        ),
    ];
  }

  List<Widget> imageSettings() => [
    _pick<String>('Asset mount', d.mount, {
      for (final prefix in d.mounts) prefix: prefix,
    }, (s) => update(() => d.mount = s)),
    input(
      'PNG path',
      d.filenamePng,
      (text) => update(() => d.filenamePng = text),
      hint: 'Relative to the chosen mount, for example photos/desk.png',
    ),
    if (d.kind == 'set_image') ..._localPreview(),
    check('Decorative image', d.decorative, (v) => d.decorative = v),
    if (d.decorative)
      const Text('Screen readers skip decorative images.')
    else
      input(
        'Text alternative',
        d.alt,
        (text) => d.alt = text,
        hint: 'Describe what the image conveys in this context.',
      ),
    _banner(
      'Page access rules do not protect the asset mount. Verify public access and the file before running. The page canvas uses a placeholder.',
    ),
  ];

  List<Widget> _localPreview() {
    final node = d.layer!.node;
    final saved = _property(node, 'path')!;
    final load = widget.previewImage;
    if (load == null) {
      return [
        const Text(
          'Local PNG previews need a compatible Linux or macOS studio host.',
        ),
      ];
    }
    if (d.mount == null ||
        '${d.mount}/${d.filenamePng}' != saved ||
        !saved.toLowerCase().endsWith('.png')) {
      return [
        const Text('Save a PNG under a declared mount to preview that file.'),
      ];
    }
    return [
      Text(
        'Preview reads $saved once from this project. Only a thumbnail is shown here.',
      ),
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: OutlinedButton.icon(
          icon: const Icon(Icons.image_outlined),
          label: const Text('Preview saved PNG'),
          onPressed: () => showDialog<void>(
            context: context,
            builder: (_) => _SavedImage(
              load: load,
              path: saved,
              alt: _property(node, 'alt') ?? '',
            ),
          ),
        ),
      ),
    ];
  }

  List<Widget> destinations({bool copy = false}) {
    final choices = <_Place, String>{};
    for (final l in _layers(d.doc!['page']['root'])) {
      if (!_group(l.node)) continue;
      final location = _address(l.path);
      final source = _address(d.path);
      if (location == source || location.startsWith('$source.')) continue;
      final children = _items(l.node['children']);
      if (children.isEmpty) continue;
      final descriptions = children.map(_describe).toList();
      final counts = <String, int>{};
      for (final name in descriptions) {
        counts[name] = (counts[name] ?? 0) + 1;
      }
      for (int i = 0; i <= children.length; i++) {
        if (!copy &&
            location == _address(d.path.sublist(0, d.path.length - 1)) &&
            (i == d.path.last || i == d.path.last + 1))
          continue;
        final label = i == children.length
            ? 'At end'
            : counts[descriptions[i]]! > 1
            ? 'Before ${descriptions[i]} · $location.$i'
            : 'Before ${descriptions[i]}';
        final dest = (parent: l.path, index: i);
        choices[dest] = '${l.node['kind']} $location · $label';
      }
    }
    if (choices.isEmpty)
      return [
        const Text('Insert a group or sibling before moving this component.'),
      ];
    // Paths are lists. Reuse the record from this build for dropdown identity.
    final selected = choices.keys
        .where(
          (v) =>
              v.index == d.move?.index &&
              _address(v.parent) == _address(d.move!.parent),
        )
        .firstOrNull;
    return [
      _pick(
        copy ? 'Copy to' : 'Move to',
        selected,
        choices,
        (v) => update(() => d.move = v),
      ),
    ];
  }

  List<Widget> shared() {
    final sections = _items(d.doc!['sections'])
        .where((item) => _availableSection(d.doc!, item));
    return [
      position(),
      _pick<String>(
        'Shared section',
        d.section?['name'],
        {
          for (final s in sections)
            s['name']: '${s['name']} · line ${s['line']}',
        },
        (name) => update(() {
          d.section = sections.firstWhere((s) => s['name'] == name);
          d.arguments.clear();
        }),
      ),
      if (d.section != null) ...[
        if (d.section!['root'] case final Data root)
          ..._sectionMedia(d.doc!, root),
        for (final role in ['writer', 'reader'])
          if (d.section![role] != null)
            Text(
              'Uses $role ${d.section![role]['target']} from ${d.section![role]['path']}. Verify its effects and access.',
            ),
        for (final p in _items(d.section!['parameters']))
          input(
            p['name'],
            d.arguments[p['name']] ?? '',
            (s) => d.arguments[p['name']] = s,
            key: (d.section!['name'], p['name']),
          ),
      ],
    ];
  }

  List<Widget> website() => [
    const Text(
      'Applies to the main content of every HTML page in this file. Flutter apps use their own styles. Only static rules are allowed. Imports, URLs and external assets are blocked.',
    ),
    if (d.doc!['website'] != null)
      check('Reset website CSS', d.resetCss, (v) => d.resetCss = v),
    if (!d.resetCss) ...[
      input(
        'Scoped CSS',
        d.text,
        (v) => d.text = v,
        multiline: true,
        hint: 'Example: h1 { color: #225e98; }',
      ),
      const ExpansionTile(
        title: Text('Supported rules'),
        children: [
          Text(
            'Use h1 through h6, p or .page-link. Set a readable six-digit color, font-family, font-size (1–3rem), font-weight, line-height (1.2–2) or text-align.',
          ),
          Text(
            'For .row, .column and .reader, use gap (0.5–3rem). Combine each selector’s declarations in one rule. Limit your CSS to 4096 bytes.',
          ),
        ],
      ),
    ],
    const Text(
      'Preview HTML creates a private, single-use link on this computer. The preview uses placeholder content and loads no application data.',
    ),
  ];

  List<Widget> site() {
    final routes = _items(d.doc!['site_routes']);
    final labels = d.navigation;
    final known = {for (final item in routes) item['route']: item};
    return [
      const Text(
        'These settings apply to pages in this module. Naming a protected destination exposes its label and address. Access stays in Python.',
      ),
      if (d.doc!['site'] == null)
        const Text(
          'Save a theme or navigation to declare hug.site and unlock scoped website CSS.',
        ),
      if (d.doc!['site'] != null)
        check(
          'Remove theme and navigation',
          d.resetSite,
          (v) => d.resetSite = v,
        ),
      if (!d.resetSite) ...[
        input(
          'Accent color',
          d.accent,
          (v) => d.accent = v,
          hint: 'Use a dark six-digit color such as #225e98. Leave blank for the default.',
        ),
        _pick('Font', d.font, const {
          '': 'Default',
          'system': 'System',
          'serif': 'Serif',
          'serif-headings': 'Serif headings',
          'mono': 'Monospace',
        }, (v) => update(() => d.font = v)),
        _pick('Spacing', d.spacing, const {
          '': 'Default',
          'compact': 'Compact',
          'comfortable': 'Comfortable',
          'spacious': 'Spacious',
        }, (v) => update(() => d.spacing = v)),
        _heading('Navigation'),
        const Text(
          'Choose the destinations to show. Enter a label for each link.',
        ),
        for (final route in <String>{
          ...known.keys.cast<String>(),
          ...labels.keys,
        }) ...[
          check(
            known[route] == null
                ? 'Missing · $route'
                : '${known[route]!['name']} · $route${known[route]!['guarded'] == true ? ' · protected' : ''}',
            labels.containsKey(route),
            (v) {
              if (v) {
                labels[route] = '';
              } else {
                labels.remove(route);
              }
            },
          ),
          if (labels.containsKey(route))
            input('Label for $route', labels[route]!, (v) => labels[route] = v),
        ],
        if (labels.length > 1) ...[
          _heading('Link order'),
          ..._reorder(
            labels.keys.toList(),
            (from, to) => update(() {
              final entries = labels.entries.toList();
              entries.insert(to, entries.removeAt(from));
              d.navigation = Map.fromEntries(entries);
            }),
          ),
        ],
      ],
    ];
  }
}
