part of 'visual_preview.dart';

/// Synthetic, bounded lines. No defaults, URLs, asset bytes or live values.
typedef _Line = ({String text, String? address, bool heading});

List<_Line> _terminalLines(VisualPreview canvas) {
  final lines = <_Line>[];
  void add(String text, {String? address, bool heading = false}) {
    lines.add((
      text: text.replaceAll(RegExp(r'[\x00-\x1f\x7f-\x9f]'), ' '),
      address: address,
      heading: heading,
    ));
  }

  final links = canvas.pageSite?['navigation'] as List? ?? [];
  if (links.isNotEmpty)
    add(
      [for (final (i, link) in links.indexed) '${i + 1} ${link[0]}'].join('  '),
      heading: true,
    );
  void visit(Data node) {
    final path = node['_path'] as List<int>?;
    final String? id = path == null ? node['id'] : [0, ...path].join('.');
    final kind = node['kind'];
    final Data? form = kind == 'form' ? node : node['form'];
    final Data? result = kind == 'table' ? node : node['result'];
    String? prop(String key) => node['properties']?[key]?['value'] as String?;
    if (form != null) {
      final String title =
          form['title'] ?? defaultCaption(node['target'] ?? 'Form');
      add(title, heading: true, address: id);
      for (final item in form['preview_inputs'] ?? form['fields'] ?? []) {
        if (item is! Data) continue;
        final name = item['name'];
        final label = item['label'] ?? defaultFieldLabel(name);
        add(
          '$label${item['required'] == true ? ' *' : ''}  [ … ]',
          address: path == null ? '$id/$name' : '$id/field/$name',
        );
      }
      if (prop('destructive') == 'true')
        add('! Destructive · confirmation required');
      add(
        '[ ${prop('button') ?? form['button'] ?? title} ]',
        address: path == null ? id : '$id/action',
      );
    }
    if (result != null) {
      final List columns = result['columns'] ?? result['fields'] ?? [];
      add(
        defaultCaption(prop('key') ?? node['target'] ?? 'Results'),
        heading: true,
        address: id,
      );
      for (final field in columns.whereType<String>()) {
        add('${defaultCaption(field)} · Example 1', address: id);
      }
      add('[ Refresh ]', address: id);
    }
    if (form == null && result == null) {
      final preview = kind == 'opaque' ? prop('preview_kind') ?? kind : kind;
      switch (preview) {
        case 'display':
          add("${prop('key')} reads after ${prop('refresh_on')}", address: id);
        case 'button':
          add('[ Button ]', address: id);
        case 'clock':
          add('12:34:56', address: id);
        case 'custom':
          add('Custom control · fallback only', address: id);
        case 'grid':
          add('Grid · reading order', heading: true, address: id);
        case 'heading':
        case 'text':
          add(node['text'] ?? 'Text', address: id, heading: kind == 'heading');
        case 'image':
          add('Image · ${prop('alt') ?? 'Not loaded'}', address: id);
        case 'link':
          add('[ ${prop('label') ?? 'Link'} ]', address: id);
        case 'spacer':
        case 'divider':
          add('────', address: id);
        case 'actor_text':
        case 'opaque':
          add('Dynamic content · hidden');
        case 'row':
        case 'column':
          break;
        default:
          add(node['label'] ?? 'Unsupported component', address: id);
      }
    }
    for (final child in node['children'] ?? []) visit(child);
  }

  if (canvas.terminalRoot case final root?) {
    visit(root);
  } else {
    for (final block in VisualGroups(canvas.blocks).display()) visit(block);
  }
  if (lines.isEmpty) add('Empty page');
  return lines;
}

class _TerminalPreview extends StatefulWidget {
  const _TerminalPreview({
    required this.canvas,
    required this.renderer,
    required this.expand,
    required this.label,
  });
  final VisualPreview canvas;
  final Widget renderer;
  final VoidCallback? expand;
  final String label;
  @override
  State<_TerminalPreview> createState() => _TerminalState();
}

