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
  String query = '';
  late int selected;
  final visited = <int>{};

  @override
  void initState() {
    super.initState();
    final requested = widget.tools.indexWhere((t) => t['initial_path'] == true);
    selected = requested < 0 ? 0 : requested;
    visited.add(selected);
  }

  late final index = [
    for (final t in widget.tools)
      [
        t['id'],
        t['title'],
        t['group'],
        t['description'],
        for (final field in t['fields'] ?? const []) field['label'],
        ...?t['columns'] as List?,
      ].whereType<String>().join(' ').toLowerCase(),
  ];

  Widget chooser() {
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
                      selected: i == selected,
                      selectedTileColor: Theme.of(context)
                          .colorScheme
                          .secondaryContainer,
                      onTap: () => setState(() {
                        selected = i;
                        visited.add(i);
                      }),
                    );
                  },
                ),
        ),
      ],
    );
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
            child: chooser(),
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
