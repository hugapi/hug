part of 'application.dart';

/// An observed revision belongs to a draft. Refreshes must never advance it.
class _RowEditor extends StatefulWidget {
  const _RowEditor({
    super.key,
    required this.form,
    required this.submit,
    required this.lookup,
  });
  final Data form;
  final Request submit;
  final HugLookup lookup;

  @override
  State<_RowEditor> createState() => _RowEditorState();
}

class _RowEditorState extends State<_RowEditor> {
  Data? _draft;
  Data _fixed = {};
  bool _busy = false;
  String? _confirmation;

  Future<void> select(Data edit, List row) async {
    if (_busy) return;
    if (_draft != null) {
      final replace = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Replace this correction?'),
          content: const Text('The current draft will be discarded.'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Keep draft'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Replace draft'),
            ),
          ],
        ),
      );
      if (replace != true || !mounted || _busy) return;
    }
    final columns = edit['fields'] as Data;
    setState(() {
      _confirmation = null;
      _fixed = {
        for (final key in [edit['identity'], edit['revision']])
          key: row[columns[key]],
      };
      _draft = {
        ...widget.form,
        'clear_on_success': const <String>[],
        'fields': [
          for (final field in (widget.form['fields'] as List).cast<Data>())
            if (!_fixed.containsKey(field['name']))
              {...field, 'default': row[columns[field['name']]]},
        ],
      };
    });
  }

  Future<Data> _save(Data values) async {
    setState(() => _busy = true);
    try {
      // These are ordinary, untrusted inputs. The writer authorizes and
      // conditionally updates the record in the application's transaction.
      final reply = await widget.submit({...values, ..._fixed});
      if (!mounted) return reply;
      if (reply['result'] case final String saved) {
        _confirmation = saved;
        _draft = null;
      } else if (reply['errors'] case final Data errors) {
        for (final key in _fixed.keys) {
          if (errors.containsKey(key)) {
            // A stale version is a draft-level error. Keep the typed change.
            return {...reply, 'error': errors[key]};
          }
        }
      }
      return reply;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final draft = _draft;
    if (draft == null) {
      return Semantics(
        liveRegion: true,
        child: Text(
          _confirmation ?? 'Choose Edit on a row to start a correction.',
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Semantics(
          container: true,
          child: Text(
            _fixed.entries.map((e) => '${e.key} ${e.value}').join(' · '),
          ),
        ),
        // A new text field needs its own editable accessibility node. On
        // Linux a reused panel may report its label in place of the value.
        Semantics(
          key: ObjectKey(draft),
          container: true,
          explicitChildNodes: true,
          child: HugForm(
            form: draft,
            submit: _save,
            lookup: widget.lookup,
            autofocusFirst: true,
          ),
        ),
        TextButton(
          onPressed: _busy ? null : () => setState(() => _draft = null),
          child: const Text('Discard correction'),
        ),
      ],
    );
  }
}
