part of 'explorer.dart';

// Only scan validated JSON. Keep source slices instead of re-encoding decoded
// values, which can round numbers on the web and lose duplicate object keys.
Iterable<String> _members(String body) sync* {
  if (body.trim().isEmpty) return;
  var depth = 0;
  var start = 0;
  var quoted = false;
  for (var i = 0; i < body.length; i++) {
    final char = body[i];
    if (quoted && char == r'\') {
      i++;
    } else if (char == '"') {
      quoted = !quoted;
    } else if (!quoted) {
      if (char == '[' || char == '{') depth++;
      if (char == ']' || char == '}') depth--;
      if (char == ',' && depth == 0) {
        yield body.substring(start, i);
        start = i + 1;
      }
    }
  }
  yield body.substring(start);
}

class _Member {
  _Member(this.source, {this.text = false});
  final bool text;
  final String source;
  final field = GlobalKey<FormFieldState<String>>();
  final focus = FocusNode();
  late String value = source.trim();
  String get encoded => text
      ? jsonEncode(value)
      : value == source.trim()
      ? source
      : source.replaceFirst(source.trim(), value);
}

class _ExplorerRows extends StatefulWidget {
  const _ExplorerRows(this.name, this.original, this.kind);
  final String name, original;
  final String? kind;

  @override
  State<_ExplorerRows> createState() => _ExplorerRowsState();
}

class _ExplorerRowsState extends State<_ExplorerRows> {
  final form = GlobalKey<FormState>();
  final rows = <_Member>[];
  static const limit = 50;
  bool? object;
  String? problem;
  String prefix = '', suffix = '', empty = '';

  @override
  void initState() {
    super.initState();
    final raw = widget.original;
    final input = raw.trim();
    if (!input.startsWith('[') && !input.startsWith('{')) return;
    try {
      jsonDecode(raw);
    } on FormatException catch (error) {
      problem =
          'Check JSON at character ${(error.offset ?? 0) + 1} in the original field before editing rows.';
      return;
    }
    object = input.startsWith('{');
    final start = raw.indexOf(input);
    prefix = raw.substring(0, start);
    suffix = raw.substring(start + input.length);
    final body = input.substring(1, input.length - 1);
    if (body.trim().isEmpty) empty = body;
    for (final member in _members(body)) {
      if (rows.length == limit) {
        problem =
            'For more than $limit rows, edit the original field directly.';
        return;
      }
      rows.add(_Member(member));
    }
  }

  @override
  void dispose() {
    for (final member in rows) {
      member.focus.dispose();
    }
    super.dispose();
  }

  void reveal(_Member member) {
    member.focus.requestFocus();
    // Wait for the new row or validation message to take up space.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (member.field.currentContext case final target?) {
        Scrollable.ensureVisible(target, alignment: .35);
      }
    });
  }

  void add({bool text = false}) {
    final member = _Member('', text: text);
    setState(() => rows.add(member));
    reveal(member);
  }

  String wrap(String body) => object! ? '{$body}' : '[$body]';

  void start(bool mapping, {bool text = false}) => setState(() {
    object = mapping;
    rows.add(_Member('', text: text));
  });

  Widget row(int index, _Member member) {
    final label = member.text
        ? 'Text'
        : object!
        ? 'Key and value'
        : 'Item';
    return Padding(
      key: ObjectKey(member),
      padding: const EdgeInsets.only(top: 14),
      child: Row(
        children: [
          Expanded(
            child: TextFormField(
              autofillHints: null,
              key: member.field,
              focusNode: member.focus,
              autofocus: index == 0,
              initialValue: member.value,
              maxLines: 4,
              minLines: 1,
              decoration: InputDecoration(
                labelText: '$label ${index + 1}',
                errorMaxLines: 4,
              ),
              onChanged: (value) => member.value = value,
              validator: (value) {
                if (member.text) return null;
                try {
                  jsonDecode(wrap(value!));
                  if (_members(value).length == 1) return null;
                } on FormatException {
                  // Show examples next to the offending row.
                }
                return object!
                    ? 'Enter one pair, e.g. "red": 2'
                    : 'Enter one value, e.g. 12 or "red"';
              },
            ),
          ),
          IconButton(
            tooltip: 'Remove row ${index + 1}',
            icon: Icon(
              Icons.remove_circle_outline,
              semanticLabel: kIsWeb ? null : 'Remove row ${index + 1}',
            ),
            onPressed: () {
              setState(() => rows.remove(member));
              if (rows.isNotEmpty) {
                reveal(rows[index.clamp(0, rows.length - 1)]);
              }
              member.focus.dispose();
            },
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final listOnly = widget.kind == 'VAR_POSITIONAL';
    final objectOnly = widget.kind == 'VAR_KEYWORD';
    return AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      scrollable: true,
      title: Text('Edit ${widget.name}'),
      content: SizedBox(
        width: 440,
        child: Form(
          key: form,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (problem != null)
                Text(problem!)
              else if (object == null) ...[
                Text(
                  widget.original.isEmpty ? 'Choose a format.' : 'Applying new rows will replace the current input. Cancel to keep it.',
                ),
                if (!objectOnly)
                  TextButton(
                    onPressed: () => start(false),
                    child: const Text('New list'),
                  ),
                if (!objectOnly)
                  TextButton(
                    onPressed: () => start(false, text: true),
                    child: const Text('New list of words'),
                  ),
                if (!listOnly)
                  TextButton(
                    onPressed: () => start(true),
                    child: const Text('New object'),
                  ),
              ] else ...[
                Text(
                  object! ? 'One JSON pair per row, e.g. "red": 2' : 'One JSON value per row, e.g. 10 or "red". Add text for words without quotes.',
                ),
                for (final (index, member) in rows.indexed) row(index, member),
                if (rows.length == limit)
                  const Text('Edit the original field to add more rows.')
                else
                  Wrap(
                    children: [
                      TextButton(
                        onPressed: add,
                        child: Text(object! ? 'Add pair' : 'Add item'),
                      ),
                      if (!object!)
                        TextButton(
                          onPressed: () => add(text: true),
                          child: const Text('Add text'),
                        ),
                    ],
                  ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        if (object != null && problem == null)
          FilledButton(
            onPressed: () {
              if (!form.currentState!.validate()) {
                reveal(
                  rows.firstWhere((row) => row.field.currentState!.hasError),
                );
                return;
              }
              final body = rows.isEmpty
                  ? empty
                  : rows.map((r) => r.encoded).join(',');
              Navigator.pop(context, prefix + wrap(body) + suffix);
            },
            child: const Text('Apply'),
          ),
      ],
    );
  }
}
