part of 'pages.dart';

// A drop chooses a placement. It never decides the role of a Python function.
typedef _Function = ({Data target, String role});
typedef _Place = ({List<int> parent, int index});
typedef _EditPage = void Function(
  String action,
  _Layer layer, {
  int? gap,
  String? sourceForm,
  Data? function,
});

List<Data> _sources(Data catalog, String file) {
  final actors = _items(catalog['actors']).map((a) => a['target']).toSet();
  final folder = file.split('/')..removeLast();
  return _items(catalog['targets']).where((item) {
    final path = (item['file'] as String).split('/')..removeLast();
    return path.join('/') == folder.join('/') &&
        item['removed'] != true &&
        item['standalone_only'] != true &&
        !actors.contains(item['target']) &&
        _names(item['surfaces']).isEmpty;
  }).toList();
}

bool _reader(Data source) => _names(source['fields']).every(
  (name) =>
      const ['limit', 'cursor'].contains(name) ||
      _names(source['filters']).contains(name),
);

String _required(String value, String name) {
  if (value.trim().isEmpty) throw FormatException('Enter $name.');
  return value;
}

int _number(String value, String label) {
  final n = int.tryParse(value.trim(), radix: 10);
  if (n == null || n < 1)
    throw FormatException('Use a positive whole number for $label.');
  return n;
}

class _FormSettings {
  String caption = '', focus = '';
  List<String> clear = [];
  List<String> names = [];
  void load(Data? source) {
    names = _names(source?['success_inputs']);
    clear = [];
    focus = caption = '';
  }

  Data get success => {
    'clear_on_success': clear,
    'focus_on_success': focus.isEmpty ? null : focus,
  };
}

class _TableSettings {
  List<String> columns = [];
  String manual = '', size = '20', interval = '', binding = '';
  List<String> get selected => [
    ...columns,
    if (manual.trim().isNotEmpty) ...manual.split(',').map((s) => s.trim()),
  ];
  int get rows {
    final value = _number(size, 'rows per page');
    if (value > 100) throw const FormatException('Choose 1–100 rows per page.');
    return value;
  }

  Data get options {
    final fields = selected;
    if (fields.isEmpty ||
        fields.toSet().length != fields.length ||
        fields.contains('')) {
      throw const FormatException(
        'Choose distinct public columns to show in the table.',
      );
    }
    return {
      'columns': fields,
      'page_size': rows,
      'refresh_every': interval.trim().isEmpty
          ? null
          : _number(interval, 'refresh interval'),
    };
  }
}

int _headingLevel(Data node) =>
    int.tryParse(_property(node, 'level') ?? '') ?? 1;

String _defaultCaption(Data node) =>
    defaultCaption(node['target'] as String? ?? 'Form');

