import 'dart:async' show Timer;
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show kIsWeb, listEquals, mapEquals;
import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:material_ui/material_ui.dart';

import 'appearance.dart' show HugAppearance, resolveAppearance;

part 'image_proof.dart';
part 'record_views.dart';
part 'record_clock.dart';

/// Shared application and preview styling. Derive paired foreground and
/// background colours together so a custom accent works in either appearance.
ThemeData hugTheme(
  Brightness brightness, {
  Color accent = const Color(0xFF225E98),
}) {
  final colors = ColorScheme.fromSeed(
    seedColor: accent,
    brightness: brightness,
  );
  final base = ThemeData(colorScheme: colors);
  final text = base.textTheme;
  return base.copyWith(
    scaffoldBackgroundColor: brightness == Brightness.light
        ? const Color(0xFFF3F7FC)
        : const Color(0xFF101923),
    textTheme: text.copyWith(
      headlineMedium: text.headlineMedium?.copyWith(
        fontWeight: FontWeight.w700,
      ),
      headlineSmall: text.headlineSmall?.copyWith(
        fontWeight: FontWeight.w700,
        letterSpacing: -0.4,
      ),
      bodyMedium: text.bodyMedium?.copyWith(height: 1.45),
    ),
    cardTheme: CardThemeData(
      elevation: 0,
      color: brightness == Brightness.light
          ? colors.surfaceContainerLowest
          : colors.surfaceContainer,
      shape: RoundedRectangleBorder(
        side: BorderSide(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(18),
      ),
    ),
    inputDecorationTheme: InputDecorationThemeData(
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
      helperStyle: text.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
      errorStyle: text.bodyMedium?.copyWith(color: colors.error),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(48, 48),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        textStyle: text.titleSmall?.copyWith(fontWeight: FontWeight.w700),
      ),
    ),
  );
}

/// Spacing for authored pages and their inert studio previews.
double hugSiteSpacing(Map<String, dynamic> style) => switch (style['spacing']) {
  'compact' => 10,
  'spacious' => 28,
  _ => 18,
};

/// Apply validated site settings without overriding high-contrast colors.
ThemeData hugSiteTheme(BuildContext context, Map<String, dynamic> style) =>
    HugAppearance.siteTheme(context, style);

/// A single authored row. The live page owns any edit action separately.
class HugRecordFields extends StatelessWidget {
  const HugRecordFields({super.key, required this.columns, required this.row});
  final List<dynamic> columns;
  final List<dynamic> row;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const Divider(),
      for (int i = 0; i < columns.length; i++)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                flex: 1,
                child: Text(
                  columns[i],
                  style: const TextStyle(fontWeight: FontWeight.bold),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(flex: 3, child: Text(row[i])),
            ],
          ),
        ),
    ],
  );
}

// Caption whitespace-only values without changing the submitted Literal.
// As in HTML, a real option named "(empty)" keeps its original caption.
String _choiceLabel(String value, List<String> choices) {
  if (value.trim().isNotEmpty) return value;
  String escape(int rune) => switch (rune) {
    9 => r'\t',
    10 => r'\n',
    13 => r'\r',
    _ => '\\u${rune.toRadixString(16).padLeft(4, '0')}',
  };
  final base = switch (value) {
    '' => '(empty)',
    ' ' => '(space)',
    _ when value.replaceAll(' ', '').isEmpty => '(${value.length} spaces)',
    _ => '(${value.runes.map(escape).join()})',
  };
  return _distinctCaption(base, choices);
}

String _distinctCaption(String base, List<String> choices) {
  final labels = choices
      .map((v) => v.trim().replaceAll(RegExp(r'\s+'), ' '))
      .toSet();
  var caption = base;
  for (var n = 2; labels.contains(caption); n++) {
    caption = '$base $n';
  }
  return caption;
}

/// Read one page of choices for an explicitly bound reference field.
typedef HugLookup = Future<Map<String, dynamic>> Function(
  String field,
  String query,
  String? page,
);

/// One independent draft. Only the submit button sends values to the adapter.
class HugForm extends StatefulWidget {
  const HugForm({
    super.key,
    required this.form,
    required this.submit,
    this.inert = false,
    this.fieldBuilder,
    this.actionBuilder,
    this.autofocusFirst = false,
    this.chooseFile,
    this.lookup,
  });

  final Map<String, dynamic> form;
  final Future<Map<String, dynamic>> Function(Map<String, dynamic> values)
  submit;
  final bool inert;
  final HugLookup? lookup;

  /// Wrap disabled controls in studio selection affordances only.
  final Widget Function(String name, Widget input)? fieldBuilder;

  /// Inspect the disabled action without intercepting live submissions.
  final Widget Function(Widget button)? actionBuilder;
  final bool autofocusFirst;
  final Future<Uint8List?> Function(int, String?)? chooseFile;

  @override
  State<HugForm> createState() => _HugFormState();
}

class _ListItem {
  _ListItem(String value) : text = TextEditingController(text: value);
  final TextEditingController text;
  final focus = FocusNode();

  void dispose() {
    text.dispose();
    focus.dispose();
  }
}

class _HugFormState extends State<HugForm> {
  final _items = <String, List<_ListItem>>{};
  // Editable rows keep their own control identities across removals. Only
  // submission translates a child to a position such as items[2].minutes.
  final _groups = <String, List<Map<String, String>>>{};
  final _children = <String, Map<String, dynamic>>{};
  int _nextItem = 0;
  final _files = <String, Uint8List>{};
  bool _selecting = false;
  String? _choosing;
  final _referenceLabels = <String, String>{};
  final _focus = <String, FocusNode>{};
  final _button = FocusNode();
  FocusNode? _idleResult;
  bool _submitted = false;
  final _outcomeKey = GlobalKey();
  final _nullFocus = <String, FocusNode>{};
  final _nulls = <String>{};
  final _text = <String, TextEditingController>{};
  final _values = <String, dynamic>{};
  Map<String, dynamic> _errors = {};
  String? _error;
  String? _result;
  Map<String, dynamic>? _records;
  List<_ProofImage> _images = const [];
  bool _showText = false;
  int? _pending;
  DialogRoute<bool>? _review;
  String? _reviewedForm;
  bool get _busy => _pending != null;
  int _generation = 0;
  final _resets = <String, int>{};

  bool get _enabled =>
      !widget.inert &&
      !_busy &&
      !_selecting &&
      _choosing == null &&
      _review == null;
  Iterable<Map<String, dynamic>> get _fields =>
      (widget.form['fields'] as List).cast<Map<String, dynamic>>();

