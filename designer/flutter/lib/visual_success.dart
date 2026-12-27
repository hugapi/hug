import 'package:material_ui/material_ui.dart';

import 'projection.dart';

/// Edit the behavior of one existing form. Only its projected input names
/// can become destinations. No project code, examples or defaults are read.
class VisualSuccess extends StatefulWidget {
  const VisualSuccess({
    super.key,
    required this.form,
    required this.options,
    required this.onChange,
  });

  final Data form, options;
  final ValueChanged<Data> onChange;

  @override
  State<VisualSuccess> createState() => _VisualSuccessState();
}

// Match the saved form's plain-text question syntax. Rust rechecks on review.
final _nonPrinting = RegExp(r'[\p{C}\p{Z}]', unicode: true);

const _clear = 'clear_on_success',
    _focus = 'focus_on_success',
    _confirm = 'confirmation';

class _VisualSuccessState extends State<VisualSuccess> {
  String get message =>
      widget.options[_confirm] is String ? widget.options[_confirm] : '';
  late final text = TextEditingController(text: message);

  @override
  void didUpdateWidget(VisualSuccess old) {
    super.didUpdateWidget(old);
    if (text.text != message) {
      // External reset, selection change or an undo from the canvas.
      text.value = TextEditingValue(
        text: message,
        selection: TextSelection.collapsed(offset: message.length),
      );
    }
  }

  @override
  void dispose() {
    text.dispose();
    super.dispose();
  }

  void change(String key, Object? value) {
    final next = {...widget.options};
    if (value == null) {
      next.remove(key);
    } else {
      next[key] = value;
    }
    widget.onChange(next);
  }

  Widget reset(String key, String label) => IconButton(
    onPressed: widget.options.containsKey(key) ? () => change(key, null) : null,
    tooltip: 'Reset $label',
    icon: const Icon(Icons.restart_alt, size: 18),
    visualDensity: VisualDensity.compact,
  );

  @override
  Widget build(BuildContext context) {
    final style = Theme.of(context);
    final names = <String, String>{};
    for (final input
        in (widget.form['fields'] as List? ?? const []).whereType<Data>()) {
      final name = input['name'];
      if (name is! String ||
          name.split('.').any((part) => part.isEmpty || part.startsWith('_')))
        continue;
      final caption = input['label'];
      names[name] = caption is String && caption.isNotEmpty ? caption : name;
    }
    final options = widget.options;
    final selected = options[_clear] ?? const [];
    final focus = options[_focus];
    final validClear =
        selected is List &&
        selected.toSet().length == selected.length &&
        selected.every(names.containsKey);
    final validFocus = focus == null || names.containsKey(focus);
    final validMessage =
        options[_confirm] == null || options[_confirm] is String;
    final promptError = switch (message) {
      _ when !validMessage => 'Reset this unavailable message.',
      _ when message.isNotEmpty && message.trim().isEmpty =>
        'Enter a message or clear it.',
      _ when message.runes.length > 256 => 'Use 256 characters or fewer.',
      _ when _nonPrinting.hasMatch(message.replaceAll(' ', '')) =>
        'Use plain text on one line.',
      _ => null,
    };
    final warning = !validClear || !validFocus || !validMessage;
    final summary = [
      if (warning) 'Check unavailable settings',
      if (validClear && selected.isNotEmpty) 'Clear ${selected.length}',
      if (validFocus && focus != null) 'Focus $focus',
      if (message.isNotEmpty) 'Confirmation',
    ];

    return ExpansionTile(
      key: ValueKey(widget.form['id'] ?? widget.form['target']),
      tilePadding: EdgeInsets.zero,
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      title: const Text('Form behavior'),
      subtitle: summary.isEmpty
          ? null
          : Text(summary.join(' · '), style: style.textTheme.bodySmall),
      children: [
        const Text(
          'Ask before submitting. A confirmation does not grant permission to run the form.',
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: text,
                enabled: validMessage,
                enableSuggestions: false,
                autocorrect: false,
                decoration: InputDecoration(
                  labelText: 'Confirmation (optional)',
                  errorText: promptError,
                  errorMaxLines: 3,
                ),
                onChanged: (value) =>
                    change(_confirm, value.isEmpty ? null : value),
              ),
            ),
            reset(_confirm, 'confirmation'),
          ],
        ),
        const SizedBox(height: 16),
        if (names.isNotEmpty || focus != null)
          Row(
            children: [
              Expanded(
                child: DropdownButtonFormField<String>(
                  initialValue: validFocus ? focus ?? '' : '',
                  isExpanded: true,
                  decoration: InputDecoration(
                    labelText: 'Focus after success',
                    errorText: validFocus
                        ? null
                        : 'Reset the unavailable field.',
                    errorMaxLines: 3,
                  ),
                  items: [
                    const DropdownMenuItem(value: '', child: Text('Unchanged')),
                    for (final name in names.keys)
                      DropdownMenuItem(
                        value: name,
                        child: Text(name, overflow: TextOverflow.ellipsis),
                      ),
                  ],
                  onChanged: validFocus
                      ? (value) => change(_focus, value == '' ? null : value)
                      : null,
                ),
              ),
              reset(_focus, 'focus'),
            ],
          ),
        if (names.isNotEmpty || !validClear) ...[
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: Text(
                  'Clear after success',
                  style: style.textTheme.titleSmall,
                ),
              ),
              reset(_clear, 'fields to clear'),
            ],
          ),
          if (!validClear)
            Text(
              'Reset the unavailable fields to choose again.',
              style: TextStyle(color: style.colorScheme.error),
            )
          else
            for (final entry in names.entries)
              CheckboxListTile(
                key: ValueKey(entry.key),
                controlAffinity: ListTileControlAffinity.leading,
                contentPadding: EdgeInsets.zero,
                dense: true,
                title: Text('Clear ${entry.key}'),
                subtitle: entry.value == entry.key ? null : Text(entry.value),
                value: selected.contains(entry.key),
                onChanged: (check) {
                  final next = List<String>.from(selected);
                  if (check == true) {
                    next.add(entry.key);
                  } else {
                    next.remove(entry.key);
                  }
                  change(_clear, next.isEmpty ? null : next);
                },
              ),
        ] else
          const Text('There are no public inputs to clear or focus.'),
        const SizedBox(height: 12),
      ],
    );
  }
}