class _Draft {
  bool resetDisplay = false;
  _Draft(
    this.kind,
    this.catalog, {
    this.doc,
    this.layer,
    String? placement,
    this.sketchRoot,
    this.promotion,
    int? gap,
    String? sourceForm,
    Data? function,
  }) {
    if (kind == 'create' && sketchRoot != null) {
      final taken = _items(catalog['targets']).map((t) => t['file']).toSet();
      var serial = 1;
      while (taken.contains(filename)) {
        filename = serial == 1 ? 'pages.py' : 'pages$serial.py';
        serial++;
      }
    }
    if (layer == null) return;
    final node = layer!.node;
    if (kind == 'attach') {
      filename = doc!['settings'];
      name = route = '';
    }
    if (kind == 'insert') {
      position = gap ?? _items(node['children']).length;
      if (function != null) select(function['role'], function['target']);
    }
    if (kind == 'duplicate_here') {
      move = (parent: path.sublist(0, path.length - 1), index: path.last + 1);
    }
    if (kind == 'route') route = doc!['page']['route'] ?? '';
    if (kind == 'text') text = _property(node, kind) ?? '';
    if (kind == 'button') text = _property(node, kind) ?? _defaultCaption(node);
    if (kind == 'level') level = _headingLevel(node);
    if (kind == 'set_link') {
      linkLabel = _property(node, 'label') ?? '';
      final path = _property(node, 'path');
      if (linkPages.containsKey(path)) linkRoute = path;
    }
    if (kind == 'set_image') {
      final path = _property(node, 'path') ?? '';
      for (final prefix in mounts) {
        if (path.startsWith('$prefix/')) {
          mount = prefix;
          filenamePng = path.substring(prefix.length + 1);
          break;
        }
      }
      final value = _property(node, 'alt');
      alt = value ?? '';
      decorative = value == '';
    }
    if (kind == 'set_success_destination')
      destination = _property(node, 'navigate_on_success') ?? '';
    if (kind == 'set_form_success') {
      form.names = _names(doc!['success_inputs']?[_address(layer!.path)]);
      final value = _property(node, 'clear_on_success') ?? '';
      form.clear = value.isEmpty ? [] : value.split(', ');
      form.focus = _property(node, 'focus_on_success') ?? '';
    }
    if (kind == 'set_row_edit')
      correction = _RowCorrection(doc!['page']['root'], node);
    if (kind == 'set_table_filters') filters = _PageFilters.read(doc!, layer!)!;
    if (kind == 'set_table_options') {
      table.columns = List.of(_names(node['fields']));
      table.size = _property(node, 'page_size') ?? '20';
      table.interval = _property(node, 'refresh_every') ?? '';
    }
    if (kind == 'connect') {
      events = _TableEvents(node, sourceForm);
    }
    if (kind == 'page_style')
      styles = _PageStyles.from(doc!, placement: placement)!;
    if (kind == 'website') text = doc!['website']?['css'] ?? '';
    if (kind == 'site') {
      final site = doc!['site'];
      accent = site?['accent'] ?? '';
      font = site?['font'] ?? '';
      spacing = site?['spacing'] ?? '';
      for (final entry in site?['navigation'] ?? const []) {
        navigation[entry[1]] = entry[0];
      }
    }
    if (kind == 'edit_section' || kind == 'detach_section')
      sectionEdit = _SectionEdit(doc!, layer!);
    if (kind == 'insert_section')
      position = gap ?? _items(node['children']).length;
  }

  final String kind;
  final Data catalog;
  final Data? doc;
  final Data? sketchRoot, promotion;
  late final links = _NavigationSketch(ordinary: sketchRoot == null);
  final _Layer? layer;
  bool changed = false;
  late final _PageStyles styles;
  String heading = 'Welcome',
      text = '',
      route = '/',
      name = 'home',
      filename = 'app.py';
  int level = 2, position = 0;
  String component = 'text';
  Data? actor, writer, reader;
  bool repeat = false;
  late final _TableEvents events;
  late final _PageFilters filters;
  final form = _FormSettings();
  var table = _TableSettings();
  String accent = '', font = '', spacing = '';
  _RowCorrection? correction;
  String destination = '';
  String? linkRoute, mount;
  String linkLabel = '', alt = '', filenamePng = '';
  bool decorative = false;
  Map<String, Data> get linkPages => {
    for (final p in _items(doc!['site_routes']))
      if (p['guarded'] is bool) p['route']: p,
  };
  List<String> get mounts => _names(doc!['asset_prefixes']);
  String get selectedRoute {
    if (!linkPages.containsKey(linkRoute))
      throw const FormatException('Choose a page in this module.');
    return linkRoute!;
  }

  String get imagePath {
    if (!mounts.contains(mount))
      throw const FormatException('Choose a declared asset mount.');
    if (!filenamePng.toLowerCase().endsWith('.png') ||
        filenamePng
            .split('/')
            .any(
              (s) =>
                  s.isEmpty ||
                  s.startsWith('.') ||
                  s.endsWith('.') ||
                  RegExp(r'[^A-Za-z0-9_.-]').hasMatch(s),
            )) {
      throw const FormatException(
        'Enter a relative PNG path such as photos/desk.png under the selected mount.',
      );
    }
    return '$mount/$filenamePng';
  }

  String get imageAlt => decorative
      ? ''
      : _required(alt, 'a text alternative or mark the image as decorative');
  // Omitted site settings inherit the page appearance. In particular,
  // Default must not resolve to an explicit Comfortable (18 px) in preview.
  Data get siteAppearance => {
    'accent': accent.isEmpty ? null : accent,
    'font': font.isEmpty ? null : font,
    'spacing': spacing.isEmpty ? null : spacing,
  };

  bool resetSite = false, resetCss = false;
  Map<String, String> navigation = {};
  _Place? move;
  Data? section;
  late final _SectionEdit sectionEdit;
  final arguments = <String, String>{};

