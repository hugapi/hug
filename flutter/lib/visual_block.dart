import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'appearance.dart';

typedef VisualNode = Map<String, dynamic>;

const _arrangements = {'row', 'column', 'grid'};

const _symbols = <String, IconData>{
  'home': Icons.home,
  'info': Icons.info_outline,
  'star': Icons.star,
  'check': Icons.check,
  'event': Icons.event,
  'schedule': Icons.schedule,
  'person': Icons.person_outline,
  'add': Icons.add,
  'list': Icons.list,
  'edit': Icons.edit_outlined,
  'search': Icons.search,
  'settings': Icons.settings,
  'favorite': Icons.favorite_outline,
  'place': Icons.place_outlined,
  'warning': Icons.warning_amber,
  'help': Icons.help_outline,
  'mail': Icons.mail_outline,
  'phone': Icons.phone,
  'image': Icons.image_outlined,
  'arrow': Icons.arrow_forward,
};

List<VisualNode> _children(VisualNode node) =>
    (node['children'] as List? ?? const []).cast<VisualNode>();
double _number(VisualNode node, String key, double fallback) =>
    (node[key] as num?)?.toDouble() ?? fallback;

// Keep source indices for insertion points and full placement IDs for keys.
// Linked copies prefix the local ID with their placement path.
Iterable<int> _positions(List<VisualNode> children, Object? order) {
  final shared = children.asMap().keys;
  if (order is! List || order.isEmpty) return shared;
  final indices = <String, int>{
    for (final (index, child) in children.indexed)
      if (child['id'] case final String id) id.split('/').last: index,
  };
  return <int>{
    for (final id in order)
      if (indices[id] case final int index) index,
    ...shared,
  };
}

bool _varies(VisualNode node, String key) =>
    (node['variants'] as Map?)?.values.any(
      (v) => (v as Map).containsKey(key),
    ) ??
    false;

// A target replaces the whole axis. A lone maximum must never inherit a
// larger minimum. The explicit automatic choice removes both shared limits.
void _targetSize(VisualNode node, String axis, Object? value) {
  if (value == null) return;
  for (final side in ['min', 'max']) {
    final key = '${side}_$axis';
    final limit = value is Map ? value[side] : value;
    if (limit is int) {
      node[key] = limit;
    } else {
      node.remove(key);
    }
  }
}

// Child slots may be much narrower than a submit or refresh control. Scroll
// the owning view instead of clipping the control or mounting it twice.
double _naturalWidth(VisualNode node, {double content = 0}) {
  final pad = _number(node, 'padding', node['kind'] == 'card' ? 16 : 0);
  final minimum = switch (node['kind']) {
    'tool' || 'table' || 'form' || 'snapshot' => 280.0,
    'tabs' => 160.0,
    'spacer' => 0.0,
    _ => content,
  };
  return minimum + 2 * pad;
}

AlignmentDirectional _alignment(VisualNode node) => switch (node['align']) {
  'center' => AlignmentDirectional.center,
  'end' => AlignmentDirectional.bottomEnd,
  _ => AlignmentDirectional.topStart,
};

/// Keep authored heading levels consistent in the app and studio canvas.
class HugHeading extends StatelessWidget {
  const HugHeading(
    this.text, {
    super.key,
    required this.level,
    this.initialFocus = false,
  }) : assert(level >= 1 && level <= 6);

  final String text;
  final int level;
  final bool initialFocus;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final style = switch (level) {
      2 => theme.headlineSmall,
      3 => theme.titleLarge,
      4 => theme.titleMedium,
      5 => theme.titleSmall,
      6 => theme.labelMedium,
      _ => theme.headlineMedium,
    };
    final title = Text(
      text,
      // The site's heading family also applies to the smaller titles.
      style: style?.copyWith(fontFamily: theme.headlineMedium?.fontFamily),
    );
    return Semantics(
      container: true,
      header: true,
      headingLevel: level,
      // Keep focus inside the heading boundary. Otherwise the enclosing
      // card can inherit focus while the heading remains unfocusable.
      child: initialFocus ? _LaunchLocation(child: title) : title,
    );
  }
}

/// Render only presentation. The host supplies existing authorized controls
/// or inert stand-ins. Decoration and insertion points are editor-only.
class HugVisualBlock extends StatelessWidget {
  const HugVisualBlock({
    super.key,
    required this.node,
    required this.render,
    this.spacing,
    this.decorate,
    this.present,
    this.parkManual,
    this.gap,
    this.selected,
    this.onSelect,
  });
  final VisualNode node;
  final Widget Function(VisualNode) render;

