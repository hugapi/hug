part of 'pages.dart';

// A group key creates a namespace. Its children cannot use a bare key
// belonging to a different control on the page.
String? _placementKey(Data doc, _Layer layer) {
  if (!const {'form', 'table'}.contains(layer.node['kind'])) return null;
  final key = _property(layer.node, 'key');
  if (key == null || doc['placement_styles']?[key] is! Data) return null;
  Data node = doc['page']['root'];
  for (final index in layer.path) {
    if (!_group(node) || _property(node, 'key') != null) return null;
    final children = _items(node['children']);
    if (index < 0 || index >= children.length) return null;
    node = children[index];
  }
  return _property(node, 'key') == key ? key : null;
}

/// Keep inherited values out of the write. Only the last, page-specific
/// layer is mutable. A missing page layer must never expose the module instead.
class _PageStyles {
  _PageStyles(this.scope, this.ancestors, this.rules, [this.placement]);
  final String? placement;
  final String scope;
  final List<Data> ancestors;
  Data rules;

  static _PageStyles? from(Data doc, {String? placement}) {
    final revision = doc['layout_revision'];
    if (revision is! String ||
        revision.isEmpty ||
        doc['appearance_error'] != null) {
      return null;
    }
    final layers = _items(doc['appearance']);
    final name = doc['page']?['name'];
    if (layers.length < 3 || name is! String || name != doc['name'])
      return null;
    final own = layers.last;
    final module = layers[layers.length - 2]['scope'];
    if (module is! String ||
        !module.endsWith('.py') ||
        _filename(module) != doc['settings'] ||
        own['scope'] != '$module:$name' ||
        own['rules'] is! Data)
      return null;
    if (placement != null) {
      final rules = doc['placement_styles']?[placement];
      if (rules is! Data) return null;
      return _PageStyles(
        '${own['scope']}/$placement',
        layers,
        rules,
        placement,
      );
    }
    return _PageStyles(
      own['scope'],
      layers.sublist(0, layers.length - 1),
      own['rules'],
    );
  }

  List<Widget> controls(Data doc, ValueChanged<Data> change) => [
    Text(
      'Style $scope in hug.layout.toml. Other pages and the HTML website keep their settings.',
    ),
    if (placement != null)
      Text(
        'Follows the key $placement when the control moves. Reusing this key also reuses its style.',
      ),
    if (placement == null && doc['site'] != null)
      const Text(
        'Appearance and navigation controls hug.site for this module. Removing a page override keeps those site settings.',
      ),
    Wrap(
      spacing: 8,
      children: [
        _ComparePage({
          ...doc,
          'inspecting_key': placement,
          if (placement != null)
            'placement_styles': <String, dynamic>{
              ...doc['placement_styles'] as Data,
              placement!: rules,
            }
          else
            'appearance': [
              ...ancestors,
              <String, dynamic>{'scope': scope, 'rules': rules},
            ],
        }),
        TextButton.icon(
          onPressed: rules.isEmpty ? null : () => change({}),
          icon: const Icon(Icons.restart_alt),
          label: Text(
            placement == null ? 'Reset page styles' : 'Reset control styles',
          ),
        ),
      ],
    ),
    VisualStyle(
      initiallyExpanded: true,
      site: placement == null ? doc['site'] : null,
      scope: scope,
      rules: rules,
      controlOnly: placement != null,
      ancestors: [
        ...ancestors,
        if (placement != null && doc['site'] != null)
          {
            'scope': 'hug.site',
            'rules': {'shared': siteOverrides(doc['site'])..remove('spacing')},
          },
      ],
      onChange: change,
    ),
  ];
}