  String get title => switch (kind) {
    'create' => 'New page',
    'attach' => 'Add a page to this file',
    'insert' => 'Insert component',
    'insert_section' => 'Insert shared section',
    'edit_section' => 'Edit shared section',
    'extract_section' => 'Create shared section',
    'detach_section' => 'Detach section',
    'text' => 'Edit text',
    'button' => 'Edit button caption',
    'level' => 'Change heading level',
    'set_link' => 'Edit link',
    'set_image' => 'Edit image',
    'set_form_success' => 'After form success',
    'set_success_destination' => 'Success destination',
    'set_table_options' => 'Table settings',
    'reset_result' => 'Reset table view',
    'set_table_filters' => 'Table filters',
    'set_row_edit' => 'Row editing',
    'connect' =>
      bindings.length == 1 && events.previousNotice == null
          ? 'Connect a form'
          : 'Edit table events',
    'move_component' => 'Move component',
    'duplicate_here' => 'Duplicate component',
    'copy_component' => 'Copy component',
    'remove_component' => 'Remove component',
    'site' => 'Appearance and navigation',
    'website' => 'Website CSS',
    'page_style' => 'Page styles',
    'route' => 'Change route',
    _ => throw StateError('Unknown page operation'),
  };
  bool get composing => kind == 'create' || kind == 'attach';
  List<Data> get sources => _sources(catalog, doc?['settings'] ?? 'app.py');
  List<int> get path => layer!.path;
  String get binding => '${writer!['name']}_form';
  List<String> get bindings => [
    if (composing && writer != null) binding,
    if (!composing)
      for (final l in _layers(doc!['page']['root']))
        if (l.node['kind'] == 'form' && l.node['binding'] is String)
          l.node['binding'],
  ];

  void select(String role, Data? target) {
    if (!composing) component = role;
    if (role == 'form') {
      if (identical(writer, target)) return;
      if (target == null) links.placement.remove(role);
      writer = target;
      form.load(target);
      if (composing) table.binding = '';
    } else if (role == 'table') {
      if (identical(reader, target)) return;
      if (target == null) links.placement.remove(role);
      reader = target;
      table = _TableSettings();
    }
    repeat = false;
  }

  Data _component(String type, {bool preview = false}) {
    if (type == 'link')
      return {
        'kind': 'link',
        'path': selectedRoute,
        'label': _required(linkLabel, 'a link label'),
      };
    if (type == 'image')
      return {'kind': 'image', 'path': imagePath, 'alt': imageAlt};
    if (type == 'form') {
      if (writer == null) throw const FormatException('Select a form action.');
      return {
        'kind': 'form',
        'target': _source(writer!),
        'binding': binding,
        'button': form.caption.isEmpty ? null : form.caption,
        ...form.success,
      };
    }
    if (type == 'table') {
      if (reader == null) throw const FormatException('Select a table reader.');
      return {
        'kind': 'table',
        'target': _source(reader!),
        if (preview) ...{
          'columns': table.selected,
          'page_size': table.size,
          'refresh_every': table.interval,
        } else
          ...table.options,
        'refresh_on': table.binding.isEmpty ? null : table.binding,
      };
    }
    final content = _required(text, 'the component text');
    if (type == 'row' || type == 'column') {
      return {
        'kind': type,
        'children': [
          {'kind': 'text', 'text': content},
        ],
      };
    }
    return {
      'kind': type,
      'text': content,
      if (type == 'heading') 'level': level,
    };
  }

  bool get sketchHasControls =>
      sketchRoot != null &&
      _layers(sketchRoot!).any((l) => l.node['kind'] == 'form');

  Data root({bool preview = false}) =>
      sketchRoot ??
      {
        'kind': 'column',
        'children': [
          {
            'kind': 'heading',
            'level': 1,
            'text': preview ? heading : _required(heading, 'a page heading'),
          },
          if (text.trim().isNotEmpty) _component('text'),
          if (writer != null) _component('form'),
          if (reader != null) _component('table', preview: preview),
        ],
      };

  Data _creation() {
    final layout = root();
    return {
      'intent': {
        'kind': 'create_page',
        'path': _filename(_required(filename, 'a file name')),
        'name': _required(name, 'a page function'),
        'route': _required(route, 'a route'),
        'root': links.first(layout),
      },
      if (actor != null) 'actor': _source(actor!),
      if (promotion != null) 'promotion': promotion,
      ...links.changes(this, layout),
    };
  }

