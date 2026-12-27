import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'projection.dart';
import 'visual_palette.dart';
import 'visual_preview.dart' show PreviewSizing;

const _symbols = {
  'home': Icons.home_outlined,
  'info': Icons.info_outline,
  'star': Icons.star_outline,
  'check': Icons.check,
  'event': Icons.event_outlined,
  'schedule': Icons.schedule,
  'person': Icons.person_outline,
  'add': Icons.add,
  'list': Icons.list,
  'edit': Icons.edit_outlined,
  'search': Icons.search,
  'settings': Icons.settings_outlined,
  'favorite': Icons.favorite_outline,
  'place': Icons.place_outlined,
  'warning': Icons.warning_amber_outlined,
  'help': Icons.help_outline,
  'mail': Icons.mail_outline,
  'phone': Icons.phone_outlined,
  'image': Icons.image_outlined,
  'arrow': Icons.arrow_forward,
};

class VisualIconPicker extends StatelessWidget {
  const VisualIconPicker({
    super.key,
    required this.token,
    required this.choose,
  });
  final String? token;
  final ValueChanged<String> choose;

  @override
  Widget build(BuildContext context) => DropdownButtonFormField<String>(
    isExpanded: true,
    initialValue: _symbols.containsKey(token) ? token : null,
    decoration: InputDecoration(
      labelText: 'Icon',
      errorText: _symbols.containsKey(token) ? null : 'Choose an icon.',
    ),
    items: [
      for (final item in _symbols.entries)
        DropdownMenuItem(
          value: item.key,
          child: Row(
            children: [
              Icon(item.value, size: 20),
              const SizedBox(width: 8),
              Expanded(child: Text(item.key, overflow: TextOverflow.ellipsis)),
            ],
          ),
        ),
    ],
    onChanged: (v) {
      if (v != null) choose(v);
    },
  );
}

const _layoutKeys = {
  'align',
  'wrap',
  'gap',
  'padding',
  'flex',
  'min_width',
  'max_width',
  'min_height',
  'max_height',
};

/// Keep sizing edits separate from content, binding and selection.
class VisualProperties extends StatelessWidget {
  const VisualProperties({
    super.key,
    required this.block,
    required this.onChange,
  });
  final Data block;
  final ValueChanged<Data> onChange;

  /// Validate and apply a pending size before the canvas snapshots a review.
  /// A keyboard shortcut does not move focus like a tap on the toolbar does.
  static bool commitFocused() {
    final context = FocusManager.instance.primaryFocus?.context;
    if (context == null || !context.mounted) return true;
    return context.findAncestorStateOfType<_NumberState>()?.commit() ?? true;
  }

  void patch(List<String> keys, Object? value) {
    final next = {...block};
    for (final key in keys) {
      if (value == null) {
        next.remove(key);
      } else {
        next[key] = value;
      }
    }
    onChange(next);
  }

  Widget dimension(String axis, String label) {
    final lo = block['min_$axis'], hi = block['max_$axis'];
    return _Number(
      name: label,
      axis: axis,
      min: 1,
      value: lo == hi ? lo : null,
      hint: lo == hi ? 'Auto' : '${lo ?? 0} – ${hi ?? '∞'}',
      reset: lo != null || hi != null,
      changed: (value) => patch(['min_$axis', 'max_$axis'], value),
    );
  }

  Widget number(
    String key,
    String label, {
    int min = 0,
    int max = 4096,
    String unit = 'px',
  }) => _Number(
    name: label,
    min: min,
    max: max,
    unit: unit,
    value: block[key],
    reset: block[key] != null,
    changed: (value) => patch([key], value),
  );

