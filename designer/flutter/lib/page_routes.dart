part of 'pages.dart';

String? _routeOf(Data node) => switch (node['kind']) {
  'form' => _property(node, 'navigate_on_success'),
  'link' => _property(node, 'path'),
  _ => null,
};

typedef _FixedPage = ({int target, String name, String route});

_FixedPage? _fixedPage(
  Data doc,
  List<Data> pages,
  String file,
  String route, {
  bool guarded = false,
}) {
  final all = _items(doc['site_routes']);
  final matches = all.where((row) => row['route'] == route);
  if (matches.length != 1 || matches.single['guarded'] != guarded) return null;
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
    this.provider,
  });
  final _FixedPage from, to;
  final String file, revision, kind, address;
  int get target => to.target;
  String get name => to.name;
  final bool forward;
  final String? section;
  final ({String name, String path})? provider;
  String? get node => forward ? null : address;

  bool matches(Data doc, List<Data> pages) {
    if (!_sameFile(doc, file) ||
        doc['revision'] != revision ||
        doc['name'] != to.name ||
        doc['page']['route'] != to.route ||
        (provider == null
            ? doc['actor'] != null
            : _provider(doc) != provider) ||
        _fixedPage(doc, pages, file, from.route, guarded: provider != null) !=
            from ||
        _fixedPage(doc, pages, file, to.route, guarded: provider != null) != to)
      return false;
    // Protected links stay outside the public inbound index. The exact
    // origin and placement were checked in _verifyDestination.
    if (provider != null) return forward;
    if (forward) {
      final edges = _items(doc['incoming_navigation']).where(
        (edge) =>
            edge['name'] == from.name &&
            edge['route'] == from.route &&
            edge['kind'] == kind &&
            edge['node'] == address &&
            edge['section'] == section,
      );
      return edges.length == 1;
    }
    return _layers(doc['page']['root']).any((layer) {
      if (_address(layer.path) != address) return false;
      final node = layer.node;
      if (kind == 'section_link') {
        if (node['kind'] != 'section' || _property(node, 'section') != section)
          return false;
        return _items(doc['sections']).any(
          (s) =>
              s['name'] == section &&
              s['root'] is Data &&
              _sectionPaths(s['root']).contains(from.route),
        );
      }
      if (section != null) {
        return node['kind'] == kind && _property(node, 'section') == section;
      }
      return node['kind'] == (kind == 'link' ? 'link' : 'form') &&
          _routeOf(node) == from.route;
    });
  }
}

Set<String> _sectionPaths(Data root) => {
  for (final layer in _layers(root))
    if (layer.node['kind'] == 'link')
      if (_property(layer.node, 'path') case final String path) path,
};

typedef _LinkLocation = ({String address, String? section});

bool _stillLinks(Data source, _LinkLocation location, String route) {
  for (final layer in _layers(source['page']['root'])) {
    if (_address(layer.path) != location.address) continue;
    final node = layer.node;
    if (location.section == null) {
      return node['kind'] == 'link' && _routeOf(node) == route;
    }
    if (node['kind'] != 'section' ||
        _property(node, 'section') != location.section)
      return false;
    final definitions = _items(source['sections'])
        .where((s) => s['name'] == location.section);
    return definitions.length == 1 &&
        definitions.single['root'] is Data &&
        _sectionPaths(definitions.single['root']).contains(route);
  }
  return false;
}

({String name, String path})? _provider(Data page) {
  if (page['actor'] case {
    'name': final String name,
    'path': final String path,
  }) {
    if (name.isNotEmpty && path.isNotEmpty) return (name: name, path: path);
  }
  return null;
}

class _PageRoutes {
  const _PageRoutes(
    this.doc,
    this.pages,
    this.selected,
    this.follow,
    this.request,
  );
  final Request request;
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
    final from = _fixedPage(doc, pages, file, current);
    final to = _fixedPage(doc, pages, file, route);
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
      forward: source == null && (section == null || kind == 'section_link'),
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

  Future<Data> _verifyDestination(
    String file,
    _FixedPage origin,
    _FixedPage target,
    _LinkLocation location,
  ) async {
    const stale = FormatException(
      'The protected link changed. Refresh the page before reviewing it again.',
    );
    final catalog = await request({'op': 'actors'});
    if (_items(catalog['recovery']).isNotEmpty) throw stale;
    final available = _items(catalog['targets'])
        .where((t) => _names(t['surfaces']).contains('page'))
        .toList();
    bool matches(Data d) =>
        _sameFile(d, file) &&
        d['revision'] == doc['revision'] &&
        _fixedPage(
              d,
              available,
              file,
              origin.route,
              guarded: doc['actor'] != null,
            ) ==
            origin &&
        _fixedPage(d, available, file, target.route, guarded: true) == target;
    // Refreshing the catalog retires the launcher's opened targets.
    // Restore the exact source even if the destination has disappeared.
    if (_fixedPage(
          doc,
          available,
          file,
          origin.route,
          guarded: doc['actor'] != null,
        ) !=
        origin)
      throw stale;
    final source = await request({'op': 'open', 'target': origin.target});
    if (source['name'] != origin.name ||
        source['page']?['route'] != origin.route ||
        (source['actor'] != null) != (doc['actor'] != null) ||
        _provider(source) != _provider(doc) ||
        !matches(source) ||
        !_stillLinks(source, location, target.route))
      throw stale;
    final next = await request({'op': 'open', 'target': target.target});
    if (next['name'] != target.name ||
        next['page']?['route'] != target.route ||
        next['actor'] is! Data ||
        next['site_error'] != null ||
        !matches(next))
      throw stale;
    return {...next, 'file': file};
  }