  Data command(int? target) {
    if (kind == 'create') {
      if (filename != _filename(filename))
        throw const FormatException('Choose a Python file in this folder.');
      return {'op': 'create', ..._creation()};
    }
    final base = {'target': target, 'revision': doc!['revision']};
    if (kind == 'reset_result') {
      final key = _placementKey(doc!, layer!, result: true);
      if (key == null)
        throw const FormatException('Reopen this table to check its view.');
      return {
        'op': 'page_style',
        ...base,
        'layout_revision': doc!['layout_revision'],
        'placement': key,
        'reset_result': true,
        'rules': <String, dynamic>{},
      };
    }
    if (kind == 'page_style') {
      return {
        'op': 'page_style',
        ...base,
        'layout_revision': doc!['layout_revision'],
        if (styles.placement != null) 'placement': styles.placement,
        'rules': styles.rules,
      };
    }
    if (kind == 'website') {
      return {
        'op': 'website',
        ...base,
        'css': resetCss || (text.isEmpty && doc!['website'] == null)
            ? null
            : text,
      };
    }
    if (kind == 'button' || kind == 'level' || kind == 'text') {
      return {
        'op': 'manage',
        ...base,
        'operation': {
          'kind': 'set_display',
          'path': path,
          'property': kind,
          'value': switch (kind) {
            'text' => _required(text, 'text'),
            _ when resetDisplay => null,
            'level' => level.toString(),
            _ => _required(text, 'a button caption'),
          },
        },
      };
    }
    if (kind == 'edit_section') {
      return {'op': 'manage', ...base, 'operation': sectionEdit.operation()};
    }
    final values = switch (kind) {
      'attach' => _creation(),
      'route' => {'route': _required(route, 'a route')},
      'insert' => {
        'parent': path,
        'index': position,
        'component': _component(component),
        if (repeat && (component == 'form' || component == 'table'))
          'repeat': true,
      },
      'move_component' || 'copy_component' || 'duplicate_here' =>
        move == null
            ? throw FormatException(
                kind == 'move_component'
                    ? 'Choose where to move this component.'
                    : 'Choose where to copy this component.',
              )
            : {'path': path, 'parent': move!.parent, 'index': move!.index},
      'remove_component' || 'detach_section' => {'path': path},
      'set_link' => {
        'path': path,
        'label': _required(linkLabel, 'a link label'),
        'destination': selectedRoute,
      },
      'set_image' => {'path': path, 'image_path': imagePath, 'alt': imageAlt},
      'set_success_destination' => {
        'path': path,
        'destination': destination.isEmpty ? null : destination,
      },
      'set_form_success' => {'path': path, ...form.success},
      'set_table_options' => {'path': path, ...table.options},
      'set_table_filters' => {
        'path': path,
        'filters': List<String>.of(filters.selected),
      },
      'set_row_edit' => {'path': path, 'edit': correction!.edit},
      'connect' => events.values(path, bindings),
      'site' => {
        'site': resetSite
            ? null
            : {
                'navigation': [
                  for (final e in navigation.entries)
                    [_required(e.value, 'a navigation label'), e.key],
                ],
                ...siteAppearance,
              },
      },
      'extract_section' => {
        'path': path,
        'name': _required(text, 'a section function name'),
      },
      'insert_section' =>
        section == null
            ? throw const FormatException('Choose a shared section.')
            : {
                'parent': path,
                'index': position,
                'section': section!['name'],
                'arguments': arguments,
              },
      _ => throw const FormatException('This change needs a Python edit.'),
    };
    return {
      'op': 'manage',
      ...base,
      'operation': {
        'kind': kind == 'duplicate_here' ? 'copy_component' : kind,
        ...values,
      },
    };
  }
}

class _Editor extends StatefulWidget {
  const _Editor({super.key, required this.draft, this.previewImage});
  final Future<Data> Function()? previewImage;
  final _Draft draft;
  @override
  State<_Editor> createState() => _EditorState();
}

class _EditorState extends State<_Editor> {
  _Draft get d => widget.draft;
  void update(VoidCallback edit) {
    setState(() {
      d.changed = true;
      edit();
    });
  }

