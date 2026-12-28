part of 'pages.dart';

/// Keep inherited values out of the write. Only the last, page-specific
/// layer is mutable. A missing page layer must never expose the module instead.
class _PageStyles {
  _PageStyles(this.scope, this.ancestors, this.rules);
  final String scope;
  final List<Data> ancestors;
  Data rules;

  static _PageStyles? from(Data doc) {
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
    if (doc['site'] != null)
      const Text(
        'Appearance and navigation controls hug.site for this module. Removing a page override keeps those site settings.',
      ),
    Wrap(
      spacing: 8,
      children: [
        _ComparePage({
          ...doc,
          'appearance': [
            ...ancestors,
            <String, dynamic>{'scope': scope, 'rules': rules},
          ],
        }),
        TextButton.icon(
          onPressed: rules.isEmpty ? null : () => change({}),
          icon: const Icon(Icons.restart_alt),
          label: const Text('Reset page styles'),
        ),
      ],
    ),
    VisualStyle(
      initiallyExpanded: true,
      site: doc['site'],
      scope: scope,
      rules: rules,
      ancestors: ancestors,
      onChange: change,
    ),
  ];
}
