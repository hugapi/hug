import 'package:material_ui/material_ui.dart';

typedef Tool = Map<String, dynamic>;

/// Only build tools as people visit them. Filtering the index must not
/// discard a draft, move focus into a hidden field or trigger submission.
class ToolBrowser extends StatefulWidget {
  const ToolBrowser({super.key, required this.tools, required this.render});
  final List<Tool> tools;
  final Widget Function(Tool, double) render;
  @override
  State<ToolBrowser> createState() => _BrowserState();
}

class _BrowserState extends State<ToolBrowser> {
  late int selected;
  final visited = <int>{};

  @override
  void initState() {
    super.initState();
    final requested = widget.tools.indexWhere((t) => t['initial_path'] == true);
    selected = requested < 0 ? 0 : requested;
    visited.add(selected);
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final wide = box.maxWidth >= 760;
      // Keep the same element ancestry through changes of direction.
      return Flex(
        direction: wide ? Axis.horizontal : Axis.vertical,
        children: [
          SizedBox(
            width: wide ? 280 : null,
            height: wide ? null : box.maxHeight * .36,
            child: HugToolChooser(
              tools: widget.tools,
              selected: selected,
              onSelect: (i) => setState(() {
                selected = i;
                visited.add(i);
              }),
            ),
          ),
          Expanded(
            child: LayoutBuilder(
              builder: (context, pane) => Stack(
                fit: StackFit.expand,
                children: [
                  for (final i in visited)
                    Offstage(
                      key: ValueKey(widget.tools[i]['id']),
                      offstage: i != selected,
                      child: ExcludeFocus(
                        excluding: i != selected,
                        child: TickerMode(
                          enabled: i == selected,
                          child: SingleChildScrollView(
                            key: PageStorageKey(widget.tools[i]['id']),
                            primary: false,
                            padding: const EdgeInsets.all(16),
                            child: Center(
                              child: ConstrainedBox(
                                constraints: const BoxConstraints(
                                  maxWidth: 640,
                                ),
                                child: widget.render(
                                  widget.tools[i],
                                  pane.maxWidth - 32,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      );
    },
  );
}

/// Search visible destinations only. The caller owns selection and any
/// live state. A preview can therefore select a layer without opening a tool.
class HugToolChooser extends StatefulWidget {
  const HugToolChooser({
    super.key,
    required this.tools,
    required this.selected,
    required this.onSelect,
  });
  final List<Tool> tools;
  final int selected;
  final ValueChanged<int> onSelect;
  @override
  State<HugToolChooser> createState() => _ChooserState();
}

class _ChooserState extends State<HugToolChooser> {
  String query = '';
  late List<String> index = _index();

  @override
  void didUpdateWidget(HugToolChooser oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(widget.tools, oldWidget.tools)) index = _index();
  }

  // A composed destination wraps each approved tool in a control node.
  // Index their captions too, without walking values, defaults or rows.
  Iterable<String> _captions(Tool node) sync* {
    final group = node['group'];
    if (group is String) yield group;
    for (final field in node['fields'] ?? const []) {
      final label = field['label'];
      if (label is String) yield label;
    }
    for (final column in node['columns'] ?? const []) {
      if (column is String) yield column;
    }
    final control = node['control'];
    if (control is Tool) yield* _captions(control);
    for (final child in node['children'] ?? const []) {
      if (child is Tool) yield* _captions(child);
    }
  }

  List<String> _index() => [
    for (final t in widget.tools)
      [
        t['id'],
        t['title'],
        t['description'],
        ..._captions(t),
      ].whereType<String>().join(' ').toLowerCase(),
  ];

  @override
  Widget build(BuildContext context) {
    final matches = [
      for (int i = 0; i < index.length; i++)
        if (index[i].contains(query)) i,
    ];
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(8),
          child: TextField(
            decoration: const InputDecoration(
              labelText: 'Search tools',
              prefixIcon: Icon(Icons.search),
            ),
            onChanged: (q) => setState(() => query = q.trim().toLowerCase()),
          ),
        ),
        Expanded(
          child: matches.isEmpty
              ? const Center(child: Text('No matching tools'))
              : ListView.builder(
                  itemCount: matches.length,
                  itemBuilder: (context, position) {
                    final i = matches[position];
                    final tool = widget.tools[i];
                    return ListTile(
                      title: Text(tool['title']),
                      subtitle: Text(
                        [
                          tool['group'],
                          tool['id'],
                        ].whereType<String>().join(' / '),
                      ),
                      selected: i == widget.selected,
                      selectedTileColor: Theme.of(context)
                          .colorScheme
                          .secondaryContainer,
                      onTap: () => widget.onSelect(i),
                    );
                  },
                ),
        ),
      ],
    );
  }
}
