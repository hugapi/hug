part of 'application.dart';

/// One outstanding change request per signed-in view, even when several
/// tables are visible. A notice says nothing about the contents of a row.
class _ChangeWatch {
  _ChangeWatch(this.request);
  final Request request;
  final _tables = <_RecentState>{};
  bool _pending = false;
  bool _closed = false;

  void update(_RecentState table) {
    _tables.remove(table);
    if (!_closed &&
        table._watching &&
        table._visible &&
        !table._stale &&
        table._rows != null) {
      _tables.add(table);
      unawaited(_listen());
    }
  }

  void remove(_RecentState table) => _tables.remove(table);

  void close() {
    _closed = true;
    _tables.clear();
  }

  Future<void> _listen() async {
    if (_pending || _closed || _tables.isEmpty) return;
    _pending = true;
    try {
      while (!_closed && _tables.isNotEmpty) {
        final snapshot = {
          for (final table in _tables) table: table._generation,
        };
        final ids = {
          for (final table in snapshot.keys) table.widget.node['id'] as String,
        };
        final reply = await request({
          'action': 'wait_changes',
          'ids': ids.toList(),
        });
        if (_closed || reply['denied'] == true) return;
        final changed = reply['changed'];
        if (changed is! List) {
          _pause();
          return;
        }
        for (final entry in snapshot.entries) {
          final table = entry.key;
          if (_tables.contains(table) &&
              table._generation == entry.value &&
              changed.contains(table.widget.node['id'])) {
            table._invalidate();
          }
        }
      }
    } catch (_) {
      _pause();
    } finally {
      _pending = false;
    }
  }

  void _pause() {
    for (final table in _tables) {
      table._pauseWatch();
    }
    _tables.clear();
  }
}