  /// Explicit site spacing takes precedence over inherited appearance tokens.
  final double? spacing;
  final Widget Function(VisualNode, Widget)? decorate;

  /// Inert inspection wrappers preserve authored row sizing and need no IDs.
  final Widget Function(VisualNode, Widget)? present;

  /// Only the live host can park an independent form. Null keeps the tool
  /// visible, including an action in flight and the response to review.
  final Widget? Function(VisualNode)? parkManual;
  final Widget Function(VisualNode, int, bool)? gap;
  final String? selected;
  final ValueChanged<String>? onSelect;

  @override
  Widget build(BuildContext context) {
    // Resolve the whole subtree before the parent measures flex and tab labels.
    final axes = HugAppearance.targets(context);
    final parked = <Widget>[];
    var hiddenTarget = false;
    VisualNode? project(VisualNode item) {
      final rules = item['variants'];
      final values = rules is Map
          ? resolveAppearance([
              {'rules': rules},
            ], axes)
          : const <String, dynamic>{};
      if (values['visible'] == false &&
          const {
            'heading',
            'text',
            'label',
            'help',
            'spacer',
            'icon',
            'divider',
            'snapshot',
          }.contains(item['kind'])) {
        if (item['initial_path'] == true) hiddenTarget = true;
        return null;
      }
      if (values['visible'] == false &&
          item['kind'] == 'tool' &&
          item['manual_visibility'] == true) {
        if (decorate != null && item['form'] is VisualNode) return null;
        if (item['control']?['kind'] == 'form' && parkManual != null) {
          final draft = parkManual!(item);
          if (draft != null) {
            if (item['initial_path'] == true) hiddenTarget = true;
            parked.add(draft);
            return null;
          }
          item = {...item, '_keepVisible': true};
        }
      }
      // Apply only the three presentation properties to existing fields.
      // Neither the control identity nor its value changes on resize.
      if (item['kind'] == 'tool' && item['inputs'] is VisualNode) {
        final inputs = item['inputs'] as VisualNode;
        final path = item['control'] is VisualNode ? 'control' : 'form';
        final form = item[path];
        if (form is VisualNode && form['fields'] is List) {
          VisualNode restyle(VisualNode field) {
            final choices = inputs[field['name']];
            if (choices is! VisualNode) return field;
            final selected = resolveAppearance([
              {'rules': choices},
            ], axes);
            return {
              ...field,
              for (final name in ['label', 'hint', 'rows'])
                if (selected.containsKey(name)) name: selected[name],
            };
          }

          item = {
            ...item,
            path: {
              ...form,
              'fields': (form['fields'] as List)
                  .cast<VisualNode>()
                  .map(restyle)
                  .toList(),
            },
          };
        }
      }
      if (values.isEmpty && item['children'] == null) return item;
      final children = <VisualNode>[];
      final positions = <int>[];
      final source = _children(item);
      final order = _arrangements.contains(item['kind'])
          ? values['order']
          : null;
      for (final index in _positions(source, order)) {
        final rendered = project(source[index]);
        if (rendered == null) continue;
        if (gap != null) positions.add(index);
        children.add(rendered);
      }
      final projected = <String, dynamic>{
        ...item,
        if (_arrangements.contains(item['kind']) &&
            _arrangements.contains(values['layout']))
          'kind': values['layout'],
        for (final key in const [
          'text',
          'label',
          'padding',
          'gap',
          'wrap',
          'flex',
          'align',
          'icon',
        ])
          if (values.containsKey(key)) key: values[key],
        if (item['children'] != null) 'children': children,
        if (gap != null && (order != null || children.length != source.length))
          '_positions': <int>[...positions, source.length],
      };
      _targetSize(projected, 'width', values['width']);
      _targetSize(projected, 'height', values['height']);
      return projected;
    }

    final root = project(node);
    final visible = root == null
        ? const SizedBox.shrink()
        : _build(context, root);
    final contextual = node['initial_path'] == true && decorate == null;
    if (parkManual == null && !contextual) return visible;
    // Keep the visible subtree at a stable index. Hidden drafts occupy no
    // layout slot, cannot take focus and provide no semantics or tickers.
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Keep a stable first child even when a parked draft is also added
        // or removed. Replacing both ends can remount the reader between them.
        if (contextual)
          Semantics(
            liveRegion: hiddenTarget,
            child: hiddenTarget
                ? const Text('The requested item is hidden in this layout.')
                : const SizedBox.shrink(),
          ),
        visible,
        for (final draft in parked)
          Offstage(
            child: ExcludeFocus(
              child: TickerMode(enabled: false, child: draft),
            ),
          ),
      ],
    );
  }

  Widget _build(BuildContext context, VisualNode item) {
    final style = item['style'];
    if (style is Map && style.isNotEmpty) {
      return HugAppearance(
        layers: [
          <String, dynamic>{'rules': style},
        ],
        child: Builder(builder: (context) => _content(context, item)),
      );
    }
    return _content(context, item);
  }

  Widget _content(BuildContext context, VisualNode item) {
    final text = Theme.of(context).textTheme;
    final String content = item['text'] ?? item['label'] ?? '';
    final children = _children(item);
    final kind = item['kind'];
    final initialFocus =
        decorate == null &&
        (item['initial_target'] == true ||
            item['control']?['initial_target'] == true);
    Widget body;
    switch (kind) {
      case 'heading':
        body = HugHeading(
          content,
          level: item['level'] ?? 1,
          initialFocus: initialFocus,
        );
      case 'text':
        body = Text(content);
      case 'label':
        body = Text(content, style: text.labelLarge);
      case 'help':
        body = Text(
          content,
          style: text.bodySmall?.copyWith(
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
        );
      case 'icon':
        body = Icon(
          _symbols[item['icon']] ?? Icons.help_outline,
          semanticLabel: content.isEmpty ? null : content,
        );
      case 'divider':
        body = const Divider();
      case 'spacer':
        body = const SizedBox(height: 16);
      case 'row':
      case 'column':
      case 'grid':
      case 'group':
      case 'card':
        body = _flow(context, item, children);
        if ((kind == 'card' || kind == 'group') && content.isNotEmpty) {
          body = Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: _number(
              item,
              'gap',
              spacing ?? HugAppearance.spacing(context, 18),
            ),
            children: [
              Semantics(
                header: true,
                child: Text(content, style: text.titleMedium),
              ),
              body,
            ],
          );
        }
      case 'stack':
        body = children.isEmpty
            ? _empty(item)
            : Stack(
                alignment: _alignment(item),
                children: [
                  for (var i = 0; i < children.length; i++)
                    _slot(context, item, i, false),
                ],
              );
      case 'tabs':
        body = children.isEmpty
            ? _empty(item)
            : _Tabs(
                nodes: children,
                selected: selected,
                onSelect: onSelect,
                spacing: _number(
                  item,
                  'gap',
                  spacing ?? HugAppearance.spacing(context, 18),
                ),
                render: (index) => _slot(context, item, index, false),
              );
      default:
        body = render(item);
    }
    final inset = _number(item, 'padding', kind == 'card' ? 16 : 0);
    // Keep the same ancestors when crossing a breakpoint. Replacing a
    // wrapper can discard a form or mount a second reader.
    if (inset > 0 || _varies(item, 'padding')) {
      body = Padding(padding: EdgeInsets.all(inset), child: body);
    }
    if (kind == 'card') body = Card(margin: EdgeInsets.zero, child: body);
    body = _size(item, body);
    if (initialFocus && kind != 'heading') {
      body = _LaunchLocation(child: body);
      // A copy can have the same headings as its definition. Name only
      // the requested container, leaving all child controls independent.
      if (const {'column', 'row', 'grid', 'stack', 'tabs'}.contains(kind) &&
          content.isNotEmpty) {
        body = Semantics(container: true, label: content, child: body);
      }
    }
    if (decorate != null && item['id'] != null) body = decorate!(item, body);
    return present?.call(item, body) ?? body;
  }

  Widget _size(VisualNode item, Widget body) {
    final minH = _number(item, 'min_height', 0);
    final maxH = _number(item, 'max_height', double.infinity);
    final boundedHeight = maxH.isFinite || _varies(item, 'height');
    if (boundedHeight) {
      body = SingleChildScrollView(primary: false, child: body);
    }
    if (minH > 0 || boundedHeight) {
      body = ConstrainedBox(
        constraints: BoxConstraints(
          minHeight: math.min(minH, maxH),
          maxHeight: maxH,
        ),
        child: body,
      );
    }
    final maxW = _number(item, 'max_width', double.infinity);
    final minW = math.max(_naturalWidth(item), _number(item, 'min_width', 0));
    if (minW > 0 ||
        maxW.isFinite ||
        _varies(item, 'width') ||
        _varies(item, 'padding')) {
      final inner = body;
      body = LayoutBuilder(
        builder: (context, box) {
          final width = math.min(box.maxWidth, maxW);
          return Align(
            heightFactor: 1,
            alignment: _alignment(item),
            child: SizedBox(
              width: width,
              child: SingleChildScrollView(
                primary: false,
                scrollDirection: Axis.horizontal,
                child: SizedBox(width: math.max(width, minW), child: inner),
              ),
            ),
          );
        },
      );
    } else if (_varies(item, 'align') ||
        item['align'] != null && item['align'] != 'stretch') {
      body = Align(heightFactor: 1, alignment: _alignment(item), child: body);
    }
    return body;
  }

  Widget _empty(VisualNode parent) => gap == null
      ? const SizedBox.shrink()
      : SizedBox(
          height: 48,
          child: gap!(
            parent,
            (parent['_positions'] as List<int>?)?.last ?? 0,
            false,
          ),
        );

  Widget _slot(
    BuildContext context,
    VisualNode parent,
    int index,
    bool across,
  ) {
    final children = _children(parent);
    final child = _build(context, children[index]);
    if (gap == null) return child;
    final positions = parent['_positions'] as List<int>?;
    final before = positions?[index] ?? index;
    final short = const {
      'spacer',
      'help',
      'text',
      'label',
      'divider',
      'icon',
    }.contains(children[index]['kind']);
    final depth = short ? 8.0 : 14.0;
    return Stack(
      fit: StackFit.passthrough,
      children: [
        child,
        if (across)
          PositionedDirectional(
            start: 0,
            width: 16,
            top: 0,
            bottom: 0,
            child: gap!(parent, before, true),
          )
        else
          Positioned(
            top: 0,
            left: 0,
            right: 0,
            height: depth,
            child: gap!(parent, before, false),
          ),
        if (index == children.length - 1)
          Positioned(
            left: 0,
            bottom: 0,
            right: 0,
            height: depth,
            child: gap!(parent, positions?[index + 1] ?? index + 1, false),
          ),
      ],
    );
  }

  /// A single Wrap retains the same element ancestry at both breakpoints.
  /// Resizing therefore cannot recreate a form or start another table read.
  Widget _flow(
    BuildContext context,
    VisualNode parent,
    List<VisualNode> children,
  ) {
    if (children.isEmpty) return _empty(parent);
    final grid = parent['kind'] == 'grid';
    final row = parent['kind'] == 'row';
    final nowrap = row && parent['wrap'] == false;
    final gapX = _number(
      parent,
      'gap',
      spacing ?? HugAppearance.spacing(context, 20),
    );
    final gapY = _number(
      parent,
      'gap',
      spacing ?? HugAppearance.spacing(context, 18),
    );
    return LayoutBuilder(
      builder: (context, box) {
        final width = box.maxWidth;
        final across =
            (row || grid) && (nowrap || width >= 740) && children.length > 1;
        final count =
            nowrap ||
                row && (parent['visual_block'] == true || decorate != null)
            ? children.length
            : 2;
        final widths = List.filled(children.length, width);
        final starts = List.filled(children.length, true);
        var extent = width;
        bool full(VisualNode child) =>
            grid &&
            const {
              'heading',
              'text',
              'label',
              'help',
              'spacer',
              'divider',
              'group',
              'row',
              'column',
              'tabs',
              'stack',
            }.contains(child['kind']);
        if (across) {
          // Gaps can consume the entire row. Reserve three em for content
          // before padding so Wrap can start a new run (or scroll if locked).
          // A spacer still yields its flexible space before content disappears.
          final content = 3 * MediaQuery.textScalerOf(context).scale(16);
          for (var i = 0; i < children.length;) {
            if (full(children[i])) {
              i++;
              continue;
            }
            var end = i;
            double total = 0;
            while (end < children.length &&
                end < i + count &&
                !full(children[end])) {
              total += _number(children[end], 'flex', 1);
              end++;
            }
            // Preserve half-width for the last cell in a two-column grid.
            if (end == i + 1 && count == 2) total *= 2;
            final available = math.max(0.0, width - gapX * (count - 1));
            double used = 0;
            for (var j = i; j < end; j++) {
              final child = children[j];
              final min = math.max(
                _number(child, 'min_width', 0),
                math.min(
                  _naturalWidth(child, content: content),
                  _number(child, 'max_width', double.infinity),
                ),
              );
              final share = available * _number(children[j], 'flex', 1) / total;
              widths[j] = math.max(share, nowrap ? min : math.min(width, min));
              starts[j] = j == i;
              used += widths[j] + (j == i ? 0 : gapX);
            }
            if (nowrap) extent = math.max(extent, used);
            i = end;
          }
        }
        Widget content = Wrap(
          spacing: gapX,
          runSpacing: gapY,
          crossAxisAlignment: switch (parent['align']) {
            'center' => WrapCrossAlignment.center,
            'end' => WrapCrossAlignment.end,
            _ => WrapCrossAlignment.start,
          },
          children: [
            for (var i = 0; i < children.length; i++)
              SizedBox(
                key: children[i]['id'] == null
                    ? null
                    : ValueKey(children[i]['id']),
                width: widths[i],
                child: _slot(context, parent, i, !starts[i]),
              ),
          ],
        );
        // Keep this ancestor when an unwrapped row becomes a column or
        // grid. Only the effective row can extend beyond the viewport.
        if (parent['wrap'] == false || _varies(parent, 'wrap')) {
          content = SingleChildScrollView(
            primary: false,
            scrollDirection: Axis.horizontal,
            child: SizedBox(width: extent, child: content),
          );
        }
        return content;
      },
    );
  }
}

