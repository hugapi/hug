import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'controls.dart';
import 'projection.dart';

/// Two views of the same visible placements. No application request, permission
/// or file chooser crosses this boundary. Sizes and sample states stay local.
class VisualPreview extends StatefulWidget {
  const VisualPreview({
    super.key,
    required this.blocks,
    required this.layout,
    required this.selected,
    required this.onSelect,
    required this.onMove,
  });

  final List<Data> blocks;
  final String layout;
  final String? selected;
  final ValueChanged<String> onSelect;

  /// A gap belongs to the original list, before removing the dragged item.
  final void Function(String id, int gap) onMove;

  @override
  State<VisualPreview> createState() => _PreviewState();
}

enum _Device {
  desktop('Desktop', 1280, 800),
  wide('Wide web', 840, 810),
  tablet('Tablet', 820, 1180),
  narrow('Narrow web', 480, 800),
  phone('iPhone', 390, 844),
  android('Android', 360, 800);

  const _Device(this.title, this.width, this.height);
  final String title;
  final double width, height;
  String get dimensions => '${width.toInt()} × ${height.toInt()}';
}

enum _Scene {
  empty('Empty'),
  single('Single'),
  many('Many'),
  long('Long text'),
  loading('Loading'),
  invalid('Invalid'),
  denied('Denied'),
  offline('Offline'),
  failed('Failed'),
  stale('Saved, refresh failed');

  const _Scene(this.title);
  final String title;
}

class _Options {
  _Options(this.device);
  _Device device;
  _Scene scene = _Scene.many;
  bool dark = false, large = false, actual = false;
}

class _PreviewState extends State<VisualPreview> {
  final panes = [_Options(_Device.wide), _Options(_Device.phone)];
  int? solo;
  int compact = 0;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, space) {
      final narrow = space.maxWidth < 580;
      final single = narrow ? compact : solo;
      return Padding(
        padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 8),
              child: Row(
                children: [
                  const Expanded(
                    child: Text('Simulated · No application code runs.'),
                  ),
                  if (narrow)
                    for (final i in [0, 1])
                      IconButton(
                        tooltip: 'Show preview ${i + 1}',
                        isSelected: i == compact,
                        onPressed: () => setState(() => compact = i),
                        icon: Icon(
                          i == 0
                              ? Icons.desktop_windows_outlined
                              : Icons.phone_android,
                        ),
                      )
                  else if (single != null)
                    TextButton.icon(
                      onPressed: () => setState(() => solo = null),
                      icon: const Icon(Icons.compare),
                      label: const Text('Compare sizes'),
                    ),
                ],
              ),
            ),
            Expanded(
              child: Row(
                spacing: 8,
                children: [
                  for (final i in [0, 1])
                    if (single == null || single == i)
                      Expanded(
                        key: ValueKey(i),
                        flex: i == 0 ? 7 : 5,
                        child: _Pane(
                          canvas: widget,
                          index: i,
                          options: panes[i],
                          change: (apply) => setState(apply),
                          expand: single == null
                              ? () => setState(() => solo = i)
                              : null,
                        ),
                      ),
                ],
              ),
            ),
          ],
        ),
      );
    },
  );
}

enum _Action { dark, large, zoom }