  @override
  void initState() {
    super.initState();
    for (final field in _fields) {
      _initialize(field);
    }
    if (!_enabled) return;
    final target = widget.form['initial_field'];
    final action = widget.form['initial_action'] == true;
    if (widget.form['initial_result'] == true) _idleResult = FocusNode();
    final first = widget.autofocusFirst && _fields.isNotEmpty;
    if (target == null && !action && _idleResult == null && !first) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || _generation != 0 || !_enabled) return;
      if (target is String) {
        _focusField(target);
      } else if (action) {
        _focusNode(_button);
      } else if (_idleResult != null) {
        _focusNode(_idleResult);
      } else if (first) {
        _focusField(_fields.first['name']);
      }
    });
  }

  void _focusField(String name) {
    final first = _groups[name]?.firstOrNull?.values.firstOrNull;
    if (first != null) name = first;
    final node = _nulls.contains(name)
        ? _nullFocus[name] ?? _focus[name]
        : _items[name]?.firstOrNull?.focus ?? _focus[name];
    _focusNode(node);
  }

  void _focusNode(FocusNode? node) {
    node?.requestFocus();
    final target = node?.context;
    if (target != null) {
      Scrollable.ensureVisible(target, alignment: 0.25);
    }
  }

  @override
  void didUpdateWidget(HugForm oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_review != null &&
        (widget.inert || jsonEncode(widget.form) != _reviewedForm)) {
      _cancelReview();
    }
    if (widget.lookup == null &&
        _choosing != null &&
        _fields.any((f) => f['name'] == _choosing && f['reference'] == true)) {
      _choosing = null;
    }
    if (oldWidget.form['id'] != widget.form['id'] ||
        oldWidget.inert != widget.inert) {
      _release();
      _pending = null;
      _errors = {};
      for (final field in _fields) {
        _initialize(field);
      }
    } else {
      // Label, help and order edits keep the draft, selection and errors.
      // Never submit a deleted input or a value from an incompatible control.
      final previous = {
        for (final field in oldWidget.form['fields']) field['name']: field,
      };
      var changed = false;
      for (final field in _fields) {
        final name = field['name'] as String;
        final old = previous.remove(name);
        if (old != null &&
            old['kind'] == field['kind'] &&
            old['reference'] == field['reference'] &&
            old['duration_unit'] == field['duration_unit'] &&
            old['nullable'] == field['nullable'] &&
            old['required'] == field['required'] &&
            old['max_bytes'] == field['max_bytes'] &&
            old['max_items'] == field['max_items'] &&
            (old['kind'] != 'records' ||
                jsonEncode(old['item_fields']) ==
                    jsonEncode(field['item_fields'])) &&
            old['accept'] == field['accept'] &&
            (old['default'] == field['default'] ||
                old['default'] is List &&
                    field['default'] is List &&
                    listEquals(old['default'], field['default'])) &&
            listEquals(old['choices'], field['choices'])) {
          continue;
        }
        _remove(name);
        _initialize(field);
        changed = true;
      }
      if (!changed && previous.isEmpty) return;
      for (final name in previous.keys) {
        _remove(name);
      }
    }
    _generation++;
    _edited = false;
    _loaded = null;
    _clearOutcome();
  }

  void _initialize(Map<String, dynamic> field) {
    final name = field['name'] as String;
    _focus[name] = FocusNode();
    final value = field['default'];
    if (field['nullable'] == true) {
      if (field['kind'] != 'choice') _nullFocus[name] = FocusNode();
      if (field['required'] != true && value == null) _nulls.add(name);
    }
    switch (field['kind']) {
      case 'file':
        break;
      case 'records':
        _groups[name] = [];
        for (final row in value ?? const []) {
          _appendRecord(field, row);
        }
        if (widget.inert && _groups[name]!.isEmpty) _appendRecord(field);
      case 'strings':
        _items[name] = [for (final item in value ?? const []) _ListItem(item)];
      case 'bool':
        _values[name] = value ?? false;
      case 'choice':
        if (value != null) _values[name] = value;
      default:
        _text[name] = TextEditingController(text: value?.toString());
    }
  }

  void _remove(String name) {
    _children.remove(name);
    for (final children
        in _groups.remove(name) ?? const <Map<String, String>>[]) {
      for (final child in children.values) {
        _remove(child);
      }
    }
    _focus.remove(name)?.dispose();
    _nullFocus.remove(name)?.dispose();
    _text.remove(name)?.dispose();
    _items.remove(name)?.forEach((item) => item.dispose());
    if (name == _choosing) _choosing = null;
    _referenceLabels.remove(name);
    _files.remove(name);
    _errors.remove(name);
    _nulls.remove(name);
    _resets.remove(name);
    _values.remove(name);
  }

  void _release() {
    for (final name in _focus.keys.toList()) {
      _remove(name);
    }
  }

  @override
  void dispose() {
    _clearImages();
    _cancelReview();
    _idleResult?.dispose();
    _button.dispose();
    _release();
    super.dispose();
  }

  bool _edited = false;
  String? _loaded;

  Future<void> _loadExample() async {
    if (!_enabled) return;
    final generation = _generation;
    final examples = (widget.form['examples'] as List)
        .cast<Map<String, dynamic>>();
    final selected = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => SimpleDialog(
        title: const Text('Load example'),
        children: [
          for (final example in examples)
            TextButton(
              onPressed: () => Navigator.pop(context, example),
              child: Text(example['name']),
            ),
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
        ],
      ),
    );
    if (selected == null ||
        !mounted ||
        generation != _generation ||
        !_enabled) {
      return;
    }
    if (_edited) {
      final confirm = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Replace current inputs?'),
          content: Text(
            'Loading ${selected['name']} replaces this draft without submitting.',
          ),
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
      if (confirm != true ||
          !mounted ||
          generation != _generation ||
          !_enabled) {
        return;
      }
    }
    final inputs = selected['inputs'] as Map<String, dynamic>;
    setState(() {
      // Rebuild from the form's own defaults. An omitted value must never
      // inherit a previous case's true, null, choice or text.
      _release();
      for (final field in _fields) {
        final name = field['name'] as String;
        if (inputs.containsKey(name)) {
          _initialize({...field, 'default': inputs[name]});
          if (inputs[name] == null) _nulls.add(name);
        } else {
          _initialize(field);
        }
      }
      _generation++;
      _edited = false;
      _clearOutcome();
      _errors = {};
      _loaded = selected['name'];
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _enabled && _fields.isNotEmpty) {
        _focusField(_fields.first['name']);
      }
    });
  }

  // Only copy into top-level controls that accept plain display text. A
  // dotted name is one field, never an instruction to traverse a record.
  Map<String, ({String label, String draft})>? _inspectDraft(
    Map<String, String> values,
  ) {
    if (!mounted || !_enabled || values.isEmpty) return null;
    final inputs = <String, ({String label, String draft})>{};
    for (final entry in values.entries) {
      final name = entry.key;
      final field = _fields.where((f) => f['name'] == name).singleOrNull;
      final controller = _text[name];
      if (controller == null ||
          field == null ||
          field['kind'] != 'str' ||
          field['reference'] == true ||
          field['nullable'] == true ||
          (field['choices'] as List?)?.isNotEmpty == true ||
          entry.value.contains(RegExp(r'[\r\u2028\u2029]')) ||
          field['rows'] == null && entry.value.contains('\n')) {
        return null;
      }
      inputs[name] = (
        label: field['label'] as String? ?? name,
        draft: controller.text,
      );
    }
    return inputs;
  }

  void _replaceDraft(Map<String, String> values) {
    for (final entry in values.entries) {
      _text[entry.key]!.text = entry.value;
      _edit(entry.key, entry.value);
    }
    _focusField(values.keys.first);
  }

  void _edit(String name, Object value, {bool toggleNull = false}) {
    _edited = true;
    if (_review != null) setState(_cancelReview);
    // A rejected dependency belongs to the submitted pair. Editing either
    // input replaces that rejection with live guidance. Keep other errors.
    final dependentErrors = [
      if (_errors.isNotEmpty)
        for (final field in _fields.followedBy(_children.values))
          for (final key in ['available_if', 'requirement'])
            if (field[key]
                case {
                  'op': 'positive' || 'true' || 'equals' || 'not_before',
                  'field': final String source,
                  'message': final String message,
                }
                when source == name && _errors[field['name']] == message)
              field['name'],
    ];
    // TextEditingController already holds the user's draft. Avoid rebuilding
    // every other control on each keystroke.
    if (_loaded == null &&
        !toggleNull &&
        (_text.containsKey(name) || _items.containsKey(name)) &&
        _error == null &&
        _result == null &&
        dependentErrors.isEmpty &&
        !_errors.containsKey(name)) {
      return;
    }
    setState(() {
      _loaded = null;
      if (toggleNull) {
        value == true ? _nulls.add(name) : _nulls.remove(name);
      } else if (!_text.containsKey(name) &&
          !_items.containsKey(name) &&
          !_groups.containsKey(name)) {
        _values[name] = value;
      }
      _errors.remove(name);
      for (final dependent in dependentErrors) {
        _errors.remove(dependent);
      }
      _clearOutcome();
    });
  }

  void _clearImages() {
    for (final item in _images) {
      item.image.evict();
    }
    _images = const [];
    _showText = false;
  }

  void _clearOutcome() {
    _error = _result = null;
    _records = null;
    _clearImages();
  }

  // Invalidate approval immediately. If the owner disappears (for example,
  // after sign-out), remove this exact dialog after the current build.
  void _cancelReview() {
    final route = _review;
    if (route == null) return;
    _review = null;
    _reviewedForm = null;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (route.isActive) route.navigator?.removeRoute(route);
    });
  }

  Future<bool> _confirm(Object prompt) async {
    if (prompt is! String ||
        prompt.trim().isEmpty ||
        prompt.runes.length > 256) {
      setState(
        () => _error = 'Check the confirmation message before submitting.',
      );
      return false;
    }
    final action = widget.form['button'] ?? widget.form['title'];
    final route = DialogRoute<bool>(
      context: context,
      builder: (context) {
        void close(bool approved) {
          if (ModalRoute.of(context)?.isCurrent == true) {
            Navigator.pop(context, approved);
          }
        }

        return AlertDialog(
          scrollable: true,
          title: Text('Confirm $action'),
          content: Text(prompt),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => close(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => close(true),
              child: const Text('Confirm'),
            ),
          ],
        );
      },
    );
    setState(() {
      _reviewedForm = jsonEncode(widget.form);
      _review = route;
    });
    final approved = await Navigator.of(context).push(route);
    if (!mounted || _review != route) return false;
    final matches = jsonEncode(widget.form) == _reviewedForm;
    setState(() {
      _review = null;
      _reviewedForm = null;
    });
    if (approved != true) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _enabled) _button.requestFocus();
      });
    }
    return approved == true && matches;
  }

  Future<void> _submit() async {
    if (!_enabled) return;
    final generation = _generation;
    final originalFocus = FocusManager.instance.primaryFocus;
    final prompt = widget.form['confirmation'];
    if (prompt != null && !await _confirm(prompt)) return;
    if (!mounted || generation != _generation || !_enabled) return;
    // The adapter validates numeric syntax and range. Never silently round,
    // coerce or discard an invalid draft before it gets there.
    final values = <String, dynamic>{
      ..._values,
      for (final file in _files.entries)
        file.key: {'base64': base64Encode(file.value)},
      for (final entry in _items.entries)
        entry.key: [for (final item in entry.value) item.text.text],
      for (final entry in _text.entries) entry.key: entry.value.text,
      // Null overrides the draft for this request without destroying it.
      for (final name in _nulls) name: null,
    };
    final paths = <String, String>{};
    for (final group in _groups.entries) {
      final rows = <Map<String, dynamic>>[];
      for (final (index, children) in group.value.indexed) {
        final row = <String, dynamic>{};
        for (final child in children.entries) {
          paths['${group.key}[$index].${child.key}'] = child.value;
          if (values.containsKey(child.value)) {
            row[child.key] = values.remove(child.value);
          }
        }
        rows.add(row);
      }
      values[group.key] = rows;
    }
    setState(() {
      _loaded = null;
      _files.clear();
      _submitted = true;
      _pending = generation;
      _errors = {};
      _clearOutcome();
    });
    Map<String, dynamic> reply;
    try {
      reply = await widget.submit(values);
    } catch (_) {
      reply = {
        'error': 'Could not confirm the result. Check before trying again.',
      };
    }
    if (!mounted || generation != _pending) return;
    if (generation != _generation) {
      setState(() {
        _pending = null;
        _error = 'The form changed. Check the outcome before submitting again.';
      });
      return;
    }
    String? focus;
    var clearedFocus = false;
    setState(() {
      _pending = null;
      _errors = Map<String, dynamic>.from(reply['errors'] ?? {});
      if (paths.isNotEmpty) {
        _errors = {
          for (final e in _errors.entries) paths[e.key] ?? e.key: e.value,
        };
      }
      _error = reply['error'] as String?;
      if (_errors.isNotEmpty || _error != null) {
        for (final field in _fields) {
          final name = field['name'] as String;
          if (_errors.containsKey(name)) {
            focus = name;
            break;
          }
          focus = _groups[name]
              ?.expand((r) => r.values)
              .where(_errors.containsKey)
              .firstOrNull;
          if (focus != null) break;
        }
        if (focus == null) _error ??= 'Check your submission.';
      } else if (reply['result'] is String) {
        _result = reply['result'];
        _records = reply['records'];
        _images = _proofImages(reply['images']);
        for (final name in widget.form['clear_on_success'] ?? const []) {
          final field = _fields.firstWhere((field) => field['name'] == name);
          _referenceLabels.remove(name);
          final numeric = field['kind'] == 'int' || field['kind'] == 'float';
          if (numeric && field['default'] != null) _nulls.remove(name);
          _text[name]?.text = numeric ? field['default']?.toString() ?? '' : '';
          // A fresh editable semantics node also clears the browser draft.
          _resets[name] = (_resets[name] ?? 0) + 1;
          if (_groups.containsKey(name)) {
            for (final row in _groups[name]!) {
              for (final child in row.values) {
                clearedFocus |= _focus[child]!.hasPrimaryFocus;
                _remove(child);
              }
            }
            _groups[name]!.clear();
          } else if (_items.containsKey(name)) {
            for (final item in _items[name]!) {
              clearedFocus |= item.focus.hasPrimaryFocus;
              item.dispose();
            }
            _items[name]!.clear();
          } else if (_values[name] is bool) {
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
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || generation != _generation || !_enabled) return;
      // An earlier request must not interrupt work on another form.
      final current = FocusManager.instance.primaryFocus;
      if (current != null &&
          current is! FocusScopeNode &&
          current != originalFocus &&
          !clearedFocus) {
        return;
      }
      if (focus != null) {
        _focusField(focus!);
      } else {
        if (originalFocus == _button) _button.requestFocus();
        final outcome = _outcomeKey.currentContext;
        if (outcome != null) {
          Scrollable.ensureVisible(
            outcome,
            alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
          );
        }
      }
    });
  }

  // Use only the worker's explicit public dependency descriptions. Never
  // change the draft or infer submission eligibility from a hint.
  String? _requirement(Map<String, dynamic> field) {
    if (field['requirement'] case {
      'op': final String op,
      'field': final String source,
      'message': final String message,
    }) {
      if (!_focus.containsKey(source) || _errors[field['name']] == message) {
        return null;
      }
      final value = _nulls.contains(source) ? null : _values[source];
      return switch (op) {
        'not_before' => message,
        // A required bool without a default uses an explicit choice.
        'true' when widget.inert || value == true || value == 'true' => message,
        'equals'
            when field['requirement']['equals'] is String &&
                (widget.inert || value == field['requirement']['equals']) =>
          message,
        _ => null,
      };
    }
    return null;
  }

  Widget _control(Map<String, dynamic> field) {
    final name = field['name'] as String;
    final label = (field['label'] ?? name) as String;
    final checked = _nulls.contains(name);
    final input = _input(field, name, label, checked);
    final nullable = field['nullable'] == true && field['kind'] != 'choice';
    final requirement = _requirement(field);
    if (!nullable && field['requirement'] == null) return input;
    final error = checked ? _errors[name] as String? : null;
    final optionalClock =
        nullable && const {'date', 'time', 'datetime'}.contains(field['kind']);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!optionalClock) input,
        if (nullable)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(optionalClock ? 'Set $label' : 'Use null for $label'),
            focusNode: _nullFocus[name],
            value: optionalClock ? !checked : checked,
            subtitle: error == null
                ? null
                : Text(
                    error,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
            onChanged: _enabled
                ? (value) => _edit(
                    name,
                    optionalClock ? value != true : value!,
                    toggleNull: true,
                  )
                : null,
          ),
        if (optionalClock && (!checked || widget.inert)) input,
        if (requirement != null)
          Semantics(
            container: true,
            liveRegion: !widget.inert,
            child: Text(
              requirement,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
      ],
    );
  }

  // Take one local clock reading on explicit activation, never on preview
  // or rebuild. The Python date/time inputs use offset-free wall time.
  void _useClock(String name, String kind) {
    if (!_enabled || _nulls.contains(name)) return;
    final local = DateTime.now().toIso8601String();
    final draft = switch (kind) {
      'date' => local.substring(0, 10),
      'time' => local.substring(11, 19),
      _ => local.substring(0, 19),
    };
    _text[name]!.text = draft;
    _edit(name, draft);
    _focusField(name);
  }

  // A single-line input can scroll the year or seconds out of view. Keep a
  // wrapping copy available at narrow widths without parsing it as an instant.
  Widget _clockDraft(String name) => LayoutBuilder(
    builder: (context, box) => ValueListenableBuilder<TextEditingValue>(
      valueListenable: _text[name]!,
      builder: (context, value, _) {
        final draft = value.text;
        if (draft.isEmpty ||
            draft.length > 23 ||
            !RegExp(r'^[0-9T:.-]+$').hasMatch(draft)) {
          return const SizedBox.shrink();
        }
        final theme = Theme.of(context).textTheme;
        final width = TextPainter.computeWidth(
          text: TextSpan(text: draft, style: theme.bodyLarge),
          textDirection: TextDirection.ltr,
          textScaler: MediaQuery.textScalerOf(context),
        );
        // Reserve the trailing picker tap target and field padding.
        if (width + kMinInteractiveDimension + 24 <= box.maxWidth) {
          return const SizedBox.shrink();
        }
        return ExcludeSemantics(
          child: Text(
            draft.replaceFirst('T', ' '),
            textDirection: TextDirection.ltr,
            style: theme.bodySmall,
          ),
        );
      },
    ),
  );

  Future<void> _pick(String name, String kind) async {
    final generation = _generation;
    final original = _text[name]!.text;
    final parts = original.split('T');
    final now = DateTime.now();
    String two(int value) => value.toString().padLeft(2, '0');
    String date(DateTime value) =>
        "${value.year.toString().padLeft(4, '0')}-${two(value.month)}-${two(value.day)}";
    String result = '';
    if (kind != 'time') {
      final initial = DateTime.tryParse(parts.first);
      final day = await showDatePicker(
        context: context,
        initialDate:
            initial != null && initial.year > 0 && date(initial) == parts.first
            ? initial
            : now,
        firstDate: DateTime(1),
        lastDate: DateTime(9999, 12, 31),
      );
      if (day == null || !mounted || generation != _generation) return;
      result = date(day);
    }
    if (kind != 'date') {
      final time = parts.last;
      final parsed = RegExp(
        r'^([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d{1,3})?)?$',
      ).firstMatch(time);
      final initial = parsed == null
          ? TimeOfDay.fromDateTime(now)
          : TimeOfDay(
              hour: int.parse(parsed[1]!),
              minute: int.parse(parsed[2]!),
            );
      final answer = await showTimePicker(
        context: context,
        initialTime: initial,
      );
      if (answer == null || !mounted || generation != _generation) return;
      if (kind == 'datetime') result += 'T';
      result += parsed != null && answer == initial
          ? time
          : '${two(answer.hour)}:${two(answer.minute)}';
    }
    if (!_enabled || _text[name]!.text != original) return;
    _text[name]!.text = result;
    _edit(name, result);
    _focusField(name);
  }

  // Flutter Linux does not expose a tooltip as the AT-SPI button name.
  Widget _actionIcon(String label, IconData icon, VoidCallback? action) =>
      Tooltip(
        message: label,
        excludeFromSemantics: true,
        child: IconButton(
          icon: Icon(icon, semanticLabel: label),
          onPressed: action,
        ),
      );

  void _appendRecord(Map<String, dynamic> field, [Map? initial]) {
    final name = field['name'] as String;
    final id = _nextItem++;
    final children = (field['item_fields'] as List)
        .cast<Map<String, dynamic>>();
    final row = <String, String>{
      for (final child in children)
        child['name']: '$name[$id].${child['name']}',
    };
    for (final child in children) {
      final key = child['name'] as String;
      final scoped = <String, dynamic>{
        ...child,
        'name': row[key],
        for (final key in ['available_if', 'requirement'])
          if (child[key] case final Map rule)
            key: {...rule, 'field': row[rule['field']]},
        if (initial?.containsKey(key) == true) 'default': initial![key],
      };
      _children[row[key]!] = scoped;
      _initialize(scoped);
    }
    _groups[name]!.add(row);
  }

  Widget _recordList(
    Map<String, dynamic> field,
    String name,
    String label,
    bool enabled,
    String? hint,
    String? error,
  ) {
    final rows = _groups[name]!;
    final limit = field['max_items'] as int;
    final children = (field['item_fields'] as List)
        .cast<Map<String, dynamic>>();
    void change([int? remove]) {
      if (!_enabled) return;
      if (remove == null) {
        if (rows.length >= limit) return;
        setState(() => _appendRecord(field));
      } else {
        setState(() {
          for (final key in rows.removeAt(remove).values) {
            _remove(key);
          }
        });
      }
      _edit(name, rows);
      final next = rows.isEmpty
          ? name
          : rows[remove != null && remove < rows.length
                    ? remove
                    : rows.length - 1]
                .values
                .first;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _enabled) _focusField(next);
      });
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Semantics(
          header: true,
          child: Text(label, style: Theme.of(context).textTheme.titleMedium),
        ),
        if (hint != null) Text(hint),
        if (error != null)
          Semantics(
            liveRegion: true,
            child: Text(
              error,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        for (final (index, row) in rows.indexed)
          Card.outlined(
            key: ObjectKey(row),
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                spacing: 14,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          '$label ${index + 1}',
                          style: Theme.of(context).textTheme.titleSmall,
                        ),
                      ),
                      _actionIcon(
                        'Remove $label ${index + 1}',
                        Icons.remove_circle_outline,
                        enabled ? () => change(index) : null,
                      ),
                    ],
                  ),
                  for (final child in children)
                    _control({
                      ..._children[row[child['name']]]!,
                      'label':
                          '$label ${index + 1} · ${child['label'] ?? child['name']}',
                    }),
                ],
              ),
            ),
          ),
        if (rows.length >= limit) Text('Maximum of $limit items.'),
        OutlinedButton.icon(
          focusNode: _focus[name],
          onPressed: enabled && rows.length < limit ? () => change() : null,
          icon: const Icon(Icons.add),
          label: Text('Add item to $label'),
        ),
      ],
    );
  }

  Widget _stringList(
    String name,
    String label,
    bool enabled,
    int limit,
    String? hint,
    String? error,
  ) {
    final items = _items[name]!;
    final room = enabled && items.length < limit;

    void change(int index, {bool remove = false}) {
      setState(() {
        if (remove) {
          items.removeAt(index).dispose();
        } else {
          items.insert(index, _ListItem(''));
        }
      });
      _edit(name, items);
      final node = items.isEmpty
          ? _focus[name]!
          : items[index < items.length ? index : items.length - 1].focus;
      node.requestFocus();
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: Theme.of(context).textTheme.titleSmall),
        if (hint != null) Text(hint),
        if (error != null)
          Semantics(
            liveRegion: true,
            child: Text(
              error,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        TextButton.icon(
          focusNode: _focus[name],
          onPressed: room ? () => change(items.length) : null,
          icon: const Icon(Icons.add),
          label: Text('Add item to $label'),
        ),
        if (items.length == limit) Text('Maximum of $limit items.'),
        for (var i = 0; i < items.length; i++)
          Padding(
            key: ObjectKey(items[i]),
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              children: [
                Expanded(
                  child: Semantics(
                    container: true,
                    child: TextField(
                      autofillHints: null,
                      controller: items[i].text,
                      focusNode: items[i].focus,
                      autocorrect: false,
                      enabled: enabled,
                      minLines: 1,
                      maxLines: 4,
                      decoration: InputDecoration(labelText: '$label ${i + 1}'),
                      onChanged: (value) => _edit(name, value),
                    ),
                  ),
                ),
                _actionIcon(
                  'Insert before $label ${i + 1}',
                  Icons.add,
                  room ? () => change(i) : null,
                ),
                _actionIcon(
                  'Remove $label ${i + 1}',
                  Icons.remove,
                  enabled ? () => change(i, remove: true) : null,
                ),
              ],
            ),
          ),
      ],
    );
  }

  Future<void> _choose(String name, int limit, String? accept) async {
    if (!_enabled || widget.chooseFile == null) return;
    final generation = _generation;
    setState(() {
      _files.remove(name);
      _errors.remove(name);
      _clearOutcome();
      _selecting = true;
    });
    try {
      final bytes = await widget.chooseFile!(limit, accept);
      if (!mounted || _generation != generation || bytes == null) return;
      if (bytes.length > limit) throw RangeError('File too large');
      _files[name] = bytes;
      _edited = true;
    } catch (error) {
      if (mounted && _generation == generation) {
        _errors[name] = error is RangeError
            ? 'Choose a file of at most $limit bytes.'
            : 'Choose a readable regular file.';
      }
    } finally {
      if (mounted) {
        setState(() => _selecting = false);
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted && _generation == generation) _focusField(name);
        });
      }
    }
  }

  void _closePicker(String name, String? value, [String? caption]) {
    setState(() {
      _choosing = null;
      if (value != null) {
        _text[name]!.text = value;
        if (caption != null) _referenceLabels[name] = caption;
      }
    });
    if (value != null) _edit(name, value);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _enabled && _focus.containsKey(name)) {
        _focusField(name);
      }
    });
  }

  Widget _input(
    Map<String, dynamic> field,
    String name,
    String label,
    bool checked,
  ) {
    final hint = field['hint'] as String?;
    final inactive = checked && field['kind'] != 'choice';
    final error = inactive ? null : _errors[name] as String?;
    final enabled = _enabled && !inactive;
    final kind = field['kind'];
    if (field['reference'] == true) {
      final id = _text[name]!.text;
      final labelText = _referenceLabels[name];
      final selected = labelText == null ? 'ID $id' : '$labelText · ID $id';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 6,
        children: [
          if (hint != null) Text(hint),
          if (id.isNotEmpty && !checked)
            Semantics(
              container: true,
              child: Text(_choosing == name ? 'Current: $selected' : selected),
            ),
          if (_choosing == name)
            _ReferenceSearch(
              name: name,
              label: label,
              lookup: widget.lookup!,
              close: (choice) => _closePicker(name, choice?.$1, choice?.$2),
            )
          else
            OutlinedButton(
              focusNode: _focus[name],
              onPressed: enabled && widget.lookup != null
                  ? () => setState(() => _choosing = name)
                  : null,
              child: Text('${id.isEmpty ? 'Choose' : 'Change'} $label'),
            ),
          if (enabled && widget.lookup == null)
            const Text('This form cannot look up records.'),
          if (error != null)
            Semantics(
              container: true,
              liveRegion: true,
              child: Text(
                error,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
        ],
      );
    }
    if (kind == 'file') {
      final limit = field['max_bytes'];
      final accept = field['accept'];
      final length = _files[name]?.length;
      return Semantics(
        container: true,
        explicitChildNodes: true,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 6,
          children: [
            Text('$label (required)'),
            if (hint != null) Text(hint),
            Text(
              'Up to $limit bytes.${accept == null ? '' : ' Suggested type: $accept.'}',
            ),
            Wrap(
              spacing: 10,
              children: [
                OutlinedButton(
                  focusNode: _focus[name],
                  onPressed: enabled && widget.chooseFile != null
                      ? () => _choose(name, limit, accept)
                      : null,
                  child: Text(
                    'Choose file',
                    semanticsLabel:
                        'Choose file for $label${error == null ? '' : '. $error'}',
                  ),
                ),
                if (length != null)
                  TextButton(
                    onPressed: enabled
                        ? () => setState(() {
                            _files.remove(name);
                          })
                        : null,
                    child: Text(
                      'Clear',
                      semanticsLabel: 'Clear file for $label',
                    ),
                  ),
              ],
            ),
            Semantics(
              liveRegion: true,
              child: Text(
                error ??
                    (length == null
                        ? 'No file selected.'
                        : 'Selected $length bytes for one submission.'),
                style: error == null
                    ? null
                    : TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          ],
        ),
      );
    }
    if (kind == 'records') {
      return _recordList(field, name, label, enabled, hint, error);
    }
    if (kind == 'strings') {
      return _stringList(name, label, enabled, field['max_items'], hint, error);
    }
    if (kind == 'bool') {
      Widget toggle([String? guidance, String? source]) {
        final note = error ?? guidance ?? hint;
        // A changed dependency must never silently clear a checked box.
        final canChange =
            enabled && (guidance == null || _values[name] == true);
        return CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(label),
          subtitle: note == null
              ? null
              : Text(
                  note,
                  style: TextStyle(
                    color: error == null
                        ? Theme.of(context).colorScheme.onSurfaceVariant
                        : Theme.of(context).colorScheme.error,
                  ),
                ),
          focusNode: _focus[name],
          value: _values[name],
          onChanged: canChange
              ? (value) {
                  _edit(name, value!);
                  // Unchecking the unavailable switch disables it. Keep
                  // keyboard focus on the field that can enable it again.
                  if (guidance != null &&
                      source != null &&
                      _focus[name]!.hasFocus) {
                    _focusField(source);
                  }
                }
              : null,
        );
      }

      // This is a presentation hint from an explicit rule. Opaque Python
      // predicates never run here. The worker checks every submission.
      if (field['available_if'] case {
        'op': 'positive',
        'field': final String source,
        'message': final String message,
      }) {
        final input = _text[source];
        if (input != null &&
            _fields
                .followedBy(_children.values)
                .any(
                  (f) =>
                      f['name'] == source &&
                      f['kind'] == 'int' &&
                      f['reference'] != true,
                )) {
          return ValueListenableBuilder(
            valueListenable: input,
            builder: (context, draft, child) => toggle(
              !_nulls.contains(source) &&
                      (_nonnegativeInteger(draft.text) ?? BigInt.zero) >
                          BigInt.zero
                  ? null
                  : message,
              source,
            ),
          );
        }
      }
      return toggle();
    }
    final unit = kind == 'int' ? field['duration_unit'] : null;
    final duration = unit == 'minutes' || unit == 'seconds';
    if (duration && _choosing == name) {
      return _DurationEditor(
        label: label,
        original: _text[name]!.text,
        unit: unit,
        close: (value) => _closePicker(name, value),
      );
    }
    final format = switch (kind) {
      'date' => 'YYYY-MM-DD',
      'time' => 'HH:MM',
      'datetime' => 'YYYY-MM-DDTHH:MM',
      _ => null,
    };
    final decoration = InputDecoration(
      hintText: format,
      suffixIcon: duration
          ? _actionIcon(
              'Choose duration for $label',
              Icons.timer_outlined,
              enabled ? () => setState(() => _choosing = name) : null,
            )
          : format == null
          ? null
          : _actionIcon(
              'Choose $label',
              kind == 'time' ? Icons.schedule : Icons.calendar_today,
              enabled ? () => _pick(name, kind) : null,
            ),
      labelText: field['required'] == true ? '$label (required)' : label,
      helperText: duration
          ? 'Whole $unit.${hint == null ? '' : ' $hint'}'
          : hint,
      helperMaxLines: 12,
      errorText: error,
      errorMaxLines: 12,
      border:
          Theme.of(context).inputDecorationTheme.border ??
          const OutlineInputBorder(),
    );
    if (kind == 'choice') {
      final choices = (field['choices'] as List).cast<String>();
      // An absent optional choice is a menu item. Keep None distinct from
      // omission, the empty string and a literal option called “Not set”.
      final absent = field['nullable'] == true
          ? _distinctCaption('Not set', choices)
          : null;
      final selected = checked ? absent : _values[name];
      final choiceField = DropdownButtonFormField<String>(
        focusNode: _focus[name],
        decoration: decoration,
        initialValue: selected,
        isExpanded: true,
        items: [
          if (absent != null)
            DropdownMenuItem<String>(value: absent, child: Text(absent)),
          for (final choice in choices)
            DropdownMenuItem<String>(
              value: choice,
              child: Text(
                _choiceLabel(choice, choices),
                overflow: TextOverflow.ellipsis,
              ),
            ),
        ],
        onChanged: enabled
            ? (value) {
                if (value == null) return;
                if (value == absent) {
                  _edit(name, true, toggleNull: true);
                } else {
                  _nulls.remove(name);
                  _edit(name, value);
                }
              }
            : null,
      );
      if (!widget.inert) return Semantics(container: true, child: choiceField);
      // A disabled dropdown can still expose its internal web button as
      // actionable. Give the preview one distinct, read-only description.
      return Semantics(
        container: true,
        excludeSemantics: true,
        button: true,
        enabled: false,
        label: decoration.labelText,
        value: selected is String ? _choiceLabel(selected, choices) : null,
        hint: decoration.helperText,
        child: choiceField,
      );
    }
    final rows = field['rows'] as int?;
    final resetKey = ValueKey((name, _resets[name]));
    final input = TextField(
      autofillHints: null,
      autocorrect: false,
      key: format == null ? null : resetKey,
      focusNode: _focus[name],
      controller: _text[name],
      decoration: decoration,
      enabled: enabled,
      maxLines: rows ?? 1,
      minLines: rows,
      keyboardType: rows != null
          ? TextInputType.multiline
          : switch (kind) {
              'float' => const TextInputType.numberWithOptions(
                signed: true,
                decimal: true,
              ),
              'int' => const TextInputType.numberWithOptions(signed: true),
              'email' => TextInputType.emailAddress,
              _ => TextInputType.text,
            },
      onChanged: (value) => _edit(name, value),
    );
    // Keep the textbox target inside the field, away from adjacent actions.
    if (format == null) {
      // The browser textbox belongs to this semantics boundary. Replacing
      // only its child leaves an unfocused DOM input with the previous draft.
      return Semantics(key: resetKey, container: true, child: input);
    }
    final shortcut = kind == 'date' ? 'Today' : 'Now';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        input,
        if (!checked) _clockDraft(name),
        TextButton(
          onPressed: enabled ? () => _useClock(name, kind) : null,
          child: Text(
            shortcut,
            semanticsLabel:
                'Use ${shortcut.toLowerCase()} for $label, device local time',
          ),
        ),
      ],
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
            container: true,
            header: true,
            child: Text(
              title,
              style: Theme.of(context).textTheme.headlineSmall,
            ),
          ),
          if (description != null && description.isNotEmpty)
            Semantics(
              container: true,
              child: Text(
                description,
                style: TextStyle(
                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                ),
              ),
            ),
          if (!widget.inert &&
              (widget.form['examples'] as List?)?.isNotEmpty == true)
            OutlinedButton.icon(
              onPressed: _enabled ? _loadExample : null,
              label: const Text('Load example'),
              icon: const Icon(Icons.edit_note),
            ),
          if (_loaded != null)
            Semantics(
              liveRegion: true,
              child: Text('Loaded $_loaded. No submission yet.'),
            ),
          for (final (index, field) in _fields.indexed) ...[
            if (field['group'] is String &&
                (index == 0 ||
                    _fields.elementAt(index - 1)['group'] != field['group']))
              Semantics(
                header: true,
                child: Padding(
                  padding: const EdgeInsets.only(top: 12, bottom: 4),
                  child: Text(
                    field['group'],
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ),
            KeyedSubtree(
              key: ObjectKey(_focus[field['name']]),
              child: widget.inert && widget.fieldBuilder != null
                  ? widget.fieldBuilder!(field['name'], _control(field))
                  : _control(field),
            ),
          ],
          if (widget.form['destructive'] == true)
            Text(
              'Destructive action',
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          _action(context, title),
          if (_error != null || _result != null)
            _outcome(context)
          else if (_idleResult != null &&
              widget.form['initial_result'] == true &&
              !widget.inert &&
              !_submitted)
            Semantics(
              container: true,
              child: Focus(
                focusNode: _idleResult,
                child: Builder(builder: _idleHeading),
              ),
            ),
        ],
      ),
    );
  }

  Widget _action(BuildContext context, String title) {
    final button = FilledButton(
      focusNode: _button,
      style: FilledButton.styleFrom(
        minimumSize: const Size(48, 48),
        backgroundColor: widget.form['destructive'] == true
            ? Theme.of(context).colorScheme.error
            : null,
        foregroundColor: widget.form['destructive'] == true
            ? Theme.of(context).colorScheme.onError
            : null,
      ),
      onPressed: _enabled ? _submit : null,
      child: Text(
        _busy ? 'Submitting…' : widget.form['button'] ?? title,
        textAlign: TextAlign.center,
      ),
    );
    if (widget.inert) return widget.actionBuilder?.call(button) ?? button;
    // Desktop scroll views need not inherit a primary controller. Let the
    // focused action reveal the last line without moving focus or resubmitting.
    // Browsers already handle these keys at the page level.
    if (kIsWeb) return button;
    return CallbackShortcuts(
      bindings: {
        if (_result != null || _error != null) ...{
          const SingleActivator(LogicalKeyboardKey.end, control: true): () {
            final outcome = _outcomeKey.currentContext;
            if (outcome != null) {
              Scrollable.ensureVisible(outcome, alignment: 1);
            }
          },
          const SingleActivator(LogicalKeyboardKey.home, control: true): () {
            final action = _button.context;
            if (action != null) Scrollable.ensureVisible(action);
          },
        },
      },
      child: button,
    );
  }

  Widget _idleHeading(BuildContext context) {
    final theme = Theme.of(context);
    final focused = Focus.of(context).hasFocus;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(10),
        border: Border.all(
          color: focused
              ? theme.colorScheme.primary
              : theme.colorScheme.outlineVariant,
          width: 2,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            header: true,
            child: Text(
              widget.form['result_label'] ?? 'Result',
              style: theme.textTheme.titleMedium,
            ),
          ),
          const Text('Submit to see a result.'),
        ],
      ),
    );
  }

  Widget _resultText(TextStyle body, bool unwrapped) {
    if (!unwrapped) return Text(_result!, style: body);
    final style = body.copyWith(fontFamily: 'monospace');
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      // Chromium exposes SelectableText as a disabled, empty textbox.
      child: _images.isNotEmpty && kIsWeb
          ? Semantics(
              container: true,
              child: SelectionArea(child: Text(_result!, style: style)),
            )
          : SelectableText(_result!, style: style),
    );
  }

  Widget _outcome(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    final failed = _error != null;
    final label = widget.form['result_label'] as String?;
    final hint = widget.form['result_hint'] as String?;
    final discloseText = _images.isNotEmpty && _records == null;
    final unwrapped = widget.form['wrap_result'] == false;
    final body = text.bodyLarge!.copyWith(color: colors.onSecondaryContainer);
    return Semantics(
      key: _outcomeKey,
      container: true,
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: failed ? colors.errorContainer : colors.secondaryContainer,
          borderRadius: BorderRadius.circular(10),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 6,
          children: [
            if (failed)
              Text(_error!, style: TextStyle(color: colors.onErrorContainer))
            else ...[
              if (label != null && !discloseText)
                Semantics(
                  container: true,
                  header: true,
                  child: Text(
                    label,
                    style: body.copyWith(fontWeight: FontWeight.w700),
                  ),
                ),
              if (_images.isNotEmpty) _ImageProof(_images),
              if (hint != null) Text(hint, style: body),
              if (_records case final Map<String, dynamic> records) ...[
                Text(_result!, style: body),
                HugRecords(
                  columns: records['columns'],
                  rows: records['rows'],
                  fieldNames: widget.form['field_names'],
                  presentation: widget.form['presentation'],
                  searchTitle: widget.form['title'],
                ),
              ] else ...[
                if (discloseText)
                  Semantics(
                    container: true,
                    expanded: _showText,
                    child: TextButton.icon(
                      icon: Icon(
                        _showText ? Icons.expand_less : Icons.expand_more,
                      ),
                      label: Text(label ?? 'Text result', style: body),
                      onPressed: () => setState(() => _showText = !_showText),
                    ),
                  ),
                if (!discloseText || _showText) _resultText(body, unwrapped),
              ],
            ],
          ],
        ),
      ),
    );
  }
}

