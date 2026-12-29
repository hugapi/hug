part of 'pages.dart';

/// Scoped to one opened document. A new review, reload or route must never
/// reuse focus targets from a previous tree with the same structural paths.
class _PageConnections {
  _PageConnections(Data doc) {
    final Data root = doc['page']['root'];
    // A route parameter permits focus only at a verified literal or local
    // keyed form. Keep unsupported layers out of both Run and comparison.
    final numeric = doc['page_parameter'] != null;
    final allowed = _names(doc['numeric_focus']).toSet();
    final forms = <String, _Layer?>{};
    final tables = <_Layer>[];
    for (final layer in _layers(root)) {
      final node = layer.node;
      if (numeric) {
        if (doc['actor'] != null || !allowed.contains(_address(layer.path)))
          continue;
        if (node['kind'] == 'form') {
          if (!_supportsFormFocus(node) ||
              (_property(node, 'key') ?? '').isEmpty)
            continue;
        } else if (node['kind'] != 'heading' && node['kind'] != 'text') {
          continue;
        }
      }
      if (node['kind'] == 'table') tables.add(layer);
      if (_selectable(node)) {
        final address = _address(layer.path);
        placements[address] = _name(layer);
        _anchors[address] = GlobalKey();
        if (_supportsFormFocus(node)) {
          _registerForm(layer);
        } else if (placedSection(doc, node, layer.path) case final placed?) {
          final root = _projectSection(node, placed.root);
          for (final child in _layers(root)) {
            if (child.path.isEmpty) continue;
            final item = (
              node: child.node,
              path: [...layer.path, ...child.path],
            );
            if (_supportsFormFocus(child.node)) {
              _registerForm(item, section: placed.section);
            } else if (const {
                  'row',
                  'column',
                  'text',
                  'heading',
                  'link',
                  'image',
                  'table',
                }.contains(child.node['kind']) &&
                _selectable(child.node)) {
              final at = _address(item.path);
              placements[at] = '${placed.section} › ${_name(item)}';
              _anchors[at] = GlobalKey();
            }
          }
        }
      }
      if (node['kind'] == 'form' && node['binding'] is String) {
        final String binding = node['binding'];
        forms[binding] = forms.containsKey(binding) ? null : layer;
      }
    }
    for (final table in tables) {
      final node = table.node;
      final names = <String>{
        for (final key in ['refresh_on', 'invalidate_on'])
          for (final event
              in _property(node, key)?.split(', ') ?? const <String>[])
            if (event.endsWith('.success'))
              event.substring(0, event.length - '.success'.length),
        if (node['row_edit']?['form'] case final String binding) binding,
      };
      for (final name in names) {
        final form = forms[name];
        if (form == null) continue;
        _add(form, table);
        _add(table, form);
      }
    }
  }

  // The expanded writer is a Run target at this call site. It never
  // enters the editable layer list or the connection graph.
  void _registerForm(_Layer layer, {String? section}) {
    final address = _address(layer.path);
    final name = section == null ? _name(layer) : '$section › ${_name(layer)}';
    placements[address] = name;
    formKeys[address] = GlobalKey<_FocusedFormState>();
    for (final part in _formParts(layer.node)) {
      placements['$address/$part'] = '${part.replaceAll('/', ' ')} · $name';
    }
  }

  final formKeys = <String, GlobalKey<_FocusedFormState>>{};
  final placements = <String, String>{};
  bool _selectable(Data node) => switch (node['kind']) {
    'heading' || 'text' => _property(node, 'text') != null,
    'section' ||
    'form_section' ||
    'table_section' => _property(node, 'section') != null,
    'row' || 'column' || 'form' || 'table' || 'link' || 'image' => true,
    _ => false,
  };

  final _targets = <String, List<_Layer>>{};
  final _anchors = <String, GlobalKey>{};

  void _add(_Layer source, _Layer target) {
    final id = _address(source.path);
    (_targets[id] ??= []).add(target);
    _anchors.putIfAbsent(id, () => GlobalKey());
  }

  String _name(_Layer layer) {
    final node = layer.node;
    final title = switch (node['kind']) {
      'form' => 'form ${node['binding'] ?? node['target']}',
      'link' => 'link ${_routeOf(node)}',
      'section' ||
      'table_section' ||
      'form_section' => 'section ${_property(node, 'section')}',
      'table' => 'table ${node['target']}',
      _ => node['kind'],
    };
    return '$title · ${_address(layer.path)}';
  }

  Widget? header(_Layer layer) {
    final key = _anchors[_address(layer.path)];
    if (key == null) return null;
    return Focus(
      skipTraversal: true,
      includeSemantics: false,
      child: Builder(
        key: key,
        builder: (context) {
          final active = Focus.of(context).hasPrimaryFocus;
          final colors = Theme.of(context).colorScheme;
          return Semantics(
            container: true,
            header: true,
            focusable: true,
            focused: active,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(6),
                color: active ? colors.primaryContainer : null,
                border: Border.all(
                  color: active ? colors.primary : Colors.transparent,
                  width: 2,
                ),
              ),
              child: Text(
                _name(layer),
                style: TextStyle(
                  color: active
                      ? colors.onPrimaryContainer
                      : colors.onSurfaceVariant,
                ),
              ),
            ),
          );
        },
      ),
    );
  }

  void focus(String address) {
    final path = address.split('/').first;
    final context = _anchors[path]?.currentContext;
    final form = formKeys[path]?.currentState;
    if (form != null) {
      form.select(address);
      if (path != address) return;
    }
    if (context == null) return;
    Focus.of(context).requestFocus();
    Scrollable.ensureVisible(context, alignment: 0.12);
  }

  Widget? links(_Layer layer) {
    final targets = _targets[_address(layer.path)];
    if (targets == null) return null;
    return Wrap(
      spacing: 4,
      children: [
        for (final target in targets)
          TextButton.icon(
            icon: const Icon(Icons.link, size: 18),
            label: Text('Show ${_name(target)}'),
            onPressed: () => focus(_address(target.path)),
          ),
      ],
    );
  }
}
