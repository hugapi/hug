part of 'visual_preview.dart';

// Only the preview sees the temporary dimensions. The draft receives one
// change on release, using the original placement, never the simulated tree.
class _ResizeSession {
  _ResizeSession(this.id, this.base, this.origin, this.horizontal, this.zoom);
  final String id;
  final Size base;
  final Offset origin;
  final double horizontal, zoom;
  final changes = <String, int>{};

  void move(Offset point) {
    // Use the initial fit transform. A sibling can move the slot while it
    // reflows, so the live corner is not a stable coordinate origin.
    final delta = (point - origin) / zoom;
    void adjust(String key, double start, double distance) {
      if (distance.abs() < 3) {
        changes.remove(key);
      } else {
        changes[key] = (start + distance).round().clamp(1, 4096);
      }
    }

    adjust('width', base.width, delta.dx * horizontal);
    adjust('height', base.height, delta.dy);
  }

  String get caption => [
    'Shared size',
    if (changes['width'] case final w?) 'Width $w px',
    if (changes['height'] case final h?) 'Height $h px',
    'Esc cancels',
  ].join(' · ');

  List<Data> apply(List<Data> tree) => [
    for (final node in tree)
      if (node['id'] == id)
        {
          ...node,
          for (final axis in changes.entries) ...{
            'min_${axis.key}': axis.value,
            'max_${axis.key}': axis.value,
          },
        }
      else if (node['children'] != null)
        {...node, 'children': apply(VisualDesign.children(node))}
      else
        node,
  ];
}

class _ResizeGrip extends StatefulWidget {
  const _ResizeGrip({
    required super.key,
    required this.placement,
    required this.owner,
    required this.pane,
    required this.edge,
    required this.zoom,
  });
  final Data placement;
  final VisualPreviewState owner;
  final int pane;
  final double edge, zoom;
  @override
  State<_ResizeGrip> createState() => _ResizeGripState();
}

class _ResizeGripState extends State<_ResizeGrip> {
  final focus = FocusNode();
  _ResizeSession? current;
  String get id => widget.placement['id'];
  VisualPreviewState get owner => widget.owner;
  bool get reverse => widget.placement['align'] == 'end';
  double get direction =>
      (Directionality.of(context) == TextDirection.rtl) != reverse ? -1 : 1;
  RenderBox get slot => context.findRenderObject()! as RenderBox;

  Size get baseline {
    final node = widget.placement;
    final measured = _Measurement.viewport(node, slot.size);
    double axis(String key, double fallback) {
      final limit = node['max_$key'];
      return limit != null && node['min_$key'] == limit
          ? (limit as int).toDouble()
          : fallback;
    }

    return Size(axis('width', measured.width), axis('height', measured.height));
  }

  @override
  void dispose() {
    focus.dispose();
    super.dispose();
  }

  void start(DragStartDetails event) {
    if (owner.resizing != null) return;
    focus.requestFocus();
    final scale = widget.placement['align'] == 'center' ? 2 : 1;
    current = _ResizeSession(
      id,
      baseline,
      event.globalPosition,
      direction * scale,
      widget.zoom,
    );
    owner.resize(current);
  }

  void update(DragUpdateDetails event) {
    final drag = current;
    if (drag == null || owner.resizing != drag) return;
    drag.move(event.globalPosition);
    owner.resize(drag);
  }

  void finish({bool save = false}) {
    final drag = current;
    current = null;
    if (drag == null || owner.resizing != drag) return;
    owner.resize(null);
    if (save && drag.changes.isNotEmpty)
      owner.widget.onResize?.call(id, drag.changes);
  }

  void step(String axis, int by) {
    if (owner.resizing != null) return;
    final size = baseline;
    final value = axis == 'width' ? size.width : size.height;
    owner.widget.onResize?.call(id, {
      axis: (value.round() + by).clamp(1, 4096),
    });
  }

