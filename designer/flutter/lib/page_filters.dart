part of 'pages.dart';

/// Only the filter names and order belong to this placement. The reader owns
/// its permitted choices and default values, even after a filter is removed.
class _PageFilters {
  _PageFilters(this.available, this.selected);
  final Map<String, Data> available;
  final List<String> selected;

  static _PageFilters? read(Data doc, _Layer layer) {
    final fields = _items(doc['available_filters']?[_address(layer.path)]);
    if (fields.isEmpty) return null;
    final available = <String, Data>{};
    for (final field in fields) {
      final name = field['name'];
      final choices = field['choices'];
      final index = field['selected'];
      if (name is! String ||
          name.isEmpty ||
          name.startsWith('_') ||
          available.containsKey(name) ||
          choices is! List ||
          index is! int ||
          index < 0 ||
          index >= choices.length ||
          choices.any((v) => v is! String || v.trim().isEmpty) ||
          choices.toSet().length != choices.length) {
        return null;
      }
      available[name] = {
        'name': name,
        'choices': choices,
        'default': choices[index],
      };
    }
    final value = _property(layer.node, 'filters') ?? '';
    final selected = value.isEmpty ? <String>[] : value.split(', ');
    if (selected.toSet().length != selected.length ||
        !selected.every(available.containsKey))
      return null;
    return _PageFilters(available, selected);
  }

  List<Data> get preview => [for (final name in selected) available[name]!];
}

extension _FilterEditor on _EditorState {
  List<Widget> tableFilters() {
    final filters = d.filters;
    final selected = filters.selected;
    final key = _property(d.layer!.node, 'key');
    return [
      Text('Placement ${_address(d.path)}${key == null ? '' : ' · $key'}'),
      const Text(
        'Visitors can change these choices. Check access in the reader for every value. Unchecked filters use the Python defaults.',
      ),
      for (final entry in filters.available.entries) ...[
        check('Show ${entry.key}', selected.contains(entry.key), (show) {
          if (show) {
            selected.add(entry.key);
          } else {
            selected.remove(entry.key);
          }
        }),
        Text('Default · ${jsonEncode(entry.value['default'])}'),
        Text(
          'Choices · ${_names(entry.value['choices']).map(jsonEncode).join(', ')}',
        ),
      ],
      if (selected.length > 1) ...[
        _heading('Filter order'),
        ..._reorder(
          selected,
          (from, to) =>
              update(() => selected.insert(to, selected.removeAt(from))),
        ),
      ],
      if (selected.isEmpty)
        const Text('No filter controls on this table.')
      else
        TextButton(
          onPressed: () => update(selected.clear),
          child: const Text('Reset filters'),
        ),
      _ComparePage(d.doc!, draft: d),
    ];
  }
}

Widget _previewFilter(Data filter, String title) {
  final choices = _names(filter['choices']);
  return previewFilter({
    ...filter,
    'label': defaultCaption(filter['name']),
    'selected': choices.indexOf(filter['default']),
  }, title);
}
