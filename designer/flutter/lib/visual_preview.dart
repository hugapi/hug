import 'dart:math' as math;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/gestures.dart'
    show DragStartBehavior, PointerScrollEvent;
import 'package:flutter/rendering.dart' show RenderAbstractViewport;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'appearance.dart';
import 'controls.dart';
import 'projection.dart';
import 'tool_browser.dart' show HugToolChooser;
import 'visual_sources.dart';
import 'visual_palette.dart' show visualContainers, visualItems;
import 'visual_block.dart';
import 'visual_design.dart';

part 'visual_measure.dart';
part 'visual_resize.dart';
part 'terminal_preview.dart';

// Unlike a public Python input name, this suffix cannot denote an argument.
const scalarResultSlot = '@result';

/// Sizing gestures ask for the selected placement at the start of the gesture.
/// Reading a render box here yields logical device pixels before fit-to-pane
/// scaling. No simulated dimension is saved by selecting or resizing the host.
class PreviewSizing extends InheritedWidget {
  const PreviewSizing({super.key, required this.read, required super.child});
  final Size? Function() read;
  static Size? current(BuildContext context) =>
      context.getInheritedWidgetOfExactType<PreviewSizing>()?.read();
  @override
  bool updateShouldNotify(PreviewSizing oldWidget) => false;
}

/// One canvas, with an optional synchronized second view. No application request, permission
/// or file chooser crosses this boundary. Sizes and sample states stay local.
class VisualPreview extends StatefulWidget {
  const VisualPreview({
    super.key,
    required this.blocks,
    required this.layout,
    required this.selected,
    required this.onSelect,
    required this.onMove,
    this.resultFooter,
    this.onMoveInto,
    this.onResize,
    this.canMove,
    this.layers = const [],
    this.pageBuilder,
    this.terminalRoot,
    this.terminalSelect,
    this.terminalFirst = false,
    this.pageSite,
    this.pageControl,
    this.appearanceWarning,
  });

  /// An authored page shares pane sizing and sample controls with the
  /// inferred canvas. Its Python structure is edited in the page inspector.
  final Widget Function(BuildContext context, String scene)? pageBuilder;
  final Data? pageSite, pageControl, terminalRoot;
  final ValueChanged<String>? terminalSelect;
  final bool terminalFirst;
  final String? appearanceWarning;
  final List<Data> blocks;
  final List<Data> layers;
  final String layout;
  final String? selected;
  final ValueChanged<String> onSelect;
  final Widget Function(String width, Set<String> axes)? resultFooter;

  /// A gap belongs to the original list, before removing the dragged item.
  final void Function(String id, int gap) onMove;
  final void Function(String id, String? parent, int gap)? onMoveInto;

  final void Function(String id, Map<String, int?> changes)? onResize;

  /// The full canvas can also check excluded children that are absent here.
  final bool Function(String id, String? parent)? canMove;

  @override
  State<VisualPreview> createState() => VisualPreviewState();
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

// These are the public appearance targets. A size preset never changes either.
const _renderers = {'web': 'Web', 'native': 'Native', 'terminal': 'Terminal'};
const _platforms = {
  TargetPlatform.linux: 'Linux',
  TargetPlatform.windows: 'Windows',
  TargetPlatform.macOS: 'macOS',
  TargetPlatform.android: 'Android',
  TargetPlatform.iOS: 'iOS',
};

class _Options {
  _Options(this.device, this.renderer, this.platform);
  _Device device;
  String renderer;
  TargetPlatform platform;
  String get platformName => platform.name.toLowerCase();
  bool settings = false;
  bool fit = false;
  double? customWidth;

  void preset(_Device value, {bool fill = false}) {
    device = value;
    fit = fill;
    customWidth = null;
  }

  String toolQuery = '';
  _Scene scene = _Scene.many;
  bool dark = false, large = false, actual = false;
}

class VisualPreviewState extends State<VisualPreview> {
  final _marks = [GlobalKey(), GlobalKey()];
  int _active = 0;
  _ResizeSession? resizing;

  @override
  void didUpdateWidget(VisualPreview oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Never patch a newer draft after a selection or history change.
    resizing = null;
  }

  void resize(_ResizeSession? session) => setState(() => resizing = session);

  Size? get selectedSize {
    for (final index in [_active, 1 - _active]) {
      final mark = _marks[index].currentContext?.findRenderObject();
      if (mark is RenderBox &&
          mark.attached &&
          mark.hasSize &&
          !mark.size.isEmpty) {
        final layer = _marks[index].currentContext
            ?.findAncestorWidgetOfExactType<_Select>();
        return _Measurement.viewport(layer?.placement, mark.size);
      }
    }
    return null;
  }

  late final panes = [
    _Options(_Device.wide, 'web', TargetPlatform.linux)..fit = true,
    _Options(
      _Device.phone,
      widget.terminalFirst ? 'terminal' : 'native',
      TargetPlatform.iOS,
    ),
  ];
  // The authored page dialog opens via the explicit Compare page sizes action.
  late int? solo = widget.pageBuilder == null ? 0 : null;

