part of 'pages.dart';

String? _routeOf(Data node) => switch (node['kind']) {
  'form' => _property(node, 'navigate_on_success'),
  'link' => _property(node, 'path'),
  _ => null,
};

typedef _PublicPage = ({int target, String name, String route});

_PublicPage? _publicPage(
  Data doc,
  List<Data> pages,
  String file,
  String route,
) {
  final all = _items(doc['site_routes']);
  final matches = all.where((row) => row['route'] == route);
  if (matches.length != 1 || matches.single['guarded'] != false) return null;
  final name = matches.single['name'];
  if (name is! String || all.where((row) => row['name'] == name).length != 1)
    return null;
  final visible = pages.where(
    (p) => p['file'] == file && p['name'] == name && p['removed'] != true,
  );
  if (visible.length != 1 || visible.single['target'] is! int) return null;
  return (target: visible.single['target'] as int, name: name, route: route);
}

// Document settings are module basenames. Use the selected catalog entry
// for the actual project-relative path, including any package prefix.
bool _sameFile(Data doc, String file) =>
    doc['settings'] == _filename(file.replaceAll('\\', '/'));

/// A jump refers to one exact placement on one saved module snapshot.
/// A second link to the same destination must not stand in for the first.
class _Visit {
  const _Visit({
    required this.from,
    required this.to,
    required this.file,
    required this.revision,
    required this.kind,
    required this.address,
    required this.forward,
    this.section,
  });
  final _PublicPage from, to;
  final String file, revision, kind, address;
  int get target => to.target;
  String get name => to.name;
  final bool forward;
  final String? section;
  String? get node => forward ? null : address;

  bool matches(Data doc, List<Data> pages) {
    if (!_sameFile(doc, file) ||
        doc['revision'] != revision ||
        doc['name'] != to.name ||
        doc['page']['route'] != to.route ||
        doc['actor'] != null ||
        _publicPage(doc, pages, file, from.route) != from ||
        _publicPage(doc, pages, file, to.route) != to)
      return false;
    if (forward) {
      final edges = _items(doc['incoming_navigation']).where(
        (edge) =>
            edge['name'] == from.name &&
            edge['route'] == from.route &&
            edge['kind'] == kind &&
            edge['node'] == address,
      );
      return edges.length == 1;
    }
    return _layers(doc['page']['root']).any((layer) {
      if (_address(layer.path) != address) return false;
      final node = layer.node;
      if (section != null) {
        return node['kind'] == kind && _property(node, 'section') == section;
      }
      return node['kind'] == (kind == 'link' ? 'link' : 'form') &&
          _routeOf(node) == from.route;
    });
  }
}

class _PageRoutes {
  const _PageRoutes(this.doc, this.pages, this.selected, this.follow);
  final int? selected;
  final Data doc;
  final List<Data> pages;
  final ValueChanged<_Visit> follow;

  _Visit? _visit(
    String route,
    String kind,
    String address, {
    String? section,
    String? source,
  }) {
    final id = selected;
    if (id == null) return null;
    final entries = pages.where((p) => p['target'] == id);
    if (entries.length != 1) return null;
    final file = entries.single['file'];
    final current = doc['page']['route'];
    final revision = doc['revision'];
    if (file is! String ||
        !_sameFile(doc, file) ||
        current is! String ||
        revision is! String ||
        revision.isEmpty ||
        route == current ||
        doc['actor'] != null)
      return null;
    final from = _publicPage(doc, pages, file, current);
    final to = _publicPage(doc, pages, file, route);
    if (from == null ||
        from.target != id ||
        from.name != doc['name'] ||
        to == null)
      return null;
    if (source != null && source != to.name) return null;
    return _Visit(
      from: from,
      to: to,
      file: file,
      revision: revision,
      kind: kind,
      address: address,
      forward: source == null && section == null,
      section: section,
    );
  }

  Widget? placement(Data use, Data call) {
    final helper = _property(call, 'section');
    if (helper == null || doc['actor'] != null || use['page'] == doc['name'])
      return null;
    final destinations = _items(doc['site_routes'])
        .where((row) => row['name'] == use['page']);
    if (destinations.length != 1 || destinations.single['route'] is! String)
      return null;
    final address = _address((use['path'] as List).cast<int>());
    final visit = _visit(
      destinations.single['route'],
      call['kind'],
      address,
      section: helper,
    );
    if (visit == null) return null;
    return TextButton.icon(
      onPressed: () => follow(visit),
      icon: const Icon(Icons.arrow_forward),
      label: Text('Show $helper on ${visit.name} · $address'),
    );
  }

  Widget? destination(Data node, String address) {
    final path = _routeOf(node);
    if (path == null) return null;
    final visit = _visit(
      path,
      node['kind'] == 'link' ? 'link' : 'success',
      address,
    );
    if (visit == null) return null;
    return Align(
      alignment: Alignment.centerLeft,
      child: TextButton.icon(
        onPressed: () => follow(visit),
        icon: const Icon(Icons.arrow_forward),
        label: Text('Design ${visit.name} · $path'),
      ),
    );
  }

  Iterable<Widget> incoming() sync* {
    for (final edge in _items(doc['incoming_navigation'])) {
      final action = edge['kind'];
      if (action != 'link' && action != 'success') continue;
      if (edge['name'] is! String || edge['node'] is! String) continue;
      final visit = _visit(
        edge['route'],
        action,
        edge['node'],
        source: edge['name'],
      );
      if (visit == null) continue;
      yield Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          onPressed: () => follow(visit),
          icon: const Icon(Icons.arrow_back),
          label: Text('Show $action from ${visit.name} · ${visit.node}'),
        ),
      );
    }
  }
}
