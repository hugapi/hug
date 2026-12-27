part of 'visual_preview.dart';

// Snapshot only the selected pane after layout. A scrollable belongs to its
// closest placement. Ignore the host's zoom, the page and inactive tabs.
class _Measurement {
  _Measurement(this.node, this.depth, this.size);
  final Data node;
  final int depth;
  final Size size;
  double horizontal = 0, vertical = 0;

  // The outer Align fills the parent even when the inner box is narrower.
  static Size viewport(Data? node, Size slot) => Size(
    math.min(
      slot.width,
      (node?['max_width'] as num?)?.toDouble() ?? slot.width,
    ),
    slot.height,
  );

  static List<_Measurement> collect(BuildContext context) {
    final items = <_Measurement>[];
    void visit(Element element, _Measurement? parent) {
      final widget = element.widget;
      if (widget is Offstage && widget.offstage) return;
      var current = parent;
      if (widget is _Select && widget.placement != null) {
        final box = element.findRenderObject();
        if (box is! RenderBox || !box.attached || !box.hasSize) return;
        current = _Measurement(
          widget.placement!,
          (parent?.depth ?? -1) + 1,
          viewport(widget.placement, box.size),
        );
        items.add(current);
      } else if (current != null &&
          element is StatefulElement &&
          element.state is ScrollableState) {
        final position = (element.state as ScrollableState).position;
        if (position.hasContentDimensions) {
          final extent = position.maxScrollExtent - position.minScrollExtent;
          if (extent.isFinite && extent > .5) {
            if (position.axis == Axis.horizontal) {
              current.horizontal = math.max(current.horizontal, extent);
            } else {
              current.vertical = math.max(current.vertical, extent);
            }
          }
        }
      }
      element.visitChildren((child) => visit(child, current));
    }

    context.visitChildElements((child) => visit(child, null));
    return items;
  }

  String get title {
    final text = _label(node).replaceAll(RegExp(r'\s+'), ' ').trim();
    // Long full paragraphs can suppress the combined accessible name
    // (including all dimensions) in a browser accessibility tree.
    final lead = text.characters.take(48).toString();
    return lead == text ? text : '$lead…';
  }

  bool get scrolls => horizontal > 0 || vertical > 0;

  String get details => [
    '${node['kind']} · ${node['id']}',
    '${size.width.round()} × ${size.height.round()} px',
    if (horizontal > 0) 'Horizontal overflow ${horizontal.ceil()} px',
    if (vertical > 0) 'Vertical overflow ${vertical.ceil()} px',
  ].join(' · ');
}

Future<void> _inspectLayout(BuildContext context, _Pane pane) async {
  final items = _Measurement.collect(context);
  final preview = context.findAncestorStateOfType<VisualPreviewState>()!;
  final selected = pane.canvas.selected?.split('/').first;
  final count = items.where((item) => item.scrolls).length;
  final id = await showDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text('Reading order & overflow'),
      content: SizedBox(
        width: 520,
        height: 460,
        child: ListView(
          children: [
            Text(
              '${pane.options.device.title} · ${pane.options.device.dimensions} · ${pane.options.scene.title}',
            ),
            Text(
              items.isEmpty
                  ? 'No visible layers in this preview.'
                  : count == 0
                  ? 'No internal scrolling detected.'
                  : count == 1
                  ? '1 layer scrolls internally.'
                  : '$count layers scroll internally.',
            ),
            const SizedBox(height: 8),
            const Text(
              'Visible layers in layout order. Sizes use logical pixels before zoom. Overflow shows the longest scroll inside each layer. Select a layer to inspect it.',
            ),
            const Divider(),
            for (final (index, item) in items.indexed)
              ListTile(
                contentPadding: EdgeInsetsDirectional.only(
                  start: 8 + 12.0 * math.min(item.depth, 4),
                ),
                selected: selected == item.node['id'],
                title: Text(
                  '${index + 1}. ${item.title}',
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                subtitle: Text(item.details),
                trailing: item.scrolls ? const Icon(Icons.swap_calls) : null,
                onTap: () => Navigator.pop(context, item.node['id']),
              ),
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
  if (id == null || !context.mounted || !preview.mounted) return;
  preview._active = pane.index;
  preview.widget.onSelect(id);
}
