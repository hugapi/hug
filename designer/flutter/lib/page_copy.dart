part of 'pages.dart';

/// The planner rechecks the same page, provider, destination and source
/// revision. Only offer a copy when its direct dependencies travel with it.
extension _CopyActions on _Canvas {
  bool _canCopy(_Layer layer) {
    if (doc['page_parameter'] != null || !canWire) return false;
    final contents = _layers(layer.node, layer.path).toList();
    final local = <String>{};
    for (final item in contents) {
      final name = item.node['binding'];
      if (item.node['kind'] == 'form' && name is String && !local.add(name))
        return false;
    }
    for (final item in contents) {
      final node = item.node;
      switch (node['kind']) {
        case 'row':
        case 'column':
        case 'text':
        case 'heading':
        case 'image':
          break;
        case 'section':
          final matches = _items(
            doc['sections'],
          ).where((section) => section['name'] == _property(node, 'section'));
          if (matches.length != 1 || matches.single['partial'] == true)
            return false;
        case 'table':
          if (node['row_edit'] != null ||
              _property(node, 'notify_peers') != null)
            return false;
          final events = [
            for (final key in ['refresh_on', 'invalidate_on'])
              if (_property(node, key) case final String value) value,
          ];
          if (events.isNotEmpty &&
              (events.length != 1 ||
                  !local.any((name) => events.single == '$name.success')))
            return false;
        case 'link':
        case 'form':
          if (node['library_target'] != null) return false;
          final route = _routeOf(node);
          final kind = node['kind'] == 'link' ? 'link' : 'success';
          if (route == null) {
            if (kind == 'link') return false;
          } else if (routes?._visit(route, kind, _address(item.path)) == null) {
            return false;
          }
        default:
          return false;
      }
    }
    return true;
  }

  Iterable<Widget> _copies(_Layer layer) sync* {
    if (!_canCopy(layer)) return;
    for (final (op, label) in const [
      ('duplicate_here', 'Duplicate here'),
      ('copy_component', 'Copy to…'),
    ]) {
      yield TextButton(
        onPressed: () => edit!(op, layer),
        child: Text(label, semanticsLabel: '$label · ${_address(layer.path)}'),
      );
    }
  }
}

extension _CopyEditor on _EditorState {
  List<Widget> copySettings() {
    final nodes = _layers(d.layer!.node).map((l) => l.node).toList();
    final reads = nodes.where((node) => node['kind'] == 'table');
    final source = _address(d.path);
    return [
      Text(
        d.kind == 'duplicate_here'
            ? 'Place an independent copy immediately after $source on this page.'
            : 'Copy $source to another position on this page. The original stays in place.',
      ),
      if (d.kind == 'copy_component') ...destinations(copy: true),
      if (nodes.any((n) => n['kind'] == 'section'))
        const Text('Section calls still share their Python definitions.'),
      if (nodes.any((n) => n['kind'] == 'form'))
        const Text(
          'Copied forms call the same functions. Tables outside the copy stay connected to their original forms.',
        ),
      for (final node in nodes)
        if (_routeOf(node) case final String path)
          Text(
            node['kind'] == 'link'
                ? 'The copied link still opens $path.'
                : 'After success, the copied form still opens $path. Check any reads at that destination.',
          ),
      if (reads.isNotEmpty)
        const Text(
          'Each copied table adds a read on page load. Check access for each new read.',
        ),
      for (final table in reads) ...[
        if (_property(table, 'refresh_every') case final String interval)
          Text(
            'The copy of ${table["target"]} also polls every $interval seconds.',
          ),
        for (final key in ['refresh_on', 'invalidate_on'])
          if (_property(table, key) case final String event)
            Text(
              'The copy of ${table["target"]} will ${key == "refresh_on" ? "refresh" : "be marked stale"} after the copied ${event.split(".").first} succeeds.',
            ),
      ],
      if (d.doc!['actor'] != null)
        const Text(
          'The same identity provider applies. Verify access for each copied control.',
        ),
    ];
  }
}