  Widget limits(String axis) => Column(
    spacing: 10,
    children: [
      number('min_$axis', 'Min $axis', max: block['max_$axis'] ?? 4096),
      number(
        'max_$axis',
        'Max $axis',
        min: ((block['min_$axis'] ?? 0) as int).clamp(1, 4096),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final kind = block['kind'];
    final container = visualContainers.contains(kind);
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      title: const Text('Size & spacing'),
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 12,
            children: [
              const Text(
                'Type a size, use ↑ and ↓ or drag the handle. Enter or Tab applies it.',
              ),
              dimension('width', 'Width'),
              dimension('height', 'Height'),
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                title: const Text('Size limits'),
                expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Padding(
                    padding: EdgeInsets.only(bottom: 10),
                    child: Text(
                      'A fixed size sets both limits. Clear it to use a range.',
                    ),
                  ),
                  limits('width'),
                  const SizedBox(height: 12),
                  limits('height'),
                  const SizedBox(height: 10),
                ],
              ),
              number('padding', 'Padding', max: 128),
              number('flex', 'Flex', min: 1, max: 24, unit: ''),
              if (container) ...[
                if (kind != 'stack')
                  number('gap', 'Gap', max: 128)
                else if (block.containsKey('gap'))
                  TextButton(
                    onPressed: () => patch(['gap'], null),
                    child: const Text('Remove unused stack gap'),
                  ),
                DropdownButtonFormField<String>(
                  initialValue: block['align'] ?? '',
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Alignment'),
                  items: [
                    for (final item in const {
                      '': 'Automatic',
                      'start': 'Start',
                      'center': 'Center',
                      'end': 'End',
                      'stretch': 'Stretch',
                    }.entries)
                      DropdownMenuItem(
                        value: item.key,
                        child: Text(
                          item.value,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                  onChanged: (v) => patch(['align'], v == '' ? null : v),
                ),
                if (kind == 'row')
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Wrap items'),
                    value: block['wrap'] != false,
                    onChanged: (v) => patch(['wrap'], v),
                  ),
              ],
              TextButton.icon(
                icon: const Icon(Icons.restart_alt, size: 18),
                label: const Text('Reset size & spacing'),
                onPressed: _layoutKeys.any(block.containsKey)
                    ? () => patch(_layoutKeys.toList(), null)
                    : null,
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// One gesture or committed text entry makes one reversible edit. Invalid
/// text stays local and never silently becomes a different stored number.
class _Number extends StatefulWidget {
  const _Number({
    required this.name,
    this.axis,
    required this.value,
    required this.changed,
    required this.reset,
    this.hint = 'Auto',
    this.min = 0,
    this.max = 4096,
    this.unit = 'px',
  });
  final String name, hint, unit;
  final String? axis;
  final int? value;
  final bool reset;
  final ValueChanged<int?> changed;
  final int min, max;
  @override
  State<_Number> createState() => _NumberState();
}

class _NumberState extends State<_Number> {
  late final text = TextEditingController(text: current);
  final focus = FocusNode();
  String get current => widget.value?.toString() ?? '';
  String? error;
  double? drag;

  @override
  void didUpdateWidget(_Number old) {
    super.didUpdateWidget(old);
    if (old.value != widget.value ||
        old.min != widget.min ||
        old.max != widget.max ||
        old.hint != widget.hint) {
      text.text = current;
      error = null;
    }
  }

  @override
  void dispose() {
    focus.dispose();
    text.dispose();
    super.dispose();
  }

  bool commit() {
    if (drag != null) return false;
    if (text.text == current) return true;
    final raw = text.text.trim();
    final value = int.tryParse(raw, radix: 10);
    if (raw.isNotEmpty &&
        (value == null || value < widget.min || value > widget.max)) {
      setState(() {
        error = 'Use ${widget.min} to ${widget.max}.';
        if (!focus.hasFocus) text.text = current;
      });
      return false;
    }
    setState(() => error = null);
    widget.changed(value);
    return true;
  }

  int? get baseline {
    final saved = widget.value;
    if (saved != null) return saved;
    if (widget.axis == null) return widget.min;
    final size = PreviewSizing.current(context);
    if (size == null) {
      setState(() => error = 'Enter a size or show the item in a preview.');
      return null;
    }
    return (widget.axis == 'width' ? size.width : size.height).round();
  }

  void step(int delta) {
    final start = int.tryParse(text.text) ?? baseline;
    if (start == null) return;
    text.text = (start + delta).clamp(widget.min, widget.max).toString();
    commit();
  }

  @override
  Widget build(BuildContext context) {
    final name = widget.name.toLowerCase();
    return Row(
      children: [
        Tooltip(
          message: 'Drag to change $name',
          child: MouseRegion(
            cursor: SystemMouseCursors.resizeLeftRight,
            child: GestureDetector(
              excludeFromSemantics: true,
              onHorizontalDragStart: (_) {
                drag = baseline?.toDouble();
                if (drag == null) return;
                if (error != null) setState(() => error = null);
              },
              onHorizontalDragUpdate: (event) {
                if (drag == null) return;
                drag = (drag! + event.delta.dx)
                    .clamp(widget.min, widget.max)
                    .toDouble();
                text.text = drag!.round().toString();
              },
              onHorizontalDragEnd: (_) {
                if (drag == null) return;
                drag = null;
                commit();
              },
              onHorizontalDragCancel: () {
                drag = null;
                text.text = current;
              },
              behavior: HitTestBehavior.opaque,
              child: const SizedBox(
                width: 28,
                height: 48,
                child: Icon(Icons.swap_horiz, size: 20),
              ),
            ),
          ),
        ),
        Expanded(
          child: CallbackShortcuts(
            bindings: {
              const SingleActivator(LogicalKeyboardKey.arrowUp): () => step(1),
              const SingleActivator(LogicalKeyboardKey.arrowDown): () =>
                  step(-1),
              const SingleActivator(
                LogicalKeyboardKey.arrowUp,
                shift: true,
              ): () =>
                  step(10),
              const SingleActivator(
                LogicalKeyboardKey.arrowDown,
                shift: true,
              ): () =>
                  step(-10),
            },
            child: Focus(
              canRequestFocus: false,
              onFocusChange: (active) {
                if (!active && mounted) commit();
              },
              child: TextField(
                controller: text,
                focusNode: focus,
                keyboardType: TextInputType.number,
                textInputAction: TextInputAction.done,
                onEditingComplete: () => focus.unfocus(),
                onTapOutside: (_) => focus.unfocus(),
                onChanged: (_) {
                  if (error != null) setState(() => error = null);
                },
                decoration: InputDecoration(
                  labelText: widget.name,
                  hintText: widget.hint,
                  suffixText: widget.unit.isEmpty ? null : widget.unit,
                  errorText: error,
                  errorMaxLines: 3,
                  isDense: true,
                ),
              ),
            ),
          ),
        ),
        IconButton(
          tooltip: 'Reset $name',
          visualDensity: VisualDensity.compact,
          icon: const Icon(Icons.restart_alt, size: 18),
          onPressed: widget.reset ? () => widget.changed(null) : null,
        ),
      ],
    );
  }
}
