part of 'pages.dart';

/// Select one verified placement on this page. The shared reader exposes
/// only compatible public inputs, never providers, defaults or current rows.
class _RowCorrection {
  _RowCorrection(Data root, Data table)
    : columns = _names(table['fields']),
      saved = table['row_edit'] {
    for (final layer in _layers(root)) {
      final form = layer.node;
      final name = form['binding'];
      final inputs = _items(form['row_inputs']);
      if (name is! String ||
          form['kind'] != 'form' ||
          inputs.length < 3 ||
          inputs.length > columns.length)
        continue;
      if (identifiers(inputs).length >= 2) {
        forms[name] = form;
      }
    }
    if (saved != null) {
      form = saved!['form'];
      identity = saved!['identity'];
      revision = saved!['revision'];
      fields.addAll((saved!['fields'] as Data).cast<String, String>());
    }
  }

  final List<String> columns;
  final Data? saved;
  final forms = <String, Data>{};
  String? form, identity, revision;
  final fields = <String, String>{};
  bool disconnect = false;

  List<String> identifiers(List<Data> inputs) => [
    for (final input in inputs)
      if (input['can_identify'] == true && columns.contains(input['name']))
        input['name'],
  ];
  List<Data> get inputs => _items(forms[form]?['row_inputs']);
  List<String> get editable => [
    for (final field in inputs)
      if (field['name'] != identity && field['name'] != revision) field['name'],
  ];

  void select(String value) {
    if (value == form) return;
    form = value;
    identity = revision = null;
    fields.clear();
  }

  void identify(bool primary, String value) {
    final name = value.isEmpty ? null : value;
    if (primary) {
      identity = name;
    } else {
      revision = name;
    }
    fields.removeWhere((k, v) => k == name || v == name);
  }

  Data? get edit {
    if (disconnect && saved != null) return null;
    final allowed = identifiers(inputs);
    if (!forms.containsKey(form)) {
      throw const FormatException(
        'Choose a named correction form on this page.',
      );
    }
    if (identity == revision ||
        !allowed.contains(identity) ||
        !allowed.contains(revision)) {
      throw const FormatException(
        'Choose distinct identity and revision inputs that match displayed columns.',
      );
    }
    final targets = fields.values.toSet();
    if (fields.isEmpty ||
        fields.length != editable.length ||
        !editable.every(fields.containsKey) ||
        targets.length != fields.length ||
        targets.contains(identity) ||
        targets.contains(revision) ||
        !targets.every(columns.contains)) {
      throw const FormatException(
        'Select a different displayed column for every editable input.',
      );
    }
    return {
      'form': form,
      'identity': identity,
      'revision': revision,
      'fields': {...fields},
    };
  }
}

extension _RowEditor on _EditorState {
  List<Widget> rowSettings() {
    final draft = d.correction!;
    final keys = draft.identifiers(draft.inputs);
    return [
      const Text(
        'Selecting a row in Flutter fills a form. It never submits the form. HTML visitors can still enter values by hand.',
      ),
      _banner(
        'Check access to each row and compare its revision in the writer before saving. Anyone can change submitted values.',
      ),
      if (draft.saved != null)
        check(
          'Disconnect row editing',
          draft.disconnect,
          (value) => draft.disconnect = value,
        ),
      if (!draft.disconnect) ...[
        _pick<String>('Correction form', draft.form, {
          for (final item in draft.forms.entries)
            item.key: '${item.key} · ${item.value['target']}',
        }, (name) => update(() => draft.select(name))),
        if (draft.form != null && draft.inputs.isEmpty)
          const Text(
            'This form no longer matches the displayed columns. Choose another form or disconnect the mapping.',
          ),
        if (draft.inputs.isNotEmpty) ...[
          const Text(
            'The identity and revision must have the same names on the form and in the displayed columns. Choose both before mapping editable inputs.',
          ),
          for (final primary in [true, false])
            _pick<String>(
              primary ? 'Identity input' : 'Revision input',
              primary ? draft.identity : draft.revision,
              {
                '': 'Clear selection',
                for (final name in keys)
                  if (name != (primary ? draft.revision : draft.identity))
                    name: name,
              },
              (value) => update(() => draft.identify(primary, value)),
            ),
          if (draft.identity != null && draft.revision != null) ...[
            _heading('Prefill editable inputs'),
            const Text(
              'Use each column once. Clear a selection to reuse that column elsewhere.',
            ),
            for (final input in draft.editable)
              _pick<String>(
                'Column for $input',
                draft.fields[input],
                {
                  '': 'Clear selection',
                  for (final column in draft.columns)
                    if (column != draft.identity &&
                        column != draft.revision &&
                        (column == draft.fields[input] ||
                            !draft.fields.containsValue(column)))
                      column: column,
                },
                (value) => update(() {
                  if (value.isEmpty) {
                    draft.fields.remove(input);
                  } else {
                    draft.fields[input] = value;
                  }
                }),
              ),
          ],
        ],
      ],
    ];
  }
}

List<Widget> _correctionSummary(Data edit) => [
  Text("Row editing · ${edit['form']}"),
  Text("Identity · ${edit['identity']}   Revision · ${edit['revision']}"),
  for (final entry in (edit['fields'] as Data).entries)
    Text("Prefill ${entry.key} from ${entry.value}"),
];