class _Pane extends StatelessWidget {
  const _Pane({
    required this.canvas,
    required this.index,
    required this.options,
    required this.change,
    required this.expand,
  });
  final VisualPreview canvas;
  final int index;
  final _Options options;
  final ValueChanged<VoidCallback> change;
  final VoidCallback? expand;
  String get label => 'Preview ${index + 1}';

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final device = options.device;
    return Material(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: colors.outlineVariant),
      ),
      color: colors.surface,
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 4, 4, 4),
            child: Row(
              children: [
                Expanded(
                  child: PopupMenuButton<_Device>(
                    tooltip: '$label size',
                    itemBuilder: (_) => [
                      for (final size in _Device.values)
                        CheckedPopupMenuItem(
                          value: size,
                          checked: size == device,
                          child: Text('${size.title} · ${size.dimensions}'),
                        ),
                    ],
                    onSelected: (v) => change(() => options.device = v),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Flexible(
                              child: Text(
                                device.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: Theme.of(context).textTheme.titleSmall,
                              ),
                            ),
                            const Icon(Icons.arrow_drop_down, size: 20),
                          ],
                        ),
                        Text(
                          '${device.dimensions} · ${options.scene.title}',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ),
                  ),
                ),
                IconButton(
                  tooltip: expand != null
                      ? 'Expand $label'
                      : options.actual
                      ? 'Fit $label to width'
                      : '$label at actual size',
                  onPressed:
                      expand ??
                      () => change(() => options.actual = !options.actual),
                  icon: Icon(
                    expand == null && options.actual
                        ? Icons.zoom_out
                        : Icons.zoom_in,
                  ),
                ),
                PopupMenuButton<_Scene>(
                  tooltip: '$label sample state',
                  icon: const Icon(Icons.view_carousel_outlined),
                  itemBuilder: (_) => [
                    for (final scene in _Scene.values)
                      CheckedPopupMenuItem(
                        value: scene,
                        checked: scene == options.scene,
                        child: Text(scene.title),
                      ),
                  ],
                  onSelected: (v) => change(() => options.scene = v),
                ),
                PopupMenuButton<_Action>(
                  tooltip: '$label display options',
                  itemBuilder: (_) => [
                    CheckedPopupMenuItem(
                      value: _Action.dark,
                      checked: options.dark,
                      child: const Text('Dark appearance'),
                    ),
                    CheckedPopupMenuItem(
                      value: _Action.large,
                      checked: options.large,
                      child: const Text('Enlarged text'),
                    ),
                    CheckedPopupMenuItem(
                      value: _Action.zoom,
                      checked: options.actual,
                      child: const Text('Actual size'),
                    ),
                  ],
                  onSelected: (action) {
                    switch (action) {
                      case _Action.dark:
                        change(() => options.dark = !options.dark);
                      case _Action.large:
                        change(() => options.large = !options.large);
                      case _Action.zoom:
                        change(() => options.actual = !options.actual);
                    }
                  },
                ),
              ],
            ),
          ),
          Expanded(
            child: ColoredBox(
              color: colors.surfaceContainer,
              child: LayoutBuilder(
                builder: (context, box) {
                  if (box.biggest.isEmpty) return const SizedBox.shrink();
                  final zoom = options.actual
                      ? 1.0
                      : math.min(1.0, box.maxWidth / device.width);
                  final height = math.min(device.height, box.maxHeight / zoom);
                  final media = MediaQuery.of(context);
                  final theme = hugTheme(
                    options.dark ? Brightness.dark : Brightness.light,
                  );
                  return Align(
                    alignment: Alignment.topCenter,
                    child: SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      primary: false,
                      child: SizedBox(
                        width: device.width * zoom,
                        height: height * zoom,
                        child: FittedBox(
                          alignment: Alignment.topCenter,
                          child: SizedBox(
                            width: device.width,
                            height: height,
                            child: MediaQuery(
                              data: media.copyWith(
                                size: Size(device.width, device.height),
                                textScaler: TextScaler.linear(
                                  math.max(
                                    media.textScaler.scale(1),
                                    options.large ? 1.6 : 1.0,
                                  ),
                                ),
                              ),
                              child: Theme(
                                data: theme,
                                child: Material(
                                  color: theme.scaffoldBackgroundColor,
                                  child: _Screen(canvas, options.scene, index),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
          ),
        ],
      ),
    );
  }
}

String _label(Data b) => switch (b['kind']) {
  'tool' => b['form']?['title'] ?? b['target'] ?? 'Tool',
  'spacer' => 'Spacer',
  _ => b['text'] ?? 'Content',
};

/// The host supplies visible placements in reading order. Keep the editor's
/// selection (including a field within a tool) visible on both devices.
class _Screen extends StatelessWidget {
  const _Screen(this.canvas, this.scene, this.pane);
  final VisualPreview canvas;
  final _Scene scene;
  final int pane;
  List<Data> get blocks => canvas.blocks;

  @override
  Widget build(BuildContext context) {
    if (blocks.isEmpty)
      return const Center(child: Text('Place a tool or add text to start.'));
    if (canvas.layout == 'sidebar') {
      final destinations = [
        for (final (i, b) in blocks.indexed)
          if (b['kind'] == 'tool') i,
      ];
      if (destinations.length > 1) {
        // Introductory blocks belong to the next tool. Trailing ones stay
        // with the last tool, just as in the app.
        final current = blocks.indexWhere(
          (b) =>
              canvas.selected == b['id'] ||
              (canvas.selected?.startsWith('${b['id']}/') ?? false),
        );
        final active = destinations.indexWhere((i) => i >= current);
        final page = active < 0 ? destinations.length - 1 : active;
        final start = page == 0 ? 0 : destinations[page - 1] + 1;
        final end = page == destinations.length - 1
            ? blocks.length
            : destinations[page] + 1;
        return LayoutBuilder(
          builder: (context, box) {
            final wide = box.maxWidth >= 760;
            return Flex(
              direction: wide ? Axis.horizontal : Axis.vertical,
              children: [
                SizedBox(
                  width: wide ? 280 : null,
                  height: wide ? null : box.maxHeight * .36,
                  child: ListView(
                    primary: false,
                    children: [
                      for (final i in destinations)
                        ListTile(
                          title: Text(_label(blocks[i])),
                          subtitle: Text(blocks[i]['target']),
                          selected: i == destinations[page],
                          selectedTileColor: Theme.of(context)
                              .colorScheme
                              .secondaryContainer,
                          onTap: () => canvas.onSelect(blocks[i]['id']),
                        ),
                    ],
                  ),
                ),
                Expanded(child: _page(start, end, 640)),
              ],
            );
          },
        );
      }
    }
    return _page(
      0,
      blocks.length,
      blocks.length == 1 &&
              blocks.first['result'] == null &&
              blocks.first['kind'] == 'tool'
          ? 600
          : 1040,
    );
  }

  Widget _page(int start, int end, double maxWidth) => SingleChildScrollView(
    primary: false,
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
    child: Center(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: maxWidth),
        child: LayoutBuilder(
          builder: (context, box) {
            final grid =
                (canvas.layout == 'grid' || canvas.layout == 'single') &&
                box.maxWidth >= 740 &&
                blocks.length > 1;
            final children = <Widget>[_gap(start)];
            for (var i = start; i < end; i++) {
              if (grid && blocks[i]['kind'] == 'tool') {
                final pair = i + 1 < end && blocks[i + 1]['kind'] == 'tool';
                children.add(
                  Stack(
                    children: [
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(child: _placement(context, i)),
                          const SizedBox(width: 20),
                          Expanded(
                            child: pair
                                ? _placement(context, i + 1)
                                : const SizedBox.shrink(),
                          ),
                        ],
                      ),
                      if (pair)
                        Positioned.fill(
                          child: Align(child: _gap(i + 1, vertical: true)),
                        ),
                    ],
                  ),
                );
                if (pair) i++;
              } else {
                children.add(_placement(context, i));
              }
              children.add(_gap(i + 1));
            }
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: children,
            );
          },
        ),
      ),
    ),
  );

  Widget _gap(int gap, {bool vertical = false}) {
    bool accept(String id) {
      final from = blocks.indexWhere((b) => b['id'] == id);
      return from >= 0 && gap != from && gap != from + 1;
    }

    return DragTarget<String>(
      key: ValueKey('gap:$pane:$gap'),
      onWillAcceptWithDetails: (d) => accept(d.data),
      onAcceptWithDetails: (d) {
        if (accept(d.data)) canvas.onMove(d.data, gap);
      },
      builder: (context, candidates, rejected) => Container(
        width: vertical ? 20 : null,
        height: vertical ? double.infinity : 18,
        padding: vertical
            ? const EdgeInsets.symmetric(horizontal: 7)
            : const EdgeInsets.symmetric(vertical: 6),
        child: ColoredBox(
          color: candidates.isNotEmpty
              ? Theme.of(context).colorScheme.primary
              : Colors.transparent,
        ),
      ),
    );
  }

  Widget _placement(BuildContext context, int i) {
    final b = blocks[i];
    final String id = b['id'];
    final label = _label(b);
    final texts = Theme.of(context).textTheme;
    final child = switch (b['kind']) {
      'tool' => Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: _tool(context, b),
        ),
      ),
      'heading' => Semantics(
        header: true,
        child: Text(label, style: texts.headlineMedium),
      ),
      'text' => Text(label),
      'spacer' => const SizedBox(height: 16),
      _ => const Text('Unsupported component.'),
    };
    return CallbackShortcuts(
      bindings: {
        if (i > 0)
          const SingleActivator(LogicalKeyboardKey.arrowUp, alt: true): () =>
              canvas.onMove(id, i - 1),
        if (i < blocks.length - 1)
          const SingleActivator(LogicalKeyboardKey.arrowDown, alt: true): () =>
              canvas.onMove(id, i + 2),
      },
      child: _Select(
        key: ValueKey('select:$pane:$id'),
        label: b['result'] != null ? '$label result' : label,
        selected: canvas.selected == id,
        onTap: () => canvas.onSelect(id),
        child: Stack(
          fit: StackFit.passthrough,
          children: [
            b['kind'] == 'tool'
                ? child
                : Padding(
                    padding: const EdgeInsets.only(right: 28),
                    child: child,
                  ),
            Positioned(
              top: 0,
              right: 0,
              bottom: b['kind'] == 'spacer' ? 0 : null,
              child: Tooltip(
                message: 'Drag to move, or use Alt + ↑ / ↓ while focused',
                child: Draggable<String>(
                  key: ValueKey('drag:$pane:$id'),
                  data: id,
                  maxSimultaneousDrags: 1,
                  feedback: Material(
                    elevation: 5,
                    borderRadius: BorderRadius.circular(8),
                    child: Container(
                      constraints: const BoxConstraints(maxWidth: 230),
                      padding: const EdgeInsets.all(10),
                      child: Text(
                        label,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ),
                  child: MouseRegion(
                    cursor: SystemMouseCursors.grab,
                    child: Icon(
                      Icons.drag_indicator,
                      size: b['kind'] == 'spacer' ? 16 : 24,
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _tool(BuildContext context, Data b) {
    final Data? form = b['form'];
    final Data? result = b['result'];
    final title = Text(
      _label(b),
      style: Theme.of(context).textTheme.headlineSmall,
    );
    if (form == null && result == null)
      return const Text('Check this tool’s source before previewing.');
    final fields = (form?['fields'] as List? ?? const []).cast<Data>();
    final showForm = form != null && (fields.isNotEmpty || result == null);
    final supported = fields.every(
      (f) => _public(f['name']) && f['kind'] != null,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 16,
      children: [
        if (showForm && supported)
          HugForm(
            form: form,
            inert: true,
            submit: (_) =>
                throw StateError('A simulated form cannot be submitted.'),
            fieldBuilder: (name, input) {
              final id = '${b['id']}/$name';
              return _Select(
                key: ValueKey('select:$pane:$id'),
                label: 'Field $name',
                selected: canvas.selected == id,
                onTap: () => canvas.onSelect(id),
                child: IgnorePointer(child: input),
              );
            },
          )
        else ...[
          title,
          if (!supported)
            const Text('Check the input annotations to preview this form.'),
        ],
        if (result != null)
          Text('Sample result', style: Theme.of(context).textTheme.labelLarge),
        if (_messages[scene] case final message?) ...[
          if (scene == _Scene.loading)
            const LinearProgressIndicator(value: .45),
          Semantics(liveRegion: true, child: Text(message)),
        ] else if (result != null)
          _records(result, scene),
      ],
    );
  }
}

/// Selection and keyboard activation belong to the editor. Disabled inputs
/// never acquire focus or consume a pointer event intended for selection.
class _Select extends StatefulWidget {
  const _Select({
    required super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    required this.child,
  });
  final String label;
  final bool selected;
  final VoidCallback onTap;
  final Widget child;
  @override
  State<_Select> createState() => _SelectState();
}

class _SelectState extends State<_Select> {
  bool focused = false;

  void _reveal() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !widget.selected) return;
      Scrollable.ensureVisible(
        context,
        alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
      );
      Scrollable.ensureVisible(
        context,
        alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtStart,
      );
    });
  }

  @override
  void initState() {
    super.initState();
    if (widget.selected) _reveal();
  }

  @override
  void didUpdateWidget(_Select oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.selected && !oldWidget.selected) _reveal();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Semantics(
      container: true,
      explicitChildNodes: true,
      button: true,
      selected: widget.selected,
      label: 'Select ${widget.label}',
      onTap: widget.onTap,
      child: InkWell(
        excludeFromSemantics: true,
        onFocusChange: (v) => setState(() => focused = v),
        onTap: widget.onTap,
        child: Container(
          foregroundDecoration: BoxDecoration(
            borderRadius: BorderRadius.circular(10),
            border: Border.all(
              color: focused
                  ? colors.tertiary
                  : widget.selected
                  ? colors.primary
                  : Colors.transparent,
              width: focused ? 4 : 3,
            ),
          ),
          child: widget.child,
        ),
      ),
    );
  }
}

const _messages = {
  _Scene.loading: 'Loading…',
  _Scene.invalid: 'Check the inputs before saving.',
  _Scene.denied: 'You do not have access to this operation.',
  _Scene.offline: 'Offline. Reconnect before trying again.',
  _Scene.failed: 'The request failed. Check the service and try again.',
  _Scene.stale:
      'Saved. Refresh failed. Retry the read without submitting again.',
};

bool _public(dynamic name) =>
    name is String &&
    name.split('.').every((part) => part.isNotEmpty && !part.startsWith('_'));

Widget _records(Data result, _Scene scene) {
  // Never consume rows, examples or Python defaults, even if supplied.
  final columns = result['columns'] as List?;
  if (columns == null || columns.isEmpty || !columns.every(_public)) {
    return const Text('Check the result fields before previewing.');
  }
  final kinds = {
    for (final f in result['fields'] as List? ?? const []) f['name']: f['kind'],
  };
  final count = switch (scene) {
    _Scene.empty => 0,
    _Scene.single || _Scene.long => 1,
    _ => 4,
  };
  String sample(int i, String key) {
    return switch (kinds[key]) {
      'bool' => i.isEven ? 'True' : 'False',
      'int' => '${i + 1}',
      'float' => '${i + 1}.25',
      'date' => '2026-03-0${i + 1}',
      'datetime' => '2026-03-0${i + 1} 09:30 UTC',
      'time' => '09:${30 + i}',
      null when key == 'timestamp' || key == 'created' =>
        '2026-03-0${i + 1} 09:30 UTC',
      'str' || 'string' || null =>
        scene == _Scene.long
            ? 'A long example that wraps across multiple lines to show how this value fits the available space.'
            : switch (key) {
                'title' => const [
                  'Morning walk',
                  'Read outside',
                  'Sketch a bird',
                  'Visit the pond',
                ][i],
                'author' => const [
                  'Robin Lee',
                  'Casey Kim',
                  'Noor Patel',
                  'Ari Hill',
                ][i],
                _ => '$key ${i + 1}',
              },
      _ => 'Sample ${i + 1}',
    };
  }

  return HugRecords(
    columns: columns,
    rows: [
      for (var i = 0; i < count; i++)
        [for (final name in columns) sample(i, name)],
    ],
    presentation: result['presentation'],
  );
}
