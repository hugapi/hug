part of 'pages.dart';

enum _Scope {
  placement('This placement'),
  shared('All placements'),
  parameter('Make an input');

  const _Scope(this.label);
  final String label;
}

class _SectionEdit {
  _SectionEdit(Data doc, this.layer) {
    final node = layer.node;
    section = _items(doc['sections'])
        .firstWhere((s) => s['name'] == _property(node, 'section'));
    for (final p in _items(section['parameters'])) {
      final String key = p['name'];
      if (node['kind'] != 'section' && key != 'title') continue;
      final value = _property(node, 'arg.$key');
      if (value != null) {
        params[key] = p;
        arguments[key] = value;
      }
    }
    if (node['kind'] == 'section' &&
        section['partial'] != true &&
        section['reader'] == null &&
        section['writer'] == null) {
      for (final item in _layers(section['root'])) {
        final literal = _property(item.node, 'text');
        if (literal == null ||
            !const ['text', 'heading'].contains(item.node['kind']) ||
            _property(item.node, 'parameter') != null)
          continue;
        final key = _address(item.path);
        literals[key] = item;
        values[key] = literal;
      }
    }
    parameter = params.keys.firstOrNull;
    address = literals.keys.firstOrNull;
    scope = scopes.firstOrNull;
  }

  final _Layer layer;
  late final Data section;
  final params = <String, Data>{};
  final arguments = <String, String>{};
  final literals = <String, _Layer>{};
  final values = <String, String>{};
  final names = <String, String>{};
  String? parameter, address;
  _Scope? scope;

  List<_Scope> get scopes => [
    if (params.isNotEmpty) _Scope.placement,
    if (literals.isNotEmpty) ...[_Scope.shared, _Scope.parameter],
  ];

  Data operation() {
    if (scope == null) {
      throw const FormatException(
        'Open the full module or edit this helper in Python.',
      );
    }
    if (scope == _Scope.placement) {
      final value = arguments[parameter]!;
      return {
        'kind': 'set_section_argument',
        'path': layer.path,
        'parameter': parameter,
        'value': params[parameter]!['heading'] == true
            ? _required(value, 'heading text')
            : value,
      };
    }
    final item = literals[address]!;
    final value = values[address]!;
    return {
      'section': section['name'],
      'path': item.path,
      if (scope == _Scope.shared) ...{
        'kind': 'set_section_text',
        'value': item.node['kind'] == 'heading'
            ? _required(value, 'heading text')
            : value,
      } else ...{
        'kind': 'parameterize_section',
        'parameter': _required(names[address] ?? '', 'a public input name'),
      },
    };
  }
}

extension _SectionSettings on _EditorState {
  List<Widget> detachSettings() {
    final edit = d.sectionEdit;
    final definition = edit.section;
    final placement = _address(edit.layer.path);
    final page = d.doc!['name'];
    final root = _projectSection(edit.layer.node, definition['root']);
    final others = [
      for (final use in _items(definition['uses']))
        if (use['page'] != page ||
            _address((use['path'] as List).cast<int>()) != placement)
          '${use["page"]} · ${_address((use["path"] as List).cast<int>())}',
    ];
    return [
      Text('Only $page at $placement will change.'),
      Text(
        'Replace this call to ${definition["name"]} with its current content. '
        'You can edit it here independently. Changes to the helper will no longer reach this placement.',
      ),
      _heading('Independent content'),
      _Canvas({
        'page': {'root': root},
      })._layer((node: root, path: <int>[])),
      _heading('Shared definition'),
      Text(
        '${definition["name"]} · line ${definition["line"]} stays in Python.',
      ),
      if (others.isEmpty)
        const Text('No other visible placements.')
      else ...[
        const Text('Still linked'),
        for (final other in others) Text(other),
      ],
    ];
  }

  List<Widget> sectionSettings() {
    final edit = d.sectionEdit;
    final section = edit.section;
    final local = edit.scope == _Scope.placement;
    final uses = _items(section['uses']);
    return [
      Text("Shared helper ${section['name']} · line ${section['line']}"),
      if (section['help'] case final String help) Text(help),
      for (final role in ['reader', 'writer'])
        if (section[role] case final Data control)
          Text(
            "Only the title here changes. The $role ${control['target']} in ${control['path']} keeps its inputs, access and behavior.",
          ),
      if (section['partial'] == true)
        _banner(
          'Only some placements are visible. Reopen the whole module to review all uses.',
        ),
      if (edit.scope == null)
        const Text(
          'No editable text here. Open the full module or edit this helper in Python.',
        )
      else ...[
        Wrap(
          spacing: 8,
          children: [
            for (final option in edit.scopes)
              Semantics(
                selected: option == edit.scope,
                child: TextButton.icon(
                  icon: Icon(
                    option == edit.scope
                        ? Icons.radio_button_checked
                        : Icons.radio_button_unchecked,
                  ),
                  label: Text(option.label),
                  onPressed: () => update(() => edit.scope = option),
                ),
              ),
          ],
        ),
        if (local) ...[
          Text(
            "Only ${d.doc!['name']} at ${_address(edit.layer.path)} will change. Other placements keep their text.",
          ),
          _pick<String>('Input', edit.parameter, {
            for (final key in edit.params.keys) key: key,
          }, (key) => update(() => edit.parameter = key)),
          input(
            'Placement text',
            edit.arguments[edit.parameter]!,
            (s) => edit.arguments[edit.parameter!] = s,
            key: (edit.scope, edit.parameter),
            hint: edit.params[edit.parameter]!['help'],
            multiline: true,
          ),
        ] else ...[
          _banner(
            edit.scope == _Scope.shared
                ? 'This changes the helper everywhere it appears. Check every page, including public and protected views.'
                : 'This adds a required keyword input to the Python helper. Each known call receives the saved text explicitly. Check callers outside this module.',
          ),
          _pick<String>('Display literal', edit.address, {
            for (final entry in edit.literals.entries)
              entry.key: '${entry.key} · ${_describe(entry.value.node)}',
          }, (key) => update(() => edit.address = key)),
          if (edit.scope == _Scope.shared)
            input(
              'Shared text',
              edit.values[edit.address]!,
              (s) => edit.values[edit.address!] = s,
              key: (edit.scope, edit.address),
              multiline: true,
            )
          else ...[
            Text(
              'Saved text · ${_property(edit.literals[edit.address]!.node, "text")}',
            ),
            input(
              'New input name',
              edit.names[edit.address] ?? '',
              (s) => edit.names[edit.address!] = s,
              key: (edit.scope, edit.address),
              hint: 'Choose a public Python name, for example location.',
            ),
          ],
        ],
        _heading(local ? 'Known placements' : 'Affected placements'),
        for (final use in uses)
          Text(
            "${use['page']} · ${_address((use['path'] as List).cast<int>())}",
          ),
        const Text(
          'Review one change at a time. Other draft choices will not be saved.',
        ),
      ],
    ];
  }
}
