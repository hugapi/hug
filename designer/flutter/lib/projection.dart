// Only static field facts and synthetic inputs reach the shared widget.
typedef Data = Map<String, dynamic>;
typedef Request = Future<Data> Function(Data);

List<String> orderOf(Data doc, Data draft) =>
    ((draft['order'] ?? doc['defaults']['order']['value']) as List)
        .cast<String>();

String? inputKind(Data field) {
  final control = field['control'];
  if (control is! String) return null;
  return switch (control.replaceFirst(RegExp(r'^nullable_'), '')) {
    'number' =>
      (field['type'] ?? '').toString().startsWith('int') ? 'int' : 'float',
    'integer' => 'int',
    'date' => 'date',
    'time' => 'time',
    'datetime-local' => 'datetime',
    'text' || 'email' || 'textarea' => 'str',
    'checkbox' => 'bool',
    'repeatable_text' when field['max_items'] is int => 'strings',
    'select'
        when (field['choices'] as List).isNotEmpty ||
            (field['type'] == 'bool' || field['type'] == 'bool | None') =>
      'choice',
    _ => null,
  };
}

Data projection(Data doc, Data draft) {
  final defaults = doc['defaults'];
  final title = defaults['button']['value'];
  final byName = {
    for (final field in (doc['fields'] as List).cast<Data>())
      field['name']: field,
  };
  final fields = <Data>[];
  for (final name in orderOf(doc, draft)) {
    final field = byName[name]!;
    final kind = inputKind(field);
    final nullable = field['control']?.startsWith('nullable_') == true;
    final props = draft['fields']?[name];
    final inferred = defaults['fields'][name];
    final choices =
        kind == 'choice' &&
            (field['type'] == 'bool' || field['type'] == 'bool | None')
        ? ['true', 'false']
        : (field['choices'] as List).cast<String>();
    final selected = doc['preview_choices']?[name] ?? 0;
    if (kind == null ||
        name.split('.').any((part) => part.isEmpty || part.startsWith('_'))) {
      throw const FormatException(
        'Flutter cannot preview this control yet. Check its Python annotation.',
      );
    }
    fields.add({
      'name': name,
      'label':
          props?['label'] ??
          field['record_label'] ??
          inferred['label']['value'],
      'hint': props?['hint'] ?? inferred['hint']['value'],
      'kind': kind,
      if (kind == 'strings') 'max_items': field['max_items'],
      if ((props?['rows'] ?? doc['preview_rows']?[name] ?? field['rows'])
          case final int rows)
        'rows': rows,
      if (field['duration_unit'] case final String unit) 'duration_unit': unit,
      if (field['requires_positive'] case final String source)
        'available_if': {
          'field': source,
          'op': 'positive',
          'message': 'Enter a positive value first.',
        },
      if (field['bounds'] != null) 'bounds': field['bounds'],
      if (field['reference'] == true) 'reference': true,
      'required': field['required'],
      'nullable': nullable,
      'choices': choices,
      'default': nullable && field['required'] == false
          ? null
          : switch (kind) {
              'date' => '2026-01-17',
              'time' => '09:15',
              'datetime' => '2026-01-17T09:15',
              'bool' => false,
              'strings' => ['Example'],
              'choice' => choices[selected],
              'int' || 'float' => 10,
              _ => 'Example',
            },
    });
  }
  return {
    'id': doc['name'],
    'title': draft['title'] ?? title,
    'description': doc['description'],
    'button': draft['button'] ?? title,
    'fields': fields,
    for (final key in ['result_label', 'result_hint', 'wrap_result'])
      if (draft.containsKey(key)) key: draft[key],
  };
}
