part of 'pages.dart';

enum _Effect {
  refresh('Refresh'),
  stale('Mark stale'),
  none('Disconnect');

  const _Effect(this.label);
  final String label;
}

class _TableEvents {
  _TableEvents(Data node, String? source)
    : previousNotice = _property(node, 'invalidate_on'),
      original = _property(node, 'refresh_on')?.split(', ') ?? const [] {
    for (final event in original) {
      refresh.add(event.split('.').first);
    }
    if (previousNotice != null) {
      effect = _Effect.stale;
      stale = previousNotice!.split('.').first;
    } else if (source != null) {
      refresh.add(source);
    }
  }

  final String? previousNotice;
  final List<String> original;
  final refresh = <String>{};
  String stale = '';
  _Effect effect = _Effect.refresh;

  Data values(List<int> path, List<String> bindings) {
    if (effect == _Effect.refresh &&
        bindings.length == 1 &&
        previousNotice == null) {
      return {'path': path, 'binding': refresh.firstOrNull};
    }
    if (effect == _Effect.refresh && refresh.isEmpty) {
      throw const FormatException('Select a form or choose Disconnect.');
    }
    if (effect == _Effect.stale && !bindings.contains(stale)) {
      throw const FormatException('Choose one form to mark these rows stale.');
    }
    return {
      'kind': 'set_table_events',
      'path': path,
      'refresh': effect == _Effect.refresh ? refresh.toList() : <String>[],
      'invalidate': effect == _Effect.stale ? stale : null,
    };
  }
}

extension _EventSettings on _EditorState {
  List<Widget> tableEvents() {
    final events = d.events;
    final names = d.bindings;
    final node = d.layer!.node;
    return [
      Text('Table · ${node["target"]} · ${_address(d.path)}'),
      if (events.previousNotice != null)
        Text('Currently marked stale after ${events.previousNotice}')
      else if (events.original.isNotEmpty)
        Text('Currently refreshed after ${events.original.join(", ")}'),
      Wrap(
        spacing: 8,
        children: [
          for (final option in _Effect.values)
            ChoiceChip(
              label: Text(option.label),
              selected: events.effect == option,
              onSelected: (chosen) {
                if (chosen) update(() => events.effect = option);
              },
            ),
        ],
      ),
      if (events.effect == _Effect.refresh) ...[
        const Text(
          'Each selected form calls the reader once after a successful save. Check access and effects.',
        ),
        if (names.length == 1 && events.previousNotice == null)
          _pick<String>(
            'Refresh after',
            events.refresh.firstOrNull ?? '',
            {'': 'No connection', names.single: '${names.single}.success'},
            (value) => update(() {
              events.refresh.clear();
              if (value.isNotEmpty) events.refresh.add(value);
            }),
          )
        else
          for (final name in names)
            check('$name.success', events.refresh.contains(name), (checked) {
              if (checked) {
                events.refresh.add(name);
              } else {
                events.refresh.remove(name);
              }
            }),
      ] else if (events.effect == _Effect.stale) ...[
        const Text(
          'Replace the table’s success connections with one notice. Rows stay visible without an immediate read. Refresh to read again.',
        ),
        _pick<String>('Mark stale after', events.stale, {
          '': 'Choose a form',
          for (final name in names) name: '$name.success',
        }, (value) => update(() => events.stale = value)),
      ] else
        const Text(
          'Remove all form success connections to this table. Row editing stays unchanged.',
        ),
      if (_property(node, 'refresh_every') case final String seconds)
        Text('Polling continues every $seconds seconds.'),
    ];
  }
}
