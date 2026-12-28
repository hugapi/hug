import 'package:flutter/foundation.dart' show setEquals;
import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:material_ui/material_ui.dart';

import 'appearance.dart';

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
    this.initialQuery = '',
    this.onQueryChanged,
  });
  final List<Tool> tools;
  final int selected;
  final ValueChanged<int> onSelect;

  /// An editor can retain a filter when a comparison pane is temporarily closed.
  final String initialQuery;
  final ValueChanged<String>? onQueryChanged;
  @override
  State<HugToolChooser> createState() => _ChooserState();
}

class _ChooserState extends State<HugToolChooser> {
  late final search = TextEditingController(text: widget.initialQuery);
  final focus = FocusNode();

  @override
  void dispose() {
    search.dispose();
    focus.dispose();
    super.dispose();
  }

  void clear() {
    search.clear();
    widget.onQueryChanged?.call('');
    focus.requestFocus();
    setState(() {});
  }

  Set<String> axes = const {};
  late List<String> index;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final next = HugAppearance.targets(context);
    if (setEquals(next, axes)) return;
    axes = next;
    index = _index();
  }

  @override
  void didUpdateWidget(HugToolChooser oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(widget.tools, oldWidget.tools)) index = _index();
  }

  // A wrapper copies the first control's base labels. Descend to the
  // actual placements so target overrides replace those labels.
  Iterable<String> _captions(Tool node) sync* {
    final children = node['children'];
    if (children is List) {
      for (final child in children.whereType<Tool>()) {
        yield* _captions(child);
      }
      return;
    }
    final control = node['control'] as Tool? ?? node;
    final group = control['group'];
    if (group is String) yield group;
    for (final field in control['fields'] ?? const []) {
      final rules = node['inputs']?[field['name']];
      final label = rules == null
          ? null
          : resolveAppearance([
              {'rules': rules},
            ], axes)['label'];
      final caption = label ?? field['label'];
      if (caption is String) yield caption;
    }
    final columns = control['columns'];
    if (columns is! List) return;
    final view = control['presentation'] as Tool?;
    if (view == null) {
      yield* columns.whereType<String>();
      return;
    }
    final props = resolveAppearance([
      {
        'rules': {
          for (final key in ['shared', 'narrow', 'wide'])
            if (view[key] != null) key: view[key],
          ...?view['targets'] as Tool?,
        },
      },
    ], axes);
    final names = control['field_names'] as List? ?? columns;
    final visible = switch (props['kind']) {
      'chart' => [props['title'], props['metric']],
      'summary' => [props['metric']],
      _ => props['fields'] as List? ?? names,
    };
    for (final name in visible) {
      final i = names.indexOf(name);
      if (i >= 0 && i < columns.length && columns[i] is String) {
        yield columns[i];
      }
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
    final query = search.text.trim().toLowerCase();
    final matches = [
      for (int i = 0; i < index.length; i++)
        if (index[i].contains(query)) i,
    ];
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(8),
          child: CallbackShortcuts(
            bindings: {
              if (search.text.isNotEmpty && search.value.composing.isCollapsed)
                const SingleActivator(LogicalKeyboardKey.escape): clear,
            },
            child: TextField(
              controller: search,
              focusNode: focus,
              textInputAction: TextInputAction.search,
              decoration: InputDecoration(
                labelText: 'Search tools',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: search.text.isEmpty
                    ? null
                    : Tooltip(
                        message: 'Clear tool search (Esc)',
                        excludeFromSemantics: true,
                        child: IconButton(
                          icon: const Icon(
                            Icons.clear,
                            semanticLabel: 'Clear tool search',
                          ),
                          onPressed: clear,
                        ),
                      ),
              ),
              onChanged: (query) {
                widget.onQueryChanged?.call(query);
                setState(() {});
              },
              onSubmitted: (text) {
                final term = text.trim().toLowerCase();
                if (term.isEmpty) return;
                final first = index.indexWhere((entry) => entry.contains(term));
                if (first >= 0 &&
                    !index
                        .skip(first + 1)
                        .any((entry) => entry.contains(term))) {
                  widget.onSelect(first);
                } else {
                  focus.requestFocus();
                }
              },
            ),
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