// Preserve full precision for integer drafts on the web. This helper is
// only for presentation. Original text is still validated by the server.
final _maxInteger = BigInt.parse('9223372036854775807');
BigInt? _nonnegativeInteger(String text) {
  final digits = RegExp(r'^\+?0*([0-9]{1,19})$').firstMatch(text)?[1];
  if (digits == null) return null;
  final value = BigInt.parse(digits);
  return value <= _maxInteger ? value : null;
}

/// Edit a nonnegative interval as clock components while keeping the raw
/// integer draft untouched until Apply. No conversion to a time of day.
class _DurationEditor extends StatefulWidget {
  const _DurationEditor({
    required this.label,
    required this.original,
    required this.unit,
    required this.close,
  });

  final String label;
  final String original;
  final String unit;
  final ValueChanged<String?> close;

  @override
  State<_DurationEditor> createState() => _DurationEditorState();
}

class _DurationEditorState extends State<_DurationEditor> {
  static final _sixty = BigInt.from(60);
  late final List<String> _names;
  late final List<String> _parts;
  @override
  void initState() {
    super.initState();
    _names = ['Hours', 'Minutes', if (widget.unit == 'seconds') 'Seconds'];
    final original = widget.original.isEmpty
        ? BigInt.zero
        : _nonnegativeInteger(widget.original);
    _parts = List.filled(_names.length, '');
    if (original == null) return;
    var rest = original;
    for (var i = _parts.length - 1; i > 0; i--) {
      _parts[i] = (rest % _sixty).toString();
      rest = rest ~/ _sixty;
    }
    _parts[0] = rest.toString();
  }