  late bool compared = widget.pageBuilder != null;
  void toggleCompare() => setState(() {
    if (solo == null) {
      solo = compact = _active;
    } else {
      _active = solo!;
      if (!compared && (panes[0].customWidth ?? panes[0].device.width) < 600) {
        panes[1] = _Options(_Device.wide, 'web', TargetPlatform.linux);
      }
      compared = true;
      solo = null;
    }
  });
  // Small hosts start at a readable scale. An explicit choice survives resize.
  int compact = 1;

  String caption(bool narrow) {
    if (resizing case final session?) return session.caption;
    if (narrow) return 'Simulated · No code runs.';
    if (widget.onResize != null &&
        widget.selected != null &&
        !widget.selected!.contains('/')) {
      return 'Simulated · Drag the corner to resize, or click it for exact values.';
    }
    const guidance =
        'Simulated · No application code runs. Styles apply to all platforms unless overridden.';
    if (widget.selected == null &&
        VisualDesign.flatten(widget.blocks)
            .any((block) => block['form']?['fields']?.isNotEmpty == true)) {
      return '$guidance Select a field to edit it.';
    }
    return guidance;
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, space) {
      final narrow = space.maxWidth < 580;
      final single = narrow && solo == null ? compact : solo;

      return Padding(
        padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
        child: Column(
          children: [
            if (widget.appearanceWarning case final warning?)
              Text(
                warning,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 8),
              child: Row(
                children: [
                  Expanded(child: Text(caption(narrow))),
                  if (narrow && solo == null)
                    for (final i in [0, 1])
                      Tooltip(
                        message: 'Show preview ${i + 1}',
                        excludeFromSemantics: true,
                        child: IconButton(
                          isSelected: i == compact,
                          onPressed: () => setState(() {
                            compact = i;
                            _active = i;
                          }),
                          icon: Icon(switch (panes[i].device) {
                            _Device.desktop ||
                            _Device.wide => Icons.desktop_windows_outlined,
                            _Device.tablet => Icons.tablet,
                            _ => Icons.phone_android,
                          }, semanticLabel: 'Show preview ${i + 1}'),
                        ),
                      ),
                  if (narrow && solo == null)
                    IconButton(
                      tooltip: 'Single canvas',
                      onPressed: toggleCompare,
                      icon: const Icon(Icons.crop_square),
                    )
                  else
                    TextButton.icon(
                      onPressed: toggleCompare,
                      icon: Icon(
                        solo == null ? Icons.crop_square : Icons.compare,
                      ),
                      label: Text(solo == null ? 'Single canvas' : 'Compare'),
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
                        child: Listener(
                          onPointerDown: (_) => _active = i,
                          child: _Pane(
                            canvas: widget,
                            resizing: resizing,
                            index: i,
                            options: panes[i],
                            solo: solo != null,
                            available: math.max(1.0, space.maxWidth - 16),
                            change: (apply) => setState(apply),
                            expand: single == null
                                ? () => setState(() {
                                    _active = i;
                                    solo = i;
                                    compact = i;
                                  })
                                : null,
                          ),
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

enum _Action { dark, large, zoom, inspect }

class _Pane extends StatelessWidget {
  const _Pane({
    required this.canvas,
    required this.resizing,
    required this.index,
    required this.options,
    required this.change,
    required this.expand,
    required this.solo,
    required this.available,
  });
  final VisualPreview canvas;
  final _ResizeSession? resizing;
  final int index;
  final _Options options;
  final ValueChanged<VoidCallback> change;
  final VoidCallback? expand;
  final bool solo;
  final double available;
  bool get filling => solo && options.fit && options.customWidth == null;
  double get pixels =>
      options.customWidth ??
      (filling ? available.floorToDouble() : options.device.width);
  String get width => pixels < 600 ? 'narrow' : 'wide';
  String get dimensions =>
      '${pixels.round()} × ${options.device.height.round()}';
  String get sizeName => options.customWidth != null
      ? 'Custom'
      : filling
      ? 'Fit canvas'
      : options.device.title;
  Set<String> get axes => {
    options.renderer,
    width,
    options.dark ? 'dark' : 'light',
    options.platformName,
  };
  String get label => 'Preview ${index + 1}';

  Widget axis<T extends Object>(
    String title,
    Map<T, String> names,
    T selected,
    ValueChanged<T> select,
  ) => Expanded(
    flex: title == 'platform' ? 5 : 4,
    child: PopupMenuButton<T>(
      tooltip: '$label $title',
      itemBuilder: (_) => [
        for (final entry in names.entries)
          CheckedPopupMenuItem(
            value: entry.key,
            checked: entry.key == selected,
            child: Text(entry.value),
          ),
      ],
      onSelected: (value) => change(() => select(value)),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 44),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Flexible(
              child: Text(
                names[selected]!,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            const Icon(Icons.arrow_drop_down, size: 18),
          ],
        ),
      ),
    ),
  );

  // Trace the selected placement's ancestors, including the placement itself.
  // Resolve property and origin together with the renderer's cascade.
  void sources(BuildContext context) {
    final selected = canvas.selected?.split('/').first;
    final groups = VisualGroups(canvas.blocks);
    final chain = selected == null
        ? null
        : VisualDesign.path(groups.display(), selected);
    final raw = groups.nodes[selected];
    final original = raw == null ? null : groups.originalStyle(raw);
    final site = canvas.pageSite;
    final explicit = siteOverrides(site);
    final layers = VisualDesign.styleLayers(
      [
        ...canvas.layers,
        if (canvas.pageControl case final layer?) layer,
        if (explicit.isNotEmpty)
          {
            'scope': 'hug.site',
            'rules': {'shared': explicit},
          },
      ],
      [
        if (chain != null)
          for (final step in chain) step.node,
      ],
    );
    if (original != null && chain?.last.node['linked'] == true) {
      // The renderer sees a single merged style. The explanation needs
      // ownership of each value, including properties hidden by the copy.
      layers.last = {
        'scope': 'Copy ${raw!['label'] ?? raw['id']} (layer ${raw['id']})',
        'rules': raw['style'] ?? <String, dynamic>{},
        'original': original,
      };
    }
    final values = traceSources(layers, axes);
    final field = canvas.selected?.split('/').elementAtOrNull(1);
    final result = field == null
        ? (canvas.pageControl?['result'] ?? chain?.last.node['result']) as Data?
        : null;
    final mapping = result == null ? null : resultSources(result, axes);
    final placement = chain == null
        ? <String, SourceTrace>{}
        : placementSources(chain.last.node, axes);
    final inputs = chain == null || field == null || field == scalarResultSlot
        ? <String, SourceTrace>{}
        : placementSources(chain.last.node, axes, field: field);

    Iterable<Widget> entries(
      Map<String, String> names,
      Map<String, SourceTrace> traces,
    ) sync* {
      for (final token in names.entries) {
        final trace = traces[token.key];
        if (trace == null) continue;
        final item = trace.current;
        final fallback = trace.inherited;
        final count = trace.declarations.length;
        final name = token.value.toLowerCase();
        String describe(Declaration value) =>
            '${sourceValue(token.key, value.value)} from ${value.owner} · ${value.rule}';
        var expanded = false;
        final small = Theme.of(context).textTheme.bodySmall;
        yield Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${token.value} · ${sourceValue(token.key, item.value)}'),
            Text('${item.owner} · ${item.rule}', style: small),
            if (fallback != null || item.owner != 'Automatic')
              Text(
                fallback == null
                    ? 'Inherits automatic'
                    : 'Inherits ${describe(fallback)}',
                style: small,
              ),
            if (count > 2)
              StatefulBuilder(
                builder: (context, redraw) => Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    TextButton.icon(
                      onPressed: () => redraw(() => expanded = !expanded),
                      icon: Icon(
                        expanded ? Icons.expand_less : Icons.expand_more,
                      ),
                      label: Text(
                        expanded
                            ? 'Hide earlier $name sources'
                            : 'Show all $count $name sources',
                      ),
                    ),
                    if (expanded)
                      for (final earlier in trace.declarations.skip(2))
                        Text(describe(earlier), style: small),
                  ],
                ),
              ),
          ],
        );
      }
    }

    showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text('$label style sources'),
        content: SizedBox(
          width: 380,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            spacing: 10,
            children: [
              Text(
                '${_renderers[options.renderer]} · ${_platforms[options.platform]} · ${options.dark ? 'Dark' : 'Light'}',
              ),
              Text(
                '${dimensions} · ${width == 'narrow' ? 'Narrow' : 'Wide'} · ${options.scene.title}',
              ),
              const Text(
                'Size, renderer and platform simulate appearance independently. They don’t change the saved app or run Python.',
              ),
              const Divider(),
              Text(
                chain == null
                    ? 'Application'
                    : 'Selected layer · ${chain.last.node['label'] ?? chain.last.node['id']}',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              if (inputs.isNotEmpty) ...[
                Text(
                  'Selected input · $field',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
                ...entries(inputNames, inputs),
              ],
              if (mapping != null && result != null) ...[
                Text(
                  'Result mapping',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
                if (result['page_scope'] case final String owner)
                  Text('Independent table view · $owner'),
                if (result['view_source'] case final String source)
                  Text('Uses the view from $source. Rows stay separate.'),
                const Text(
                  'Matching settings for this preview. Each view uses only the roles it supports.',
                ),
                if (!mapping.containsKey('kind'))
                  const Text('Result view · Automatic by default'),
                if (!mapping.containsKey('fields'))
                  const Text('Field selection · All public columns'),
                ...entries(resultNames, mapping),
                const Divider(),
              ],
              if (placement.isNotEmpty) ...[
                Text(
                  'Placement',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
                ...entries(placementNames, placement),
                const Divider(),
              ],
              if (site?['font'] == 'serif-headings')
                const Text('Heading font · serif · hug.site'),
              if (values.isEmpty && site?['font'] != 'serif-headings')
                const Text('Automatic appearance. No matching style rules.'),
              ...entries(styleNames, values),
              if (MediaQuery.highContrastOf(context))
                const Text('High contrast overrides custom accents.'),
            ],
          ),
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final device = options.device;
    List<Widget> targetControls() => [
      axis(
        'renderer',
        _renderers,
        options.renderer,
        (value) => options.renderer = value,
      ),
      axis(
        'platform',
        _platforms,
        options.platform,
        (value) => options.platform = value,
      ),
    ];
    if (options.renderer == 'terminal') {
      return _TerminalPreview(
        canvas: canvas,
        renderer: targetControls().first,
        expand: expand,
        label: label,
      );
    }
    bool isPreset(_Device preset) =>
        options.customWidth == null &&
        (preset == _Device.wide ? filling : device == preset);
    final zoomLabel = expand != null
        ? 'Expand $label'
        : options.actual
        ? 'Fit $label to width'
        : '$label at actual size';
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
                          checked:
                              !filling &&
                              options.customWidth == null &&
                              size == device,
                          child: Text('${size.title} · ${size.dimensions}'),
                        ),
                    ],
                    onSelected: (v) => change(() => options.preset(v)),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Flexible(
                              child: Text(
                                filling ? 'Fit canvas' : '$sizeName size',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: Theme.of(context).textTheme.titleSmall,
                              ),
                            ),
                            const Icon(Icons.arrow_drop_down, size: 20),
                          ],
                        ),
                        Text(
                          '$dimensions · ${options.scene.title}',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ),
                  ),
                ),
                // Announce the action once, even if hover spans a label change.
                Tooltip(
                  message: zoomLabel,
                  excludeFromSemantics: true,
                  child: IconButton(
                    onPressed:
                        expand ??
                        () => change(() => options.actual = !options.actual),
                    icon: Icon(
                      expand == null && options.actual
                          ? Icons.zoom_out
                          : Icons.zoom_in,
                      semanticLabel: zoomLabel,
                    ),
                  ),
                ),
                PopupMenuButton<_Scene>(
                  tooltip: '$label sample state',
                  icon: Icon(
                    Icons.view_carousel_outlined,
                    semanticLabel: kIsWeb ? null : '$label sample state',
                  ),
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
                  // Flutter web already exposes the tooltip as the button name.
                  icon: Icon(
                    Icons.more_vert,
                    semanticLabel: kIsWeb ? null : '$label display options',
                  ),
                  itemBuilder: (_) => [
                    if (canvas.pageBuilder == null)
                      const PopupMenuItem(
                        value: _Action.inspect,
                        child: Text('Reading order & overflow'),
                      ),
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
                      case _Action.inspect:
                        _inspectLayout(context, this);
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
          Row(
            children: [
              if (solo) ...[
                for (final (preset, icon, caption) in [
                  (_Device.wide, Icons.desktop_windows_outlined, 'Desktop'),
                  (_Device.tablet, Icons.tablet, 'Tablet'),
                  (_Device.phone, Icons.phone_android, 'Phone'),
                ])
                  Expanded(
                    child: TextButton(
                      style: TextButton.styleFrom(
                        minimumSize: const Size(40, 40),
                        padding: const EdgeInsets.symmetric(horizontal: 4),
                        backgroundColor: isPreset(preset)
                            ? colors.secondaryContainer
                            : null,
                        foregroundColor: isPreset(preset)
                            ? colors.onSecondaryContainer
                            : null,
                      ),
                      onPressed: () => change(
                        () => options.preset(
                          preset,
                          fill: preset == _Device.wide,
                        ),
                      ),
                      child: Semantics(
                        selected: isPreset(preset),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              icon,
                              size: 18,
                              semanticLabel: available < 440 ? caption : null,
                            ),
                            if (available >= 440) ...[
                              const SizedBox(width: 6),
                              Flexible(
                                child: Text(
                                  caption,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                  ),
                IconButton(
                  isSelected: options.settings,
                  tooltip: 'Preview settings',
                  icon: Icon(
                    Icons.tune,
                    semanticLabel: kIsWeb ? null : 'Preview settings',
                  ),
                  onPressed: () =>
                      change(() => options.settings = !options.settings),
                ),
              ] else ...[
                ...targetControls(),
              ],
              if (canvas.appearanceWarning == null)
                IconButton(
                  tooltip: '$label style sources',
                  onPressed: () => sources(context),
                  icon: Icon(
                    Icons.info_outline,
                    size: 20,
                    semanticLabel: kIsWeb ? null : '$label style sources',
                  ),
                ),
            ],
          ),
          if (solo && options.settings) ...[
            Row(
              children: [
                const Padding(
                  padding: EdgeInsets.only(left: 10),
                  child: Text('Preview only'),
                ),
                ...targetControls(),
              ],
            ),
            Row(
              children: [
                Padding(
                  padding: const EdgeInsets.only(left: 10),
                  child: Text('${pixels.round()} px'),
                ),
                Expanded(
                  child: Slider(
                    min: 320,
                    max: 1920,
                    divisions: 160,
                    label: '${pixels.round()} px',
                    value: pixels.clamp(320, 1920).toDouble(),
                    semanticFormatterCallback: (value) =>
                        'Preview width ${value.round()} pixels',
                    onChanged: (value) => change(
                      () => options.customWidth = value.roundToDouble(),
                    ),
                  ),
                ),
                TextButton(
                  onPressed: () =>
                      change(() => options.preset(_Device.wide, fill: true)),
                  child: const Text('Fit'),
                ),
              ],
            ),
          ],
          Expanded(
            child: ColoredBox(
              color: colors.surfaceContainer,
              child: LayoutBuilder(
                builder: (context, box) {
                  if (box.biggest.isEmpty) return const SizedBox.shrink();
                  final zoom = options.actual
                      ? 1.0
                      : math.min(1.0, box.maxWidth / pixels);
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
                        width: pixels * zoom,
                        height: height * zoom,
                        child: FittedBox(
                          alignment: Alignment.topCenter,
                          child: SizedBox(
                            width: pixels,
                            height: height,
                            child: MediaQuery(
                              data: media.copyWith(
                                size: Size(pixels, device.height),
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
                                  child: HugAppearance(
                                    layers: canvas.layers,
                                    renderer: options.renderer,
                                    platform: options.platformName,
                                    child: canvas.pageBuilder != null
                                        ? Builder(
                                            builder: (context) =>
                                                canvas.pageBuilder!(
                                                  context,
                                                  options.scene.name,
                                                ),
                                          )
                                        : _Screen(
                                            canvas,
                                            options,
                                            resizing,
                                            index,
                                            zoom,
                                          ),
                                  ),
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
          if (canvas.resultFooter case final footer?) footer(width, axes),
        ],
      ),
    );
  }
}

String _label(Data b) => visualLayerName(b, preview: true);

/// Layers and preview handles always need names, even during a text edit.
/// These fallbacks never become content or image alternatives in the app.
String visualLayerName(Data b, {bool preview = false}) {
  final kind = b['kind'];
  final label = b['label'];
  // A function can have a local layer name distinct from its form caption.
  if ((!preview || kind != 'tool') &&
      label is String &&
      label.trim().isNotEmpty) {
    return label.trim();
  }
  if (kind == 'draft') return b['signature']['name'];
  if (kind == 'tool') return b['form']?['title'] ?? b['target'] ?? 'Tool';
  if (kind == 'snapshot')
    return "Snapshot · ${b['snapshot']?['title'] ?? b['target']}";
  if (kind == 'reuse') return 'Copy of ${b['target']}';
  final item = visualItems[kind];
  if (item == null) return 'Unsupported component';
  final text = b['text'];
  if (text is String && text.trim().isNotEmpty) return text.trim();
  final symbol = b['icon'];
  if (kind == 'icon' && symbol is String && symbol.isNotEmpty) {
    return '${symbol[0].toUpperCase()}${symbol.substring(1)} icon';
  }
  return visualContainers.contains(kind) ? kind : item.$1;
}

/// The host supplies visible placements in reading order. Keep the editor's
/// selection (including a field within a tool) visible on both devices.
class _Screen extends StatelessWidget {
  late final _visibleTools = {
    for (final item in VisualDesign.flatten(blocks))
      if (item['kind'] == 'tool') item['target'],
  };

  bool _automatic(Data? result) {
    final writers =
        (result?['after'] ?? result?['passive_after']) as List? ?? const [];
    return writers.any(_visibleTools.contains);
  }

  // Match the runtime's one destination per top-level container. Search
  // public descriptions and labels, never example inputs or actual values.
  Data _destination(Data block, List<Data> tools) {
    final first = tools.first;

    final grouped = block['label'] != null || tools.length > 1;
    return {
      'id': (first['target'] as String? ?? first['id'] as String)
          .split(':')
          .last,
      'title': block['label'] ?? tools.map(_label).join(' / '),
      'group': first['form']?['group'],
      'description': grouped
          ? [
              for (final t in tools) ...[
                (t['target'] as String?)?.split(':').last,
                _label(t),
                t['form']?['description'],
              ],
            ].whereType<String>().join(' ')
          : first['form']?['description'],
      'children': [
        for (final t in tools)
          <String, dynamic>{
            'group': t['form']?['group'],
            if (_automatic(t['result'])) ...{
              'field_names': t['result']['columns'],
              'presentation': t['result']['presentation'],
              'columns': [
                for (final name in t['result']['columns']) _columnLabel(name),
              ],
            } else ...{
              'inputs': t['inputs'],
              'fields': t['form']?['fields'],
            },
          },
      ],
    };
  }

  _Screen(
    this.canvas,
    this.options,
    _ResizeSession? resizing,
    this.pane,
    this.zoom,
  ) : blocks = VisualGroups(resizing?.apply(canvas.blocks) ?? canvas.blocks)
          .display();
  final VisualPreview canvas;
  final _Options options;
  _Scene get scene => options.scene;
  final double zoom;
  final int pane;
  final List<Data> blocks;

  @override
  Widget build(BuildContext context) {
    if (blocks.isEmpty)
      return DragTarget<String>(
        key: ValueKey('gap:$pane:0'),
        onWillAcceptWithDetails: (d) =>
            d.data.startsWith('new:') && d.data.length > 4,
        onAcceptWithDetails: (d) => canvas.onMove(d.data, 0),
        builder: (_, candidates, _) => Center(
          child: Text(
            candidates.isEmpty
                ? 'Place a tool or add text to start.'
                : 'Drop here',
          ),
        ),
      );
    if (canvas.layout == 'sidebar') {
      Iterable<Data> subtree(Data b) sync* {
        yield b;
        for (final child in b['children'] ?? const []) {
          yield* subtree(child);
        }
      }

      final tools = [
        for (final b in blocks)
          subtree(b).where((n) => n['kind'] == 'tool').toList(),
      ];
      final destinations = [
        for (var i = 0; i < tools.length; i++)
          if (tools[i].isNotEmpty) i,
      ];
      if (destinations.length > 1) {
        // Introductory blocks belong to the next tool. Trailing ones stay
        // with the last tool, just as in the app.
        final current = blocks.indexWhere(
          (b) => subtree(b).any(
            (n) =>
                canvas.selected == n['id'] ||
                (canvas.selected?.startsWith('${n['id']}/') ?? false),
          ),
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
                  child: HugToolChooser(
                    initialQuery: options.toolQuery,
                    onQueryChanged: (query) => options.toolQuery = query,
                    tools: [
                      for (final i in destinations)
                        _destination(blocks[i], tools[i]),
                    ],
                    selected: page,
                    onSelect: (i) =>
                        canvas.onSelect(blocks[destinations[i]]['id']),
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
              blocks.first['kind'] == 'tool' &&
              // Only a plain top-level tool becomes a bare runtime form.
              blocks.first.keys.every(
                const {
                  'id',
                  'kind',
                  'target',
                  'form',
                  'options',
                  'manual_visibility',
                }.contains,
              )
          ? 600
          : 1040,
    );
  }

  Widget _page(int start, int end, double maxWidth) {
    final spots = <String, ({String? parent, int index, int count})>{};
    void index(List<Data> items, String? parent) {
      for (final (i, b) in items.indexed) {
        spots[b['id']] = (parent: parent, index: i, count: items.length);
        if (b['children'] case final List children)
          index(children.cast<Data>(), b['id']);
      }
    }

    index(blocks, null);
    bool accepts(String id, String? parent, int gap) {
      if (parent != null && canvas.onMoveInto == null) return false;
      final from = spots[id];
      if (from == null) return id.startsWith('new:') && id.length > 4;
      if (from.parent == parent && (from.index == gap || from.index + 1 == gap))
        return false;
      return canvas.canMove?.call(id, parent) ??
          VisualDesign.canPlace(canvas.blocks, id, parent);
    }

    void move(String id, String? parent, int gap) {
      if (!accepts(id, parent, gap)) return;
      if (parent == null && spots[id]?.parent == null) {
        canvas.onMove(id, gap);
      } else {
        canvas.onMoveInto?.call(id, parent, gap);
      }
    }

    return SingleChildScrollView(
      primary: false,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
      child: Center(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: maxWidth),
          child: Builder(
            builder: (context) => HugVisualBlock(
              node: {
                'kind': canvas.layout == 'grid' || canvas.layout == 'single'
                    ? 'grid'
                    : 'column',
                'children': blocks.sublist(start, end),
              },
              selected: canvas.selected,
              // Tab switches inside a linked projection stay local. Selecting
              // them still targets only the single, editable placement.
              onSelect: (id) => canvas.onSelect(id.split('/').first),
              render: (block) =>
                  block['kind'] == 'tool' || block['kind'] == 'snapshot'
                  ? Card(
                      margin: EdgeInsets.zero,
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: _tool(context, block),
                      ),
                    )
                  : const Text('Unsupported component.'),
              decorate: (b, body) {
                final String id = b['id'];
                if (id.contains('/')) return body;
                final spot = spots[id]!;
                return _placement(
                  context,
                  b,
                  body,
                  () => move(id, spot.parent, spot.index - 1),
                  () => move(id, spot.parent, spot.index + 2),
                  spot.index > 0,
                  spot.index + 1 < spot.count,
                );
              },
              gap: (block, index, vertical) {
                final String? parent = block['id'];
                if (block['linked'] == true || parent?.contains('/') == true)
                  return const SizedBox.shrink();
                final gap = parent == null ? start + index : index;
                return DragTarget<String>(
                  key: ValueKey(
                    parent == null
                        ? 'gap:$pane:$gap'
                        : 'gap:$pane:$parent:$gap',
                  ),
                  onWillAcceptWithDetails: (d) => accepts(d.data, parent, gap),
                  onAcceptWithDetails: (d) => move(d.data, parent, gap),
                  builder: (context, candidates, rejected) => IgnorePointer(
                    child: Container(
                      padding: vertical
                          ? const EdgeInsets.symmetric(horizontal: 5)
                          : const EdgeInsets.symmetric(vertical: 4),
                      color: candidates.isNotEmpty
                          ? Theme.of(context).colorScheme.primary
                          : Colors.transparent,
                    ),
                  ),
                );
              },
            ),
          ),
        ),
      ),
    );
  }

  Widget _placement(
    BuildContext context,
    Data b,
    Widget child,
    VoidCallback up,
    VoidCallback down,
    bool canUp,
    bool canDown,
  ) {
    final String id = b['id'];
    final label = _label(b);
    final preview = context.findAncestorStateOfType<VisualPreviewState>()!;
    final selected = canvas.selected == id && canvas.onResize != null;
    final rules = b['variants'];
    final applied = selected && rules is Map
        ? resolveAppearance([
            {'rules': rules},
          ], HugAppearance.targets(context))
        : const <String, dynamic>{};
    final resizable =
        selected &&
        !applied.containsKey('width') &&
        !applied.containsKey('height');
    final grip = math.min(64.0, 28 / zoom);
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.arrowUp, alt: true): () {
          if (canUp) up();
        },
        const SingleActivator(LogicalKeyboardKey.arrowDown, alt: true): () {
          if (canDown) down();
        },
      },
      child: _Select(
        key: ValueKey('select:$pane:$id'),
        placement: b,
        label: b['result'] != null ? '$label result' : label,
        selected: canvas.selected == id,
        onTap: () {
          preview._active = pane;
          canvas.onSelect(id);
        },
        child: Stack(
          fit: StackFit.passthrough,
          children: [
            child,
            if (canvas.selected == id ||
                (canvas.selected?.startsWith('${id}/') ?? false))
              Positioned.fill(
                child: IgnorePointer(
                  child: SizedBox(key: preview._marks[pane]),
                ),
              ),
            Positioned(
              top: 0,
              right: resizable ? grip : 0,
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
            if (selected && !resizable)
              const PositionedDirectional(
                end: 0,
                bottom: 0,
                child: Tooltip(
                  message: 'Target size active. Edit or reset it in Style → Target filters.',
                  child: Icon(Icons.lock_outline, size: 20),
                ),
              ),
            if (resizable)
              Positioned.fill(
                child: _ResizeGrip(
                  key: ValueKey('size:$pane:$id'),
                  pane: pane,
                  placement: b,
                  owner: preview,
                  edge: grip,
                  zoom: zoom,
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
    if (b['snapshot'] case final Data snapshot) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          title,
          const Text('Sample · Same loaded page'),
          if (_messages[scene] case final message?)
            Text(message)
          else
            _records(snapshot, scene, _label(b), snapshotView: b['view']),
        ],
      );
    }
    if (form == null && result == null)
      return const Text('Check this tool’s source before previewing.');
    final fields = (form?['fields'] as List? ?? const []).cast<Data>();
    // Match the app: without any visible linked writer, a reader with
    // parameters is an explicit form again. Check the complete draft,
    // including sibling tabs and other pages of the local sidebar.
    final filters = (result?['filters'] as List? ?? const []).cast<Data>();
    final automatic = _automatic(result);
    final pageSize = result?['page_size'] as int?;
    if (pageSize != null && !automatic) {
      return const Text('Restore a linked writer to preview this history.');
    }
    final filtered = filters.isNotEmpty && automatic;
    final manual = result?['copy_columns'] != null && !automatic;
    final showForm =
        form != null &&
        !filtered &&
        (fields.isNotEmpty || result == null || manual);
    final output = '${b['id']}/$scalarResultSlot';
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
                field: true,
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
        if (showForm &&
            supported &&
            result == null &&
            form['scalar_result'] == true)
          _Select(
            key: ValueKey('select:$pane:$output'),
            label: '${_label(b)} result',
            selected: canvas.selected == output,
            onTap: () => canvas.onSelect(output),
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(10),
                border: Border.all(
                  color: Theme.of(context).colorScheme.outlineVariant,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 4,
                children: [
                  Text(
                    form['result_label'] ?? 'Result',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  Text(form['result_hint'] ?? 'Shown after submission.'),
                ],
              ),
            ),
          ),
        if (filtered) ...[
          for (final filter in filters) previewFilter(filter, _label(b)),
          OutlinedButton(
            onPressed: null,
            child: Text(
              'Apply filters',
              semanticsLabel: 'Apply filters · ${_label(b)}',
            ),
          ),
        ],
        if (pageSize != null) ...[
          Text('Up to $pageSize per page · simulated'),
          if (scene == _Scene.many)
            const TextButton(onPressed: null, child: Text('Older')),
        ],
        if (result != null)
          Text(
            automatic
                ? result['after'] != null
                      ? 'Sample result · App calls reader when shown'
                      : 'Sample result · App reads list when shown'
                : manual
                ? 'Sample result · No refresh link detected'
                : 'Sample result',
            style: Theme.of(context).textTheme.labelLarge,
          ),
        if (_messages[scene] case final message?) ...[
          if (scene == _Scene.loading)
            const LinearProgressIndicator(value: .45),
          Semantics(liveRegion: true, child: Text(message)),
        ] else if (result != null)
          _records(result, scene, _label(b)),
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
    this.placement,
    this.field = false,
    required this.selected,
    required this.onTap,
    required this.child,
  });
  final String label;
  final Data? placement;
  final bool field;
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
      final item = context.findRenderObject()!;
      final vertical = Scrollable.of(context, axis: Axis.vertical).position;
      final top = RenderAbstractViewport.of(item)
          .getOffsetToReveal(item, 0)
          .offset;
      // A tall result may extend past the bottom. If its title is already
      // visible, keep the surrounding page in place instead of jumping.
      if (top < vertical.pixels ||
          top > vertical.pixels + vertical.viewportDimension - 48) {
        vertical.ensureVisible(item, alignment: .15);
      }
      final horizontal = Scrollable.maybeOf(
        context,
        axis: Axis.horizontal,
      )?.position;
      horizontal?.ensureVisible(
        item,
        alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
      );
      horizontal?.ensureVisible(
        item,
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
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final highlight = focused
        ? colors.tertiary
        : widget.selected
        ? colors.primary
        : Colors.transparent;
    final text = TextStyle(color: colors.onSurfaceVariant);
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
          // Leave floating labels unobstructed. A leading marker
          // keeps its size and the other pane's geometry stable on focus.
          foregroundDecoration: widget.field
              ? BoxDecoration(
                  border: BorderDirectional(
                    start: BorderSide(color: highlight, width: focused ? 5 : 4),
                  ),
                )
              : BoxDecoration(
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: highlight, width: focused ? 4 : 3),
                ),
          child: widget.field
              ? Theme(
                  data: theme.copyWith(
                    disabledColor: colors.onSurfaceVariant,
                    inputDecorationTheme: theme.inputDecorationTheme.copyWith(
                      floatingLabelStyle: text,
                      labelStyle: text,
                      hintStyle: text,
                      disabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: BorderSide(color: colors.outline),
                      ),
                    ),
                  ),
                  child: widget.child,
                )
              : widget.child,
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

Widget previewFilter(Data input, String title) {
  final choices = input['choices'];
  final index = input['selected'];
  if (!_public(input['name']) ||
      input['label'] is! String ||
      choices is! List ||
      index is! int ||
      index < 0 ||
      index >= choices.length ||
      choices.any((v) => v is! String) ||
      choices.toSet().length != choices.length) {
    return const Text('Check the filter choices before previewing.');
  }
  final label = "${input['label']} · $title";
  // A null dropdown callback alone still produces an enabled web button.
  return Semantics(
    container: true,
    excludeSemantics: true,
    button: true,
    enabled: false,
    label: '$label ${choices[index]}',
    child: DropdownButtonFormField<String>(
      decoration: InputDecoration(labelText: label),
      initialValue: choices[index],
      isExpanded: true,
      items: [
        for (final choice in choices)
          DropdownMenuItem<String>(
            value: choice,
            child: Text(choice, overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: null,
    ),
  );
}

Widget _records(
  Data result,
  _Scene scene,
  String title, {
  String? snapshotView,
}) {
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
    _ => (result['page_size'] as int? ?? 4).clamp(1, 4),
  };
  String sample(int i, String key) {
    return switch (kinds[key]) {
      'bool' => i.isEven ? 'Yes' : 'No',
      'int' => '${i + 1}',
      'float' => '${i + 1}.25',
      'date' => '2026-03-0${i + 1}',
      'datetime' => '2026-03-0${i + 1} 09:30:00+00:00',
      'time' => '09:${30 + i}',
      null when key == 'timestamp' || key == 'created' =>
        '2026-03-0${i + 1} 09:30:00+00:00',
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
    inert: true,
    searchTitle: title,
    snapshotView: snapshotView,
    fieldNames: columns,
    columns: [for (final name in columns.cast<String>()) _columnLabel(name)],
    now: () => DateTime.utc(2026, 3, 5, 10),
    rows: [
      for (var i = 0; i < count; i++)
        [for (final name in columns) sample(i, name)],
    ],
    presentation: result['presentation'],
  );
}

String _columnLabel(String name) => name
    .replaceAll('_', ' ')
    .toLowerCase()
    .replaceAllMapped(RegExp(r'(^|[^a-z])([a-z])'), (m) => m[0]!.toUpperCase());