class _TerminalState extends State<_TerminalPreview> {
  int columns = 80, rows = 24, cursor = 0;
  final focus = FocusNode();
  @override
  void dispose() {
    focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final canvas = widget.canvas;
    final lines = _terminalLines(canvas);
    final index = cursor.clamp(0, lines.length - 1);
    final start = (index - rows + 3).clamp(0, lines.length - 1);
    final axes = {'terminal', 'linux', columns < 60 ? 'narrow' : 'wide'};
    final trace = traceSources(canvas.layers, axes);
    final token = trace['accent']?.current.value;
    // Match the Linux curses renderer's xterm cube, including ties.
    final seed = token is String && token.startsWith('#')
        ? int.tryParse(token.substring(1), radix: 16)
        : null;
    final rgb = seed ?? 0x16599b;
    final r = rgb >> 16, g = (rgb >> 8) & 255, b = rgb & 255;
    const cube = [0, 95, 135, 175, 215, 255];
    int nearest(int value) => cube.indexOf(
      cube.reduce((a, b) => (a - value).abs() <= (b - value).abs() ? a : b),
    );
    final red = nearest(r), green = nearest(g), blue = nearest(b);
    final palette = 16 + 36 * red + 6 * green + blue;
    final accent = Color.fromARGB(255, cube[red], cube[green], cube[blue]);
    final ink = 299 * r + 587 * g + 114 * b > 140000
        ? Colors.black
        : Colors.white;
    final emphasis = trace['emphasis']?.current.value;
    // Keep marks attached to the previous cell. Conservatively reserve two
    // cells for CJK and emoji, even when the preview font is proportional.
    String fitCells(String text) {
      var left = columns - 4;
      final result = StringBuffer();
      for (final c in text.runes) {
        left -= c >= 0x300 && c <= 0x36f
            ? 0
            : (c >= 0x2e80 && c <= 0x9fff) ||
                  (c >= 0xac00 && c <= 0xd7a3) ||
                  (c >= 0x1f300 && c <= 0x1faff)
            ? 2
            : 1;
        if (left < 0) break;
        result.writeCharCode(c);
      }
      return result.toString();
    }

    final clipped = lines
        .where((line) => fitCells(line.text) != line.text)
        .length;
    void move(int i) => setState(() => cursor = i.clamp(0, lines.length - 1));
    void select(int i) {
      focus.requestFocus();
      move(i);
      final address = lines[i].address;
      if (address != null) (canvas.terminalSelect ?? canvas.onSelect)(address);
    }

    Widget line(String text, {bool header = false, int? i}) {
      final selected = i == index;
      final display = fitCells(text);
      return Semantics(
        button: i != null,
        selected: selected,
        label: text,
        onTap: i == null ? null : () => select(i),
        excludeSemantics: true,
        child: GestureDetector(
          onTap: i == null ? null : () => select(i),
          child: Container(
            height: 20,
            width: columns * 10,
            color: selected || header ? accent : null,
            child: Text(
              '${selected ? " ▸ " : "   "}$display',
              maxLines: 1,
              softWrap: false,
              style: TextStyle(
                fontFamily: 'monospace',
                fontSize: 16,
                height: 1.2,
                fontWeight:
                    (header || selected
                        ? emphasis != 'normal'
                        : emphasis == 'bold')
                    ? FontWeight.bold
                    : FontWeight.normal,
                color: selected || header ? ink : Colors.white,
              ),
            ),
          ),
        ),
      );
    }

    return Column(
      children: [
        Row(
          children: [
            widget.renderer,
            for (final size in [(80, 24), (40, 16)])
              TextButton(
                onPressed: () => setState(() {
                  columns = size.$1;
                  rows = size.$2;
                }),
                child: Text('${size.$1}×${size.$2}'),
              ),
            if (widget.expand != null)
              IconButton(
                tooltip: 'Expand ${widget.label}',
                icon: const Icon(Icons.zoom_in),
                onPressed: widget.expand,
              ),
          ],
        ),
        Row(
          children: [
            Text('$columns × $rows'),
            Expanded(
              child: Slider(
                min: 32,
                max: 120,
                divisions: 88,
                value: columns.toDouble(),
                semanticFormatterCallback: (v) => '${v.round()} columns',
                onChanged: (v) => setState(() => columns = v.round()),
              ),
            ),
            IconButton(
              tooltip: 'Terminal style sources',
              icon: const Icon(Icons.info_outline),
              onPressed: () => showDialog<void>(
                context: context,
                builder: (context) => AlertDialog(
                  title: const Text('Terminal style sources'),
                  content: Text(
                    [
                      'Linux · 256 colors · Palette $palette',
                      for (final key in ['accent', 'emphasis'])
                        if (trace[key] case final t?)
                          '$key · ${t.current.value} · ${t.current.owner} · ${t.current.rule}'
                        else
                          '$key · Default',
                      'Rows stack vertically. Images use descriptions. Fonts, spacing and colors depend on the terminal.',
                    ].join('\n'),
                  ),
                  actions: [
                    TextButton(
                      onPressed: () => Navigator.pop(context),
                      child: const Text('Close'),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
        Expanded(
          child: Focus(
            focusNode: focus,
            onKeyEvent: (_, e) {
              if (e is KeyUpEvent) return KeyEventResult.ignored;
              final k = e.logicalKey;
              if (k == LogicalKeyboardKey.arrowDown) {
                move(index + 1);
              } else if (k == LogicalKeyboardKey.arrowUp) {
                move(index - 1);
              } else if (k == LogicalKeyboardKey.enter) {
                select(index);
              } else {
                return KeyEventResult.ignored;
              }
              return KeyEventResult.handled;
            },
            child: Listener(
              onPointerSignal: (e) {
                if (e is PointerScrollEvent)
                  move(index + e.scrollDelta.dy.sign.toInt());
              },
              child: FittedBox(
                fit: BoxFit.contain,
                alignment: Alignment.topCenter,
                child: ColoredBox(
                  color: const Color(0xff111822),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      line('hug   /   Terminal preview', header: true),
                      for (int i = start; i < start + rows - 2; i++)
                        if (i < lines.length)
                          line(lines[i].text, i: i, header: lines[i].heading)
                        else
                          const SizedBox(height: 20),
                      line('↑↓ Move   Enter Inspect', header: true),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
        Text(
          'Simulated · Line ${index + 1} of ${lines.length} · $clipped clipped · No actions run',
        ),
      ],
    );
  }
}