  @override
  Widget build(BuildContext context) {
    final values = _parts.map(_nonnegativeInteger).toList();
    final valid =
        values.first != null &&
        values.skip(1).every((v) => v != null && v < _sixty);
    final total = valid
        ? values.skip(1).fold(values.first!, (sum, n) => sum * _sixty + n!)
        : null;
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): () =>
            widget.close(null),
      },
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 10,
        children: [
          Text(widget.label, style: Theme.of(context).textTheme.titleMedium),
          for (final (i, name) in _names.indexed)
            TextFormField(
              autofillHints: null,
              initialValue: _parts[i],
              autofocus: i == 0,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(
                labelText: name,
                errorText: _parts[i].isEmpty
                    ? null
                    : values[i] == null || i > 0 && values[i]! >= _sixty
                    ? (i == 0 ? 'Use nonnegative whole hours.' : 'Use 0 to 59.')
                    : null,
              ),
              onChanged: (text) => setState(() => _parts[i] = text),
            ),
          Semantics(
            liveRegion: true,
            child: Text(
              total == null
                  ? 'Enter each part, using 0 where needed.'
                  : total > _maxInteger
                  ? 'Duration is too large.'
                  : '$total ${widget.unit}',
            ),
          ),
          Wrap(
            spacing: 8,
            children: [
              OutlinedButton(
                onPressed: total != null && total <= _maxInteger
                    ? () => widget.close(total.toString())
                    : null,
                child: const Text('Apply duration'),
              ),
              TextButton(
                onPressed: () => widget.close(null),
                child: const Text('Cancel'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Keep the picker inside the authorized form so losing access closes it.
/// The server resolves and authorizes the submitted ID again on save.
class _ReferenceSearch extends StatefulWidget {
  const _ReferenceSearch({
    required this.name,
    required this.label,
    required this.lookup,
    required this.close,
  });

  final String name;
  final String label;
  final HugLookup lookup;
  final void Function((String, String)? choice) close;

  @override
  State<_ReferenceSearch> createState() => _ReferenceSearchState();
}

class _ReferenceSearchState extends State<_ReferenceSearch> {
  var _query = '';
  var _request = 0;
  var _busy = false;
  String? _message;
  String? _next;
  // Keep only temporary opaque cursors, never cached labels from past reads.
  String? _cursor;
  final _previous = <String?>[];
  List<(String, String)> _items = const [];

  @override
  void initState() {
    super.initState();
    _search();
  }

  void _clear() {
    _request++;
    _items = const [];
    _next = null;
    _busy = false;
    _message = null;
  }

  Future<void> _search({String? page, bool back = false}) async {
    if (_busy) return;
    setState(() {
      _clear();
      _busy = true;
    });
    final request = _request;
    try {
      final reply = await widget.lookup(widget.name, _query, page);
      if (!mounted || request != _request) return;
      final items = reply['items'];
      final next = reply['next'];
      if (items is! List ||
          items.length > 20 ||
          (next != null && (next is! String || next.isEmpty)) ||
          reply.containsKey('error') ||
          reply.containsKey('denied')) {
        throw const FormatException();
      }
      final options = <String, String>{};
      final pattern = RegExp(r'^[1-9]\d{0,18}$');
      for (final item in items) {
        if (item case {'id': final String id, 'label': final String label}) {
          if (!pattern.hasMatch(id) || options.containsKey(id)) {
            throw const FormatException();
          }
          options[id] = label;
        } else {
          throw const FormatException();
        }
      }
      setState(() {
        _busy = false;
        if (back) {
          _previous.removeLast();
        } else if (page == null) {
          _previous.clear();
        } else {
          if (_previous.length == 32) _previous.removeAt(0);
          _previous.add(_cursor);
        }
        _cursor = page;
        _next = next;
        _items = [
          for (final option in options.entries) (option.key, option.value),
        ];
        if (_items.isEmpty) {
          _message = page != null || _query.isNotEmpty
              ? 'No matches.'
              : 'No choices yet. After adding a record, refresh choices.';
        }
      });
    } catch (_) {
      if (mounted && request == _request) {
        setState(() {
          _busy = false;
          _message = 'Could not load options. Check access and search again.';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => CallbackShortcuts(
    bindings: {
      const SingleActivator(LogicalKeyboardKey.escape): () =>
          widget.close(null),
    },
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 6,
      children: [
        TextField(
          autofillHints: null,
          autofocus: true,
          enableSuggestions: false,
          autocorrect: false,
          decoration: InputDecoration(
            labelText: 'Search ${widget.label}',
            errorText: _query.runes.length > 100
                ? 'Use at most 100 characters.'
                : null,
          ),
          textInputAction: TextInputAction.search,
          onChanged: (value) => setState(() {
            _clear();
            _query = value;
            _previous.clear();
            _cursor = null;
          }),
          onSubmitted: (_) {
            if (_query.runes.length <= 100) _search();
          },
        ),
        Wrap(
          children: [
            OutlinedButton(
              onPressed: _busy || _query.runes.length > 100
                  ? null
                  : () => _search(),
              child: Text(_query.isEmpty ? 'Refresh choices' : 'Search'),
            ),
            TextButton(
              onPressed: () => widget.close(null),
              child: const Text('Cancel'),
            ),
          ],
        ),
        if (_busy) const LinearProgressIndicator(),
        if (_message != null)
          Semantics(liveRegion: true, child: Text(_message!)),
        for (final option in _items)
          TextButton(
            style: TextButton.styleFrom(
              alignment: AlignmentDirectional.centerStart,
            ),
            onPressed: () => widget.close(option),
            child: Text('${option.$2} · ID ${option.$1}'),
          ),
        if (!_busy && (_previous.isNotEmpty || _next != null))
          Wrap(
            spacing: 8,
            children: [
              if (_previous.isNotEmpty)
                OutlinedButton(
                  onPressed: () => _search(page: _previous.last, back: true),
                  child: const Text('Previous page'),
                ),
              if (_next != null)
                OutlinedButton(
                  onPressed: () => _search(page: _next),
                  child: const Text('Next page'),
                ),
            ],
          ),
      ],
    ),
  );
}

/// A local form and the exact public source name for each draft input.
/// No lookup, submit callback, record identity or adapter token is carried.
typedef HugPrefill = ({
  GlobalKey<State<HugForm>> form,
  Map<String, String> fields,
});

// Never turn a public label into a record identity or access decision.
bool _draftField(String name) {
  // Match copyable_text and hide_default at the display boundary. The
  // reviewed application is responsible for verifying the Python types.
  const hidden = [
    'password',
    'token',
    'secret',
    'credential',
    'api_key',
    'apikey',
    'passphrase',
    'passcode',
    'passwd',
  ];
  const excluded = {
    'id',
    'identity',
    'revision',
    'version',
    'key',
    'actor',
    'owner',
    'role',
    'permission',
    'pin',
    'otp',
    'pwd',
  };
  return name
      .toLowerCase()
      .split('.')
      .every(
        (part) =>
            part.isNotEmpty &&
            !part.startsWith('_') &&
            !hidden.any(part.contains) &&
            !part.split('_').any(excluded.contains),
      );
}

/// A page of public display values in the order supplied by the adapter.
/// Rendering records never requests data or invokes the source function.
class HugRecords extends StatefulWidget {
  const HugRecords({
    super.key,
    required this.columns,
    required this.rows,
    this.fieldNames,
    this.presentation,
    this.now,
    this.prefill,
    this.inert = false,
    this.searchTitle,
    this.paged = false,
    this.snapshotView,
  });

  final bool inert;
  final String? searchTitle;
  final bool paged;

  /// A second, read-only layout of the same loaded page. Reuse the source
  /// projection including sparse target rules and rounding.
  final String? snapshotView;
  final HugPrefill? prefill;

  /// Stable field names, supplied separately when columns are display labels.
  final List<dynamic>? fieldNames;
  final Map<String, dynamic>? presentation;

  /// Optional device clock replacement for deterministic previews and tests.
  final DateTime Function()? now;

  final List<dynamic> columns;
  final List<dynamic> rows;

  @override
  State<HugRecords> createState() => _HugRecordsState();
}

// A slot has meaning only within one ordered, immutable page. Keep no
// projected cells or identifiers here. A new snapshot starts unselected.
class _PageChoice {
  int? slot;
}

class _HugRecordsState extends State<HugRecords> {
  _PageChoice choice = _PageChoice();

  @override
  void didUpdateWidget(HugRecords oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.rows, widget.rows) ||
        oldWidget.inert != widget.inert ||
        oldWidget.prefill != null ||
        widget.prefill != null ||
        oldWidget.searchTitle != widget.searchTitle ||
        !listEquals(oldWidget.fieldNames, widget.fieldNames) ||
        !listEquals(oldWidget.columns, widget.columns)) {
      choice = _PageChoice();
    }
  }

  @override
  Widget build(BuildContext context) {
    final columns = widget.columns, rows = widget.rows;
    if (columns.isEmpty ||
        columns.any((c) => c is! String) ||
        rows.any(
          (r) =>
              r is! List ||
              r.length != columns.length ||
              r.any((cell) => cell is! String),
        )) {
      choice.slot = null;
      return const Text('Cannot display these entries.');
    }
    final view = _RecordView.resolve(
      widget,
      HugAppearance.targets(context),
      widget.inert || widget.prefill != null ? null : choice,
    );
    if (view == null) {
      choice.slot = null;
      // Never fall back to displaying every column after a stale field edit.
      return const Text('Check the result view and its fields in studio.');
    }
    return view;
  }
}

/// Render the current page, without a client-side copy of application state.
class _RecordView extends StatelessWidget {
  const _RecordView(
    this.kind,
    this.columns,
    this.rows,
    this.title,
    this.subtitle,
    this.time,
    this.metric,
    this.names, {
    this.prefill,
    this.positions,
    this.choice,
    required this.paged,
  });

  // Filtered positions in this one projected page, never record identifiers.
  final List<int>? positions;
  final _PageChoice? choice;
  final bool paged;
  final HugPrefill? prefill;

  final String kind;
  final List<String> columns;
  final List<List<String>> rows;
  final int? title;
  final int? subtitle;
  final int? time;
  final int? metric;
  final List<String> names;

  static Widget? resolve(
    HugRecords source,
    Set<String> axes,
    _PageChoice? choice,
  ) {
    final names = source.fieldNames ?? source.columns;
    if (names.length != source.columns.length ||
        names.any((c) => c is! String) ||
        (source.presentation != null && names.toSet().length != names.length)) {
      return null;
    }
    final presentation = source.presentation ?? const <String, dynamic>{};
    final extra = presentation['targets'];
    if (extra != null && extra is! Map<String, dynamic>) return null;
    final rules = {
      for (final key in ['shared', 'narrow', 'wide'])
        if (presentation[key] != null) key: presentation[key],
      if (extra is Map<String, dynamic>) ...extra,
    };
    if (rules.values.any((v) => v is! Map<String, dynamic>)) return null;
    final props = resolveAppearance([
      {'rules': rules},
    ], axes);
    final snapshot = source.snapshotView;
    if (snapshot != null) {
      const views = {'table', 'cards', 'list', 'grid'};
      final original = props['kind'] ?? 'auto';
      if (!views.contains(snapshot) ||
          original != 'auto' && !views.contains(original) ||
          source.prefill != null) {
        return null;
      }
      props['kind'] = snapshot;
      // Share the loaded page, without local search, selection or a timer.
      props['search'] = false;
      props['clock'] = 'absolute';
    }
    final kind = props['kind'] ?? 'auto';
    if (!const {
      'auto',
      'cards',
      'table',
      'grid',
      'list',
      'timeline',
      'calendar',
      'summary',
      'chart',
      'json',
      'selection',
      'custom',
    }.contains(kind)) {
      return null;
    }
    final fields = props['fields'] ?? names;
    if (fields is! List ||
        fields.isEmpty ||
        fields.toSet().length != fields.length && props['fields'] != null) {
      return null;
    }
    final title = props['title'];
    final subtitle = props['subtitle'];
    final dated = kind == 'timeline' || kind == 'calendar';
    final time = dated ? props['time'] : null;
    final metric = kind == 'chart' || kind == 'summary'
        ? props['metric']
        : null;
    if (kind == 'chart' && metric == null ||
        metric != null &&
            (!fields.contains(metric) ||
                metric == title ||
                metric == subtitle) ||
        kind == 'selection' && title == null) {
      return null;
    }
    if (dated &&
        (!fields.contains(time) || time == title || time == subtitle)) {
      return null;
    }
    if ((title != null && (title == subtitle || !fields.contains(title))) ||
        (subtitle != null && !fields.contains(subtitle))) {
      return null;
    }

    final indexes = props['fields'] == null
        ? List.generate(names.length, (i) => i)
        : [for (final field in fields) names.indexOf(field)];
    if (indexes.contains(-1)) return null;
    // Mappings are authorized against one shared projection only. Never
    // read from source rows to recover a missing or hidden column.
    final link = source.prefill;
    final canCopy =
        link != null &&
        source.fieldNames != null &&
        kind == 'selection' &&
        rules['shared']?['kind'] == 'selection' &&
        !presentation.containsKey('narrow') &&
        !presentation.containsKey('wide') &&
        (extra == null || extra.isEmpty) &&
        link.fields.isNotEmpty &&
        link.fields.values.every(fields.contains) &&
        link.fields.keys.followedBy(link.fields.values).every(_draftField);
    final rows = [
      for (final row in source.rows)
        [for (final i in indexes) row[i] as String],
    ];
    if (props.containsKey('decimals') &&
        const {'auto', 'table', 'list', 'cards', 'grid'}.contains(kind) &&
        !_formatProjection(props['decimals'], fields, rows)) {
      return null;
    }
    final view = _RecordView(
      kind,
      [for (final i in indexes) source.columns[i] as String],
      rows,
      title == null ? null : fields.indexOf(title),
      subtitle == null ? null : fields.indexOf(subtitle),
      time == null ? null : fields.indexOf(time),
      metric == null ? null : fields.indexOf(metric),
      [for (final i in indexes) names[i] as String],
      prefill: canCopy ? link : null,
      choice: choice,
      paged: source.paged,
    );
    final mode = props['clock'] ?? 'absolute';
    final search = props['search'] ?? false;
    if (search is! bool) return null;
    Widget display(Widget Function(_RecordView) render) {
      if (!search || kind == 'summary') {
        final child = render(view);
        return kind == 'selection' || kind == 'calendar' || kind == 'chart'
            ? KeyedSubtree(key: ObjectKey(source.rows), child: child)
            : child;
      }
      return _PageSearch(
        key: ValueKey((
          source.searchTitle,
          jsonEncode(view.names),
          source.inert,
          kind == 'chart' ? (view.title, view.metric) : null,
        )),
        page: ObjectKey(source.rows),
        view: view,
        render: render,
        inert: source.inert,
        title: source.searchTitle,
      );
    }

    if (kind == 'custom') {
      final full = mode == 'absolute' ? _customRecords(view, props) : null;
      if (full == null) return null;
      return display(
        (filtered) => identical(filtered.rows, view.rows)
            ? full
            : _customRecords(filtered, props)!,
      );
    }
    if (mode == 'absolute') return display((filtered) => filtered);
    final field = props['time'];
    if (!const {'relative', 'elapsed', 'upcoming'}.contains(mode) ||
        !const {
          'auto',
          'table',
          'cards',
          'list',
          'grid',
          'timeline',
        }.contains(kind) ||
        !fields.contains(field) ||
        field == title ||
        field == subtitle) {
      return null;
    }
    // An inherited completion column belongs to an elapsed clock only.
    // A more specific relative or upcoming view need not project that column.
    if (rules.values.any(
      (v) => v['end'] != null && v['clock'] == mode && mode != 'elapsed',
    )) {
      return null;
    }
    final end = mode == 'elapsed' ? props['end'] : null;
    if (end != null &&
        (!fields.contains(end) ||
            end == field ||
            end == title ||
            end == subtitle)) {
      return null;
    }
    final now = source.now;
    return display(
      (filtered) => _RecordClock(
        filtered,
        fields.indexOf(field),
        mode,
        now,
        end: end == null ? null : fields.indexOf(end),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    final border = Border.all(color: colors.outlineVariant);
    final radius = BorderRadius.circular(12);
    final label = text.labelLarge?.copyWith(
      color: colors.onSurfaceVariant,
      fontWeight: FontWeight.w700,
    );
    final value = text.bodyMedium?.copyWith(color: colors.onSurface);
    if (kind == 'summary') {
      return _measures(this, context);
    }
    if (rows.isEmpty) {
      return Container(
        decoration: BoxDecoration(border: border, borderRadius: radius),
        alignment: Alignment.center,
        padding: const EdgeInsets.symmetric(vertical: 24),
        child: Text(paged ? 'No entries on this page.' : 'No entries yet.'),
      );
    }

    Widget entry(List<String> row) {
      final compact = kind == 'list' || kind == 'timeline';
      Widget primary(int field, TextStyle? style) => Text(
        row[field],
        style: style,
        semanticsLabel: '${columns[field]}, ${row[field]}',
      );
      return Container(
        padding: EdgeInsets.symmetric(
          horizontal: compact ? 0 : 14,
          vertical: compact ? 6 : 12,
        ),
        decoration: compact
            ? null
            : BoxDecoration(
                color: colors.surface,
                borderRadius: radius,
                border: border,
              ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 6,
          children: [
            if (title case final index?)
              primary(
                index,
                text.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                  color: colors.onSurface,
                ),
              ),
            if (subtitle case final index?)
              primary(
                index,
                text.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
              ),
            for (int i = 0; i < columns.length; i++)
              if (i != title && i != subtitle && i != time)
                MergeSemantics(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(flex: 2, child: Text(columns[i], style: label)),
                      const SizedBox(width: 12),
                      Expanded(flex: 3, child: Text(row[i], style: value)),
                    ],
                  ),
                ),
          ],
        ),
      );
    }

    if (kind == 'chart') {
      return _measures(this, context);
    }
    if (kind == 'json') {
      return _jsonRecords(this);
    }
    if (kind == 'calendar' || kind == 'selection') {
      return _SelectedRecords(view: this, entry: entry);
    }
    if (time case final index?) {
      // Keep the reader's order, including repeated dates in another group.
      // Parse only the date boundary. DateTime.parse would shift offsets.
      final days = <Widget>[];
      final iso = RegExp(r'^(\d{4}-\d{2}-\d{2})(?:[ T](.+))?$');
      String? previous;
      for (final row in rows) {
        final stamp = row[index];
        final parts = iso.firstMatch(stamp);
        if (parts == null && stamp != '—') {
          return const Text('Choose a date or timestamp for this timeline.');
        }
        final day = parts?[1] ?? 'Undated';
        if (day != previous) {
          days.add(
            Semantics(
              container: true,
              header: true,
              child: Text(
                day,
                semanticsLabel: '${columns[index]}, $day',
                style: text.titleSmall?.copyWith(color: colors.primary),
              ),
            ),
          );
          previous = day;
        }
        days.add(
          Container(
            decoration: BoxDecoration(
              border: BorderDirectional(
                start: BorderSide(width: 3, color: colors.primaryContainer),
              ),
            ),
            padding: const EdgeInsetsDirectional.only(start: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (parts?[2] case final clock?)
                  Text(
                    clock,
                    semanticsLabel: '${columns[index]}, $stamp',
                    style: label,
                  ),
                entry(row),
              ],
            ),
          ),
        );
      }
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 10,
        children: days,
      );
    }

    return LayoutBuilder(
      builder: (context, box) {
        if (kind == 'grid') {
          const gap = 10.0;
          final width = box.hasBoundedWidth ? box.maxWidth : 280.0;
          final count = ((width + gap) / (260 + gap)).floor().clamp(1, 4);
          return Wrap(
            spacing: gap,
            runSpacing: gap,
            children: [
              for (final row in rows)
                SizedBox(width: (width + gap) / count - gap, child: entry(row)),
            ],
          );
        }
        if (kind == 'list' ||
            kind == 'cards' ||
            kind == 'auto' && box.maxWidth < 400) {
          return Column(
            spacing: kind == 'list' ? 0 : 10,
            children: [
              for (final (i, row) in rows.indexed) ...[
                if (kind == 'list' && i > 0) const Divider(),
                entry(row),
              ],
            ],
          );
        }
        final grid = Table(
          defaultVerticalAlignment: TableCellVerticalAlignment.middle,
          children: [
            TableRow(
              decoration: BoxDecoration(color: colors.primaryContainer),
              children: [
                for (final column in columns)
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child: Semantics(
                      header: true,
                      child: Text(
                        column,
                        style: label?.copyWith(
                          color: colors.onPrimaryContainer,
                        ),
                      ),
                    ),
                  ),
              ],
            ),
            for (final (index, row) in rows.indexed)
              TableRow(
                decoration: BoxDecoration(
                  color: index.isEven
                      ? colors.surface
                      : colors.surfaceContainerLow,
                ),
                children: [
                  for (int i = 0; i < columns.length; i++)
                    Padding(
                      padding: const EdgeInsets.all(12),
                      child: Text(
                        row[i],
                        style: value,
                        semanticsLabel: '${columns[i]}, ${row[i]}',
                      ),
                    ),
                ],
              ),
          ],
        );
        final minWidth = columns.length * 116.0;
        return Container(
          decoration: BoxDecoration(border: border, borderRadius: radius),
          clipBehavior: Clip.antiAlias,
          child: minWidth <= box.maxWidth
              ? grid
              : SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: SizedBox(width: minWidth, child: grid),
                ),
        );
      },
    );
  }
}