  Future<void> exact() async {
    final original = owner.widget;
    final item = widget.placement;
    final changes = <String, int?>{};
    final form = GlobalKey<FormState>();
    final applied = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        scrollable: true,
        title: const Text('Shared size'),
        content: Form(
          key: form,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 14,
            children: [
              const Text(
                'Sizes apply to every preview in logical pixels. Enter a value to replace both limits or leave the field untouched to keep its range.',
              ),
              for (final axis in ['width', 'height'])
                Builder(
                  builder: (_) {
                    final min = item['min_$axis'], max = item['max_$axis'];
                    return TextFormField(
                      autofocus: axis == 'width',
                      initialValue: min == max ? min?.toString() : null,
                      keyboardType: TextInputType.number,
                      decoration: InputDecoration(
                        labelText: axis == 'width'
                            ? 'Shared width'
                            : 'Shared height',
                        suffixText: 'px',
                        hintText: min == max
                            ? 'Automatic'
                            : '${min ?? 0} – ${max ?? '∞'}',
                      ),
                      onChanged: (text) =>
                          changes[axis] = int.tryParse(text.trim(), radix: 10),
                      validator: (text) {
                        if (text == null || text.trim().isEmpty) return null;
                        final number = int.tryParse(text.trim(), radix: 10);
                        return number == null || number < 1 || number > 4096
                            ? 'Use 1 to 4096.'
                            : null;
                      },
                    );
                  },
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog, false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () {
              changes.addAll({'width': null, 'height': null});
              Navigator.pop(dialog, true);
            },
            child: const Text('Reset both'),
          ),
          FilledButton(
            onPressed: () {
              if (form.currentState!.validate()) Navigator.pop(dialog, true);
            },
            child: const Text('Apply size'),
          ),
        ],
      ),
    );
    if (mounted &&
        applied == true &&
        original == owner.widget &&
        changes.isNotEmpty) {
      original.onResize?.call(id, changes);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final left = direction < 0;
    final title =
        'Resize ${_label(widget.placement).characters.take(48)} in preview ${widget.pane + 1}';
    return LayoutBuilder(
      builder: (context, box) {
        final width = _Measurement.viewport(
          widget.placement,
          box.biggest,
        ).width;
        final inset =
            (box.maxWidth - width) *
            (widget.placement['align'] == 'center' ? 0.5 : 1.0);
        return Stack(
          children: [
            Positioned(
              bottom: 0,
              left: left ? inset : null,
              right: left ? null : inset,
              width: math.min(box.maxWidth, widget.edge),
              height: math.min(box.maxHeight, widget.edge),
              child: CallbackShortcuts(
                bindings: {
                  const SingleActivator(LogicalKeyboardKey.escape): () =>
                      finish(),
                  for (final shift in [false, true]) ...{
                    SingleActivator(
                      LogicalKeyboardKey.arrowLeft,
                      shift: shift,
                    ): () =>
                        step('width', shift ? -10 : -1),
                    SingleActivator(
                      LogicalKeyboardKey.arrowRight,
                      shift: shift,
                    ): () =>
                        step('width', shift ? 10 : 1),
                    SingleActivator(
                      LogicalKeyboardKey.arrowUp,
                      shift: shift,
                    ): () =>
                        step('height', shift ? -10 : -1),
                    SingleActivator(
                      LogicalKeyboardKey.arrowDown,
                      shift: shift,
                    ): () =>
                        step('height', shift ? 10 : 1),
                  },
                },
                child: Tooltip(
                  message: 'Drag for shared size · Click for exact values · Arrow keys adjust by 1, Shift by 10',
                  excludeFromSemantics: true,
                  // The pan recognizer can report an end for a cancelled
                  // pointer after it has won the gesture arena.
                  child: Listener(
                    onPointerCancel: (_) => finish(),
                    child: GestureDetector(
                      dragStartBehavior: DragStartBehavior.down,
                      excludeFromSemantics: true,
                      onPanStart: start,
                      onPanUpdate: update,
                      onPanEnd: (_) => finish(save: true),
                      onPanCancel: () => finish(),
                      child: Material(
                        color: colors.primary,
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(6),
                          side: BorderSide(color: colors.onPrimary, width: 1.5),
                        ),
                        child: IconButton(
                          key: ValueKey('resize:${widget.pane}:$id'),
                          focusNode: focus,
                          padding: EdgeInsets.zero,
                          mouseCursor: left
                              ? SystemMouseCursors.resizeUpRightDownLeft
                              : SystemMouseCursors.resizeUpLeftDownRight,
                          onPressed: exact,
                          icon: RotatedBox(
                            quarterTurns: left ? 0 : 1,
                            child: Icon(
                              Icons.open_in_full,
                              size: widget.edge * .55,
                              color: colors.onPrimary,
                              semanticLabel: title,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}