  Future<void> _reviewGuarded(
    BuildContext context,
    String file,
    _FixedPage origin,
    _FixedPage target,
    _LinkLocation location,
  ) {
    late final check = _verifyDestination(file, origin, target, location);
    return showDialog<void>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: const Text('Protected link'),
        scrollable: true,
        content: FutureBuilder<Data>(
          future: check,
          builder: (_, snapshot) {
            if (snapshot.hasError)
              return const Text(
                'The protected link changed or could not be checked. Refresh the page and check recovery before trying again.',
              );
            final saved = snapshot.data;
            if (saved == null) return const Text('Checking the saved link…');
            final provider = _provider(saved);
            final same = provider != null && provider == _provider(doc);
            bool originFirst = same;
            return StatefulBuilder(
              builder: (_, update) => Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  Text('${target.name} · ${target.route}'),
                  Text(
                    'Provider ${saved["actor"]["name"]} · ${saved["actor"]["path"]}',
                  ),
                  if (same) ...[
                    TextButton.icon(
                      icon: const Icon(Icons.arrow_forward),
                      label: Text('Design ${target.name} · ${target.route}'),
                      onPressed: () {
                        Navigator.pop(dialog);
                        follow(
                          _Visit(
                            from: origin,
                            to: target,
                            file: file,
                            revision: doc['revision'],
                            kind: location.section == null
                                ? 'link'
                                : 'section_link',
                            address: location.address,
                            section: location.section,
                            forward: true,
                            provider: provider,
                          ),
                        );
                      },
                    ),
                    const Text(
                      'Both pages declare this provider. Choose where to start a fresh run.',
                    ),
                    Wrap(
                      spacing: 8,
                      children: [
                        for (final page in [origin, target])
                          ChoiceChip(
                            label: Text('Start at ${page.route}'),
                            selected: (page == origin) == originFirst,
                            onSelected: (_) =>
                                update(() => originFirst = page == origin),
                          ),
                      ],
                    ),
                  ],
                  Text(
                    originFirst
                        ? 'Sign in and follow the link in the app. Access is checked again. Leaving a form discards its draft after confirmation. Pages with live peer notices require separate sign-in.'
                        : 'Run opens this saved page separately. Stop any running app first. Sign in again. No credentials or drafts are transferred.',
                  ),
                  LaunchActions(
                    key: ValueKey(originFirst),
                    call: request,
                    target: originFirst ? origin.target : target.target,
                    document: originFirst ? {...doc, 'file': file} : saved,
                  ),
                ],
              ),
            );
          },
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog),
            child: const Text('Back to link'),
          ),
        ],
      ),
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
    if (visit == null) {
      return node['kind'] == 'link'
          ? _guardedLink(path, (address: address, section: null))
          : null;
    }
    return Align(
      alignment: Alignment.centerLeft,
      child: TextButton.icon(
        onPressed: () => follow(visit),
        icon: const Icon(Icons.arrow_forward),
        label: Text('Design ${visit.name} · $path'),
      ),
    );
  }

  // This is a distinct editor command, never live page navigation.
  Widget? _guardedLink(String path, _LinkLocation location) {
    if (doc['site_error'] != null ||
        doc['site_repair'] != null ||
        doc['revision'] is! String ||
        (doc['revision'] as String).isEmpty)
      return null;
    final entries = pages.where(
      (p) => p['target'] == selected && p['removed'] != true,
    );
    if (entries.length != 1) return null;
    final file = entries.single['file'];
    final current = doc['page']['route'];
    if (file is! String ||
        !_sameFile(doc, file) ||
        current is! String ||
        current == path)
      return null;
    final origin = _fixedPage(
      doc,
      pages,
      file,
      current,
      guarded: doc['actor'] != null,
    );
    final target = _fixedPage(doc, pages, file, path, guarded: true);
    if (origin == null ||
        origin.target != selected ||
        origin.name != doc['name'] ||
        target == null)
      return null;
    return Align(
      alignment: Alignment.centerLeft,
      child: Builder(
        builder: (context) => TextButton.icon(
          icon: const Icon(Icons.lock_outline),
          label: Text(
            location.section == null
                ? 'Review protected link'
                : 'Review protected link · $path',
          ),
          onPressed: () =>
              _reviewGuarded(context, file, origin, target, location),
        ),
      ),
    );
  }

  Iterable<Widget> sharedLinks(Data definition, String address) sync* {
    for (final path in _sectionPaths(definition['root'])) {
      final visit = _visit(
        path,
        'section_link',
        address,
        section: definition['name'],
      );
      if (visit != null) {
        yield TextButton.icon(
          onPressed: () => follow(visit),
          icon: const Icon(Icons.arrow_forward),
          label: Text('Design ${visit.name} · $path'),
        );
      } else if (definition['name'] case final String name) {
        final button = _guardedLink(path, (address: address, section: name));
        if (button != null) yield button;
      }
    }
  }

  Iterable<Widget> incoming() sync* {
    for (final edge in _items(doc['incoming_navigation'])) {
      final action = edge['kind'];
      final shared = action == 'section_link';
      if (shared && edge['section'] is! String) continue;
      if (!shared && action != 'link' && action != 'success') continue;
      if (edge['name'] is! String || edge['node'] is! String) continue;
      final visit = _visit(
        edge['route'],
        action,
        edge['node'],
        source: edge['name'],
        section: shared ? edge['section'] : null,
      );
      if (visit == null) continue;
      yield Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          onPressed: () => follow(visit),
          icon: const Icon(Icons.arrow_back),
          label: Text(
            shared
                ? 'Show link in ${visit.section} from ${visit.name} · ${visit.node}'
                : 'Show $action from ${visit.name} · ${visit.node}',
          ),
        ),
      );
    }
  }
}
