// Only static field facts and synthetic inputs reach the shared widget.
typedef Data = Map<String, dynamic>;
typedef Request = Future<Data> Function(Data);

// Match the app caption for public ASCII names. Keep binding paths intact.
String defaultCaption(String raw) => raw
    .replaceAll('_', ' ')
    .toLowerCase()
    .replaceAllMapped(RegExp(r'[a-z]+'), (match) {
      final word = match[0]!;
      return word[0].toUpperCase() + word.substring(1);
    });

String defaultFieldLabel(String path) =>
    path.split('.').map(defaultCaption).join(' · ');

List<String> orderOf(Data doc, Data draft) =>
    ((draft['order'] ?? doc['defaults']['order']['value']) as List)
        .cast<String>();

List<String> inputChoices(Data field) {
  final choices = (field['choices'] as List? ?? const []).cast<String>();
  if (choices.isEmpty &&
      (field['control'] == 'select' || field['control'] == 'nullable_select') &&
      (field['type'] == 'bool' || field['type'] == 'bool | None')) {
    return const ['true', 'false'];
  }
  return choices;
}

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
    'repeatable_record'
        when field['max_items'] is int && _supportedRow(field['item_fields']) =>
      'records',
    'repeatable_text' when field['max_items'] is int => 'strings',
    'select' when inputChoices(field).isNotEmpty => 'choice',
    _ => null,
  };
}

const previewNotice =
    'Public defaults where available, sample inputs otherwise. '
    'Preview never runs your Python.';

// The host projects public scalars separately from examples and raw defaults.
Object? _previewValue(
  Data field,
  String kind,
  List<String> choices,
  Object? selected,
  bool nullable,
) {
  if (field['reference'] == true) return null;
  final optional = field['required'] == false;
  final value = optional ? field['preview_default'] : null;
  return switch (kind) {
    'bool' when value is bool => value,
    'int' || 'float' when value is String => value,
    'choice'
        when optional &&
            selected is int &&
            selected >= 0 &&
            selected < choices.length =>
      choices[selected],
    _ when optional && nullable => null,
    'date' => '2026-01-17',
    'time' => '09:15',
    'datetime' => '2026-01-17T09:15',
    'bool' => false,
    'strings' => ['Example'],
    'records' => const [],
    'choice' => choices.first,
    'int' || 'float' => 10,
    _ => 'Example',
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
    final choices = inputChoices(field);
    final selected = doc['preview_choices']?[name];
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
      if ((props?['rows'] ?? doc['preview_rows']?[name] ?? field['rows'])
          case final int rows)
        'rows': rows,
      ...fieldHints(field),
      'required': field['required'],
      'nullable': nullable,
      'choices': choices,
      'default': _previewValue(field, kind, choices, selected, nullable),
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

// Use only public static facts. These explanations describe the rule,
// without copying the handler's error text or claiming it was evaluated.
Data fieldHints(Data field) {
  final rule = field['requirement'];
  final source = rule?['field'];
  final message = switch (rule?['op']) {
    'true' => 'Required when $source is checked.',
    'equals' => 'Required when $source is ${rule['equals']}.',
    'not_before' => 'Cannot be earlier than $source.',
    _ => null,
  };
  return {
    if (field['duration_unit'] case final String unit) 'duration_unit': unit,
    if (field['requires_positive'] case final String driver)
      'available_if': {
        'field': driver,
        'op': 'positive',
        'message': 'Enter a positive $driver first.',
      },
    if (message != null && source is String)
      'requirement': {
        'op': rule['op'],
        'field': source,
        if (rule['equals'] is String) 'equals': rule['equals'],
        'message': message,
      },
    if (field['reference'] == true) 'reference': true,
    if (field['bounds'] != null) 'bounds': field['bounds'],
    if (field['max_items'] != null) 'max_items': field['max_items'],
    if (field['control'] == 'repeatable_record')
      'item_fields': [
        for (final row
            in (field['item_fields'] as List? ?? const []).whereType<Data>())
          <String, dynamic>{
            'name': row['name'],
            'label': defaultFieldLabel(row['name']),
            'required': row['required'],
            'kind': inputKind(row),
            'choices': inputChoices(row),
            'nullable': row['control']?.startsWith('nullable_') == true,
            if (row['rows'] != null) 'rows': row['rows'],
            ...fieldHints(row),
          },
      ],
  };
}

bool _supportedRow(dynamic fields) =>
    fields is List &&
    fields.isNotEmpty &&
    fields.every(
      (f) =>
          f is Data &&
          f['name'] is String &&
          (f['name'] as String).isNotEmpty &&
          !f['name'].startsWith('_') &&
          f['item_fields'] == null &&
          f['reference'] != true &&
          inputKind(f) != null,
    );