  Widget input(
    String label,
    String value,
    ValueChanged<String> change, {
    Object? key,
    String? hint,
    bool multiline = false,
  }) => Padding(
    key: ValueKey(key ?? label),
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: TextFormField(
      initialValue: value,
      decoration: InputDecoration(
        labelText: label,
        helperText: hint,
        helperMaxLines: 5,
      ),
      maxLines: multiline ? null : 1,
      onChanged: (v) {
        d.changed = true;
        change(v);
      },
    ),
  );

  Widget check(String text, bool value, ValueChanged<bool> change) =>
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: value,
        title: Text(text),
        onChanged: (v) => update(() => change(v == true)),
      );

  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 740),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (d.doc != null) ...[
            Text('${d.doc!['settings']} · ${d.doc!['name']}'),
            if (d.doc!['actor'] != null) _identity(d.doc!),
          ],
          if (d.composing)
            ...compose()
          else if (d.kind == 'insert')
            ...insert()
          else
            ...settings(),
        ],
      ),
    ),
  );

  List<Widget> compose() {
    final actors = _items(d.catalog['actors']);
    return [
      _heading('Page details'),
      if (d.sketchRoot == null) ...[
        input('Page heading', d.heading, (s) => update(() => d.heading = s)),
        input(
          'Introduction',
          d.text,
          (s) => update(() => d.text = s),
          multiline: true,
        ),
      ],
      if (d.kind == 'create')
        input('New Python file', d.filename, (s) => d.filename = s),
      input('Page function', d.name, (s) => d.name = s),
      input('Route', d.route, (s) => update(() => d.route = s)),
      if (actors.isNotEmpty &&
          !d.sketchHasControls &&
          d.links.destinations.isEmpty)
        _pick<int>(
          'Access provider',
          d.actor?['target'] ?? -1,
          {
            -1: 'None · public page',
            for (final a in actors) a['target']: _title(a),
          },
          (v) => update(
            () => d.actor = actors.where((a) => a['target'] == v).firstOrNull,
          ),
        ),
      if (d.sketchRoot case final root?) ...[
        _banner(
          d.promotion != null
              ? 'Anyone who reaches this page can submit the form. The table reads on opening and after each successful submission. Review its public columns and the effects of both functions.'
              : d.sketchHasControls
              ? 'Anyone who reaches the page can submit its forms and see their results. Check writes and public data.'
              : d.actor == null
              ? 'Anyone who reaches this route can read this content.'
              : 'Verify that ${_title(d.actor!)} authenticates requests before showing this content.',
        ),
        _heading('Canvas content'),
        const Text('Return to the canvas to edit this content before saving.'),
        if (d.links.destinations.isEmpty)
          for (final layer in _layers(root)) _sketchLayer(layer),
      ] else ...[
        _banner(
          d.actor == null
              ? 'Anyone who reaches this route can use its controls and see the displayed data.'
              : 'Verify that ${_title(d.actor!)} authenticates requests. Check access inside the writer and reader.',
        ),
        _heading('Add a form or table'),
        if (d.sources.isEmpty)
          const Text(
            'No eligible sibling functions. You can save the page now and add controls after implementing functions in Python.',
          )
        else ...[
          _Sources(d.sources, (choice) => choose(choice.role, choice.target)),
          ...role('form'),
          ...role('table'),
        ],
      ],
      if (d.kind == 'create' && d.actor == null) ...links(),
    ];
  }

  Widget _sketchLayer(_Layer layer) {
    final node = layer.node;
    final label = switch (node['kind']) {
      'heading' => 'Heading ${node['level']}',
      'text' => 'Paragraph',
      'column' => 'Column',
      'row' => 'Row',
      'form' => 'Form · ${node['target']['name']}',
      'table' => 'Table · ${node['target']['name']}',
      _ => '${node['kind']}',
    };
    return Padding(
      padding: EdgeInsetsDirectional.only(
        start: layer.path.length.clamp(0, 4) * 14.0,
        top: 12,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '${_address(layer.path)} · $label',
            style: Theme.of(context).textTheme.labelLarge,
          ),
          if (node['text'] case final String text) Text(text),
          if (node['kind'] == 'form' || node['kind'] == 'table')
            ...controlPreview(node),
        ],
      ),
    );
  }

  List<Widget> insert() => [
    position(),
    _pick(
      'Component',
      d.component,
      {
        'text': 'Text',
        if (d.linkPages.isNotEmpty) 'link': 'Page link',
        if (d.mounts.isNotEmpty) 'image': 'Local PNG',
        'heading': 'Heading',
        'form': 'Form',
        'table': 'Table',
        'row': 'Row with text',
        'column': 'Column with text',
      },
      (s) => update(() {
        d.component = s;
        d.repeat = false;
      }),
    ),
    if (d.component == 'link')
      ...linkSettings()
    else if (d.component == 'image')
      ...imageSettings()
    else if (d.component == 'form' || d.component == 'table') ...[
      ...role(d.component),
      check(
        'Repeat an existing placement with a distinct key',
        d.repeat,
        (v) => d.repeat = v,
      ),
    ] else ...[
      input('Text', d.text, (s) => d.text = s, multiline: true),
      if (d.component == 'heading')
        _pick('Heading level', d.level, {
          for (int i = 1; i <= 6; i++) i: 'Level $i',
        }, (i) => update(() => d.level = i)),
    ],
  ];

  Widget position() {
    final children = _items(d.layer!.node['children']);
    return _pick('Position', d.position, {
      for (final (i, node) in children.indexed)
        i: 'Before ${i + 1} · ${_describe(node)}',
      children.length: 'At the end',
    }, (v) => update(() => d.position = v));
  }

  // DropdownButtonFormField eagerly selects the proposed function. Rebuild
  // just that picker on cancel so the displayed value still matches review.
  final _pickerRevision = <String, int>{};
  Future<void> choose(String role, Data? target) async {
    final form = role == 'form';
    final prior = form ? d.writer : d.reader;
    if (identical(prior, target)) return;
    final lost = [
      if (form && d.form.caption.isNotEmpty) 'button caption',
      if (form && d.form.clear.isNotEmpty) 'fields to clear',
      if (form && d.form.focus.isNotEmpty) 'focus after success',
      if (!form && d.table.selected.isNotEmpty) 'column choices',
      if (!form && d.table.size != '20') 'rows per page',
      if (!form && d.table.interval.isNotEmpty) 'polling interval',
      if ((!form || d.composing) && d.table.binding.isNotEmpty)
        'refresh after success',
      if (d.repeat) 'repeat placement',
    ];
    final page = d.links.placement[role];
    if (prior != null && (lost.isNotEmpty || page != null)) {
      final action = target == null ? 'Remove' : 'Replace';
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text('$action $role?'),
          scrollable: true,
          content: Text(
            [
              if (target == null)
                'Remove ${_title(prior)} from the draft.'
              else
                'Use ${_title(target)} in place of ${_title(prior)} on the same page.',
              if (page != null) 'Destination · ${page.path}',
              if (lost.isNotEmpty)
                'These draft settings will be cleared — ${lost.join(', ')}.',
            ].join('\n\n'),
          ),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => Navigator.pop(context, false),
              child: Text('Keep $role'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text('$action $role'),
            ),
          ],
        ),
      );
      if (!mounted) return;
      if (confirmed != true) {
        setState(
          () => _pickerRevision[role] = (_pickerRevision[role] ?? 0) + 1,
        );
        return;
      }
    }
    update(() => d.select(role, target));
  }

  List<Widget> role(String role) {
    final form = role == 'form';
    final source = form ? d.writer : d.reader;
    final candidates = d.sources.where((s) => form || _reader(s));
    final label = form ? 'Form action' : 'Table reader';
    return [
      _Drop(
        role: role,
        accept: (choice) => choose(role, choice.target),
        child: KeyedSubtree(
          key: ValueKey((role, _pickerRevision[role])),
          child: _pick<int>(
            label,
            source?['target'] ?? -1,
            {
              -1: form ? 'No form' : 'No table',
              for (final t in candidates) t['target']: _title(t),
            },
            (id) => choose(
              role,
              candidates.where((s) => s['target'] == id).firstOrNull,
            ),
          ),
        ),
      ),
      if (source != null)
        if (form) ...[
          Text('Public inputs · ${_names(source['fields']).join(', ')}'),
          input(
            'Button caption',
            d.form.caption,
            (v) => update(() => d.form.caption = v),
            key: source['target'],
          ),
          ...success(),
        ] else ...[
          ...columns(_names(source['table_columns'])),
          ...refresh(),
        ],
    ];
  }

  List<Widget> success() {
    final form = d.form;
    final route = d.kind == 'set_form_success'
        ? _property(d.layer!.node, 'navigate_on_success')
        : null;
    return [
      if (form.names.isNotEmpty) ...[
        _heading('After a successful submission'),
        for (final name in form.names)
          check('Clear $name', form.clear.contains(name), (v) {
            if (v) {
              form.clear.add(name);
            } else {
              form.clear.remove(name);
            }
          }),
        if (route != null)
          Text(
            'This form opens $route in Flutter. Choose Stay on this page under Success destination before setting focus.',
          )
        else
          _pick('Focus after success', form.focus, {
            '': 'Leave focus unchanged',
            for (final name in form.names) name: name,
          }, (s) => update(() => form.focus = s)),
        if (d.kind == 'set_form_success' &&
            d.doc!['actor'] == null &&
            _property(d.layer!.node, 'destructive') != 'true' &&
            _destinations(d.doc!).isNotEmpty &&
            route == null)
          const Text(
            'To open another Flutter page, save with focus unchanged and choose Success destination on the form.',
          ),
      ],
    ];
  }

  List<Widget> columns(List<String> known) {
    final t = d.table;
    return [
      _heading('Public columns'),
      if (d.kind != 'set_table_options') ...[
        if (known.isNotEmpty)
          const Text(
            'Select columns in display order. Unselected fields stay out of this table.',
          ),
        if (known.isNotEmpty)
          Wrap(
            spacing: 8,
            children: [
              for (final field in known)
                FilterChip(
                  label: Text(field),
                  selected: t.columns.contains(field),
                  onSelected: (yes) => update(() {
                    if (yes) {
                      t.columns.add(field);
                    } else {
                      t.columns.remove(field);
                    }
                  }),
                ),
            ],
          ),
        if (known.isEmpty)
          input(
            'Column names',
            t.manual,
            (v) => t.manual = v,
            key: (t, 'names'),
            hint: 'Separate public column names with commas. Verify their visibility in the reader.',
          ),
      ],
      if (d.kind == 'set_table_options' &&
          _placementKey(d.doc!, d.layer!, result: true) != null)
        Text(
          'This view uses ${t.columns.join(", ")} in that order. Choose Reset table view before reordering columns or adding row editing.',
        )
      else if (t.columns.isNotEmpty)
        ..._reorder(
          t.columns,
          (from, to) =>
              update(() => t.columns.insert(to, t.columns.removeAt(from))),
        ),
      input(
        'Rows per page',
        t.size,
        (s) => update(() => t.size = s),
        key: (t, 'size'),
      ),
      input(
        'Refresh interval in seconds',
        t.interval,
        (s) => update(() => t.interval = s),
        key: (t, 'interval'),
        hint:
            'Leave blank for no polling. Polling repeatedly calls the reader.',
      ),
    ];
  }

  List<Widget> refresh() {
    final bindings = d.bindings;
    return [
      if (d.composing && d.writer != null && d.links.separated)
        const Text(
          'Move the form and table to the same page to enable refresh after success.',
        )
      else if (d.composing && d.writer != null)
        check(
          'Refresh table after success',
          d.table.binding.isNotEmpty,
          (value) => d.table.binding = value ? d.binding : '',
        )
      else if (!d.composing)
        _pick('Refresh after', d.table.binding, {
          '': 'No connection',
          for (final name in bindings) name: '$name.success',
        }, (s) => update(() => d.table.binding = s)),
    ];
  }
}

List<Widget> _reorder(List<String> names, void Function(int, int) move) => [
  for (final (i, name) in names.indexed)
    Row(
      children: [
        Expanded(child: Text('${i + 1} · $name')),
        IconButton(
          onPressed: i == 0 ? null : () => move(i, i - 1),
          tooltip: 'Move $name up',
          icon: Icon(
            Icons.arrow_upward,
            semanticLabel: kIsWeb ? null : 'Move $name up',
          ),
        ),
        IconButton(
          onPressed: i == names.length - 1 ? null : () => move(i, i + 1),
          tooltip: 'Move $name down',
          icon: Icon(
            Icons.arrow_downward,
            semanticLabel: kIsWeb ? null : 'Move $name down',
          ),
        ),
      ],
    ),
];
