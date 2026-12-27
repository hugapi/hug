part of 'pages.dart';

String? _routeOf(Data node) => switch (node['kind']) {
  'form' => _property(node, 'navigate_on_success'),
  'link' => _property(node, 'path'),
  _ => null,
};

/// Addresses only make sense within the same file, route and connection.
class _Visit {
  const _Visit(
    this.target,
    this.file,
    this.name,
    this.route,
    this.node,
    this.kind,
    this.destination, {
    this.sectionRevision,
  });
  final int target;
  final String file, name, route, destination;
  final String? node, kind, sectionRevision;

  bool matches(Data doc) {
    if (doc['settings'] != file ||
        doc['name'] != name ||
        doc['page']['route'] != route ||
        doc['actor'] != null)
      return false;
    if (sectionRevision != null) {
      return doc['revision'] == sectionRevision &&
          _layers(doc['page']['root']).any(
            (layer) =>
                _address(layer.path) == node &&
                layer.node['kind'] == kind &&
                _property(layer.node, 'section') == destination,
          );
    }
    if (node == null) {
      return _items(doc['incoming_navigation'])
          .any((edge) => edge['route'] == destination && edge['kind'] == kind);
    }
    return _layers(doc['page']['root']).any(
      (l) =>
          _address(l.path) == node &&
          l.node['kind'] == (kind == 'link' ? 'link' : 'form') &&
          _routeOf(l.node) == destination,
    );
  }
}

class _PageRoutes {
  const _PageRoutes(this.doc, this.pages, this.follow);
  final Data doc;
  final List<Data> pages;
  final ValueChanged<_Visit> follow;

  _Visit? _visit(String route, String kind, [Data? source]) {
    final file = doc['settings'];
    final current = doc['page']['route'];
    if (file is! String ||
        current is! String ||
        route == current ||
        doc['actor'] != null)
      return null;
    final all = _items(doc['site_routes']);
    final origin = all.where((r) => r['route'] == current);
    if (origin.length != 1 ||
        origin.single['name'] != doc['name'] ||
        origin.single['guarded'] != false)
      return null;
    final routes = all.where((r) => r['route'] == route);
    if (routes.length != 1 || routes.single['guarded'] != false) return null;
    final name = routes.single['name'];
    if (source != null && source['name'] != name) return null;
    final matches = pages.where(
      (p) => p['name'] == name && p['file'] == file && p['removed'] != true,
    );
    if (matches.length != 1 || matches.single['target'] is! int) return null;
    return _Visit(
      matches.single['target'],
      file,
      name,
      route,
      source?['node'],
      kind,
      current,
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
    final page = _visit(destinations.single['route'], call['kind']);
    if (page == null) return null;
    final address = _address((use['path'] as List).cast<int>());
    final visit = _Visit(
      page.target,
      page.file,
      page.name,
      page.route,
      address,
      call['kind'],
      helper,
      sectionRevision: doc['revision'],
    );
    return TextButton.icon(
      onPressed: () => follow(visit),
      icon: const Icon(Icons.arrow_forward),
      label: Text('Show $helper on ${page.name} · $address'),
    );
  }

  Widget? destination(Data node) {
    final path = _routeOf(node);
    if (path == null) return null;
    final visit = _visit(path, node['kind'] == 'link' ? 'link' : 'success');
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
      final visit = _visit(edge['route'], edge['kind'], edge);
      if (visit == null) continue;
      final action = visit.kind == 'link' ? 'link' : 'success';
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
