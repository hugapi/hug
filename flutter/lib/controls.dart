import 'package:material_ui/material_ui.dart';

/// One independent draft. Only the submit button sends values to the adapter.
class HugForm extends StatefulWidget {
  const HugForm({
    super.key,
    required this.form,
    required this.submit,
    this.inert = false,
  });

  final Map<String, dynamic> form;
  final Future<Map<String, dynamic>> Function(Map<String, dynamic> values)
  submit;
  final bool inert;

  @override
  State<HugForm> createState() => _HugFormState();
}

class _HugFormState extends State<HugForm> {
  final _focus = <String, FocusNode>{};
  final _nullFocus = <String, FocusNode>{};
  final _nulls = <String>{};
  final _text = <String, TextEditingController>{};
  final _values = <String, dynamic>{};
  Map<String, dynamic> _errors = {};
  String? _error;
  String? _result;
  bool _busy = false;
  int _generation = 0;
  final _resets = <String, int>{};

  bool get _enabled => !widget.inert && !_busy;
  Iterable<Map<String, dynamic>> get _fields =>
      (widget.form['fields'] as List).cast<Map<String, dynamic>>();

  @override
  void initState() {
    super.initState();
    _initialize();
  }

  @override
  void didUpdateWidget(HugForm oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.form['id'] != widget.form['id'] ||
        oldWidget.inert != widget.inert) {
      _release();
      _initialize();
    }
  }

  void _initialize() {
    _generation++;
    _busy = false;
    _errors = {};
    _error = _result = null;
    for (final field in _fields) {
      final name = field['name'] as String;
      _focus[name] = FocusNode();
      final value = field['default'];
      if (field['nullable'] == true) {
        _nullFocus[name] = FocusNode();
        if (field['required'] != true && value == null) _nulls.add(name);
      }
      switch (field['kind']) {
        case 'bool':
          _values[name] = value ?? false;
        case 'choice':
          if (value != null) _values[name] = value;
        default:
          _text[name] = TextEditingController(text: value?.toString());
      }
    }
  }

  void _release() {
    for (final node in [..._focus.values, ..._nullFocus.values]) {
      node.dispose();
    }
    for (final controller in _text.values) {
      controller.dispose();
    }
    _focus.clear();
    _nullFocus.clear();
    _nulls.clear();
    _resets.clear();
    _text.clear();
    _values.clear();
  }

  @override
  void dispose() {
    _release();
    super.dispose();
  }

  void _edit(String name, Object value, {bool toggleNull = false}) {
    setState(() {
      if (toggleNull) {
        value == true ? _nulls.add(name) : _nulls.remove(name);
      } else if (!_text.containsKey(name)) {
        _values[name] = value;
      }
      _errors.remove(name);
      _error = _result = null;
    });
  }

  Future<void> _submit() async {
    if (!_enabled) return;
    final generation = _generation;
    final originalFocus = FocusManager.instance.primaryFocus;
    // The adapter validates numeric syntax and range. Never silently round,
    // coerce or discard an invalid draft before it gets there.
    final values = <String, dynamic>{
      ..._values,
      for (final entry in _text.entries) entry.key: entry.value.text,
      // Null overrides the draft for this request without destroying it.
      for (final name in _nulls) name: null,
    };
    setState(() {
      _busy = true;
      _errors = {};
      _error = _result = null;
    });
    Map<String, dynamic> reply;
    try {
      reply = await widget.submit(values);
    } catch (_) {
      reply = {
        'error': 'Could not confirm the result. Check before trying again.',
      };
    }
    if (!mounted || generation != _generation) return;
    String? focus;
    setState(() {
      _busy = false;
      _errors = Map<String, dynamic>.from(reply['errors'] ?? {});
      _error = reply['error'] as String?;
      if (_errors.isNotEmpty || _error != null) {
        for (final name in _focus.keys) {
          if (_errors.containsKey(name)) {
            focus = name;
            break;
          }
        }
        if (focus == null) _error ??= 'Check your submission.';
      } else if (reply['result'] is String) {
        _result = reply['result'];
        for (final name in widget.form['clear_on_success'] ?? const []) {
          _text[name]?.clear();
          // A fresh editable semantics node also clears the browser draft.
          _resets[name] = (_resets[name] ?? 0) + 1;
          if (_values[name] is bool) {
            _values[name] = false;
          } else {
            _values.remove(name);
          }
        }
        focus = widget.form['focus_on_success'];
      } else {
        _error = 'Could not confirm the result. Check before trying again.';
      }
    });
    if (focus != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        // An earlier request must not interrupt work on another form.
        final current = FocusManager.instance.primaryFocus;
        if (current != null &&
            current is! FocusScopeNode &&
            current != originalFocus) {
          return;
        }
        if (mounted && generation == _generation && _enabled) {
          final nodes = _nulls.contains(focus) ? _nullFocus : _focus;
          nodes[focus]?.requestFocus();
        }
      });
    }
  }

  Widget _control(Map<String, dynamic> field) {
    final name = field['name'] as String;
    final label = (field['label'] ?? name) as String;
    final checked = _nulls.contains(name);
    final input = _input(field, name, label, checked);
    if (field['nullable'] != true) return input;
    final error = checked ? _errors[name] as String? : null;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        input,
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          title: Text('Use null for $label'),
          focusNode: _nullFocus[name],
          value: checked,
          subtitle: error == null
              ? null
              : Text(
                  error,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
          onChanged: _enabled
              ? (value) => _edit(name, value!, toggleNull: true)
              : null,
        ),
      ],
    );
  }

  Widget _input(
    Map<String, dynamic> field,
    String name,
    String label,
    bool checked,
  ) {
    final hint = field['hint'] as String?;
    final error = checked ? null : _errors[name] as String?;
    final enabled = _enabled && !checked;
    final kind = field['kind'];
    if (kind == 'bool') {
      final note = error ?? hint;
      return CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        title: Text(label),
        subtitle: note == null
            ? null
            : Text(
                note,
                style: error == null
                    ? null
                    : TextStyle(color: Theme.of(context).colorScheme.error),
              ),
        focusNode: _focus[name],
        value: _values[name],
        onChanged: enabled ? (value) => _edit(name, value!) : null,
      );
    }
    final decoration = InputDecoration(
      labelText: field['required'] == true ? '$label (required)' : label,
      helperText: hint,
      helperMaxLines: 5,
      errorText: error,
      errorMaxLines: 8,
      border: const OutlineInputBorder(),
    );
    if (kind == 'choice') {
      return DropdownButtonFormField<String>(
        focusNode: _focus[name],
        decoration: decoration,
        initialValue: _values[name],
        isExpanded: true,
        items: [
          for (final choice in field['choices'])
            DropdownMenuItem<String>(
              value: choice,
              child: Text(choice, overflow: TextOverflow.ellipsis),
            ),
        ],
        onChanged: enabled ? (value) => _edit(name, value!) : null,
      );
    }
    return TextField(
      autofillHints: null,
      key: ValueKey((name, _resets[name])),
      focusNode: _focus[name],
      controller: _text[name],
      decoration: decoration,
      enabled: enabled,
      keyboardType: switch (kind) {
        'float' => const TextInputType.numberWithOptions(
          signed: true,
          decimal: true,
        ),
        'int' => const TextInputType.numberWithOptions(signed: true),
        _ => TextInputType.text,
      },
      onChanged: (value) => _edit(name, value),
    );
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.form['title'] as String;
    final description = widget.form['description'] as String?;
    return FocusTraversalGroup(
      child: Column(
        key: ValueKey(widget.form['id']),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        spacing: 16,
        children: [
          Semantics(
            header: true,
            child: Text(
              title,
              style: Theme.of(context).textTheme.headlineSmall,
            ),
          ),
          if (description != null && description.isNotEmpty) Text(description),
          for (final field in _fields) _control(field),
          FilledButton(
            onPressed: _enabled ? _submit : null,
            child: Text(_busy ? 'Submitting…' : widget.form['button'] ?? title),
          ),
          if (_error != null || _result != null)
            Semantics(
              liveRegion: true,
              child: Text(
                _error ?? _result!,
                style: _error == null
                    ? null
                    : TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
        ],
      ),
    );
  }
}