String _title(VisualNode child, int index) =>
    child['label'] ??
    child['control']?['title'] ??
    child['form']?['title'] ??
    child['text'] ??
    'Tab ${index + 1}';

bool _contains(VisualNode node, String selected) =>
    node['id'] == selected ||
    selected.startsWith('${node['id']}/') ||
    _children(node).any((child) => _contains(child, selected));

/// Instantiate a destination only after a visit. Keep drafts mounted, while
/// pausing hidden readers through the same TickerMode used by navigation.
class _Tabs extends StatefulWidget {
  const _Tabs({
    required this.nodes,
    required this.render,
    required this.selected,
    required this.onSelect,
    required this.spacing,
  });
  final List<VisualNode> nodes;
  final Widget Function(int) render;
  final String? selected;
  final ValueChanged<String>? onSelect;
  final double spacing;
  @override
  State<_Tabs> createState() => _TabsState();
}

class _TabsState extends State<_Tabs> {
  final visited = <String>{};
  String? active;
  String _id(int i) => widget.nodes[i]['id'] ?? '$i';

  @override
  Widget build(BuildContext context) {
    final nodes = widget.nodes;
    if (active == null) {
      final initial = nodes.indexWhere((node) => node['initial_path'] == true);
      if (initial >= 0) active = _id(initial);
    }
    final selected = widget.selected;
    if (selected != null) {
      final match = nodes.indexWhere((n) => _contains(n, selected));
      if (match >= 0) active = _id(match);
    }
    if (!nodes.indexed.any((pair) => _id(pair.$1) == active)) active = _id(0);
    visited.add(active!);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: widget.spacing,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 4,
          children: [
            for (final (i, child) in nodes.indexed)
              ChoiceChip(
                selected: _id(i) == active,
                label: Text(_title(child, i)),
                onSelected: (_) {
                  setState(() => active = _id(i));
                  widget.onSelect?.call(_id(i));
                },
              ),
          ],
        ),
        for (var i = 0; i < nodes.length; i++)
          if (visited.contains(_id(i)))
            Offstage(
              key: ValueKey(_id(i)),
              offstage: _id(i) != active,
              child: ExcludeFocus(
                excluding: _id(i) != active,
                child: TickerMode(
                  enabled: _id(i) == active,
                  child: widget.render(i),
                ),
              ),
            ),
      ],
    );
  }
}

/// Request focus exactly once. Rebuilds must not steal a later selection.
class _LaunchLocation extends StatefulWidget {
  const _LaunchLocation({required this.child});
  final Widget child;
  @override
  State<_LaunchLocation> createState() => _LaunchLocationState();
}

class _LaunchLocationState extends State<_LaunchLocation> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) Scrollable.ensureVisible(context, alignment: 0.1);
    });
  }

  @override
  Widget build(BuildContext context) => Focus(
    autofocus: true,
    skipTraversal: true,
    child: Builder(
      builder: (context) => DecoratedBox(
        position: DecorationPosition.foreground,
        decoration: BoxDecoration(
          border: Focus.of(context).hasPrimaryFocus
              ? Border.all(
                  color: Theme.of(context).colorScheme.primary,
                  width: 2,
                  strokeAlign: BorderSide.strokeAlignOutside,
                )
              : null,
        ),
        child: widget.child,
      ),
    ),
  );
}
