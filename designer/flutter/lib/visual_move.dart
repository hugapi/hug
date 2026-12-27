part of 'explorer.dart';

typedef _LayerGap = ({String? parent, int gap});

/// Gaps count visible siblings. The model moves the complete subtree including
/// excluded placements, using the same gap as the pointer drop target.
Future<_LayerGap?> _pickLayerGap(
  BuildContext context,
  VisualDesign model,
  String key,
  String Function(Data) label,
) {
  final tree = model.preview;
  final all = model.complete;
  final selected = VisualDesign.flatten(tree).firstWhere((b) => b['id'] == key);
  final destinations = <String, List<Data>>{'': tree};
  final names = <String, String>{'': 'Top level'};
  String? origin;
  String name(Data item) {
    final title = label(item).replaceAll(RegExp(r'\s+'), ' ').trim();
    return title.characters.length <= 56
        ? title
        : '${title.characters.take(55)}…';
  }

  void visit(List<Data> siblings, String parent) {
    for (final (i, b) in siblings.indexed) {
      final String id = b['id'];
      if (id == key) {
        origin = parent;
        continue;
      }
      if (!VisualDesign.containers.contains(b['kind'])) continue;
      names[id] =
          '${parent.isEmpty ? "" : "${names[parent]} / "}${i + 1}. ${name(b)}';
      final kids = VisualDesign.children(b);
      if (VisualDesign.canPlace(all, key, id)) destinations[id] = kids;
      // A tab itself can be unsuitable even though its column is allowed.
      visit(kids, id);
    }
  }

  visit(tree, '');
  final from = origin;
  if (from == null || !destinations.containsKey(from)) return Future.value();
  final index = destinations[from]!.indexWhere((b) => b['id'] == key);
  String destination = from;
  int position = index;
  return showDialog<_LayerGap>(
    context: context,
    builder: (context) => StatefulBuilder(
      builder: (context, change) {
        final peers = destinations[destination]!
            .where((b) => b['id'] != key)
            .toList();
        return AlertDialog(
          scrollable: true,
          title: const Text('Move layer'),
          content: SizedBox(
            width: 520,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              spacing: 14,
              children: [
                Text(
                  '${name(selected)} · ${names[from]} · position ${index + 1}',
                ),
                DropdownButtonFormField<String>(
                  isExpanded: true,
                  initialValue: destination,
                  decoration: const InputDecoration(labelText: 'Destination'),
                  items: [
                    for (final id in destinations.keys)
                      DropdownMenuItem(
                        value: id,
                        child: Text(
                          names[id]!,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                  onChanged: (id) {
                    if (id != null)
                      change(() {
                        destination = id;
                        position = from == id
                            ? index
                            : destinations[id]!.length;
                      });
                  },
                ),
                if (destination.isNotEmpty) Text(names[destination]!),
                DropdownButtonFormField<int>(
                  key: ValueKey(destination),
                  isExpanded: true,
                  initialValue: position,
                  decoration: const InputDecoration(labelText: 'Position'),
                  items: [
                    for (final (i, b) in peers.indexed)
                      DropdownMenuItem(
                        value: i,
                        child: Text(
                          '${i + 1}. Before ${name(b)}',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    DropdownMenuItem(
                      value: peers.length,
                      child: Text('${peers.length + 1}. At end'),
                    ),
                  ],
                  onChanged: (n) {
                    if (n != null) change(() => position = n);
                  },
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: from == destination && position == index
                  ? null
                  : () => Navigator.pop(context, (
                      parent: destination.isEmpty ? null : destination,
                      gap: from == destination && position > index
                          ? position + 1
                          : position,
                    )),
              child: const Text('Move here'),
            ),
          ],
        );
      },
    ),
  );
}
