part of 'explorer.dart';

/// A Python file and a presentation change have independent reviews.
Future<String?> _pickBinding(
  BuildContext context,
  List<String> choices, {
  Data? signature,
  required String layout,
}) async {
  String query = '';
  return showDialog<String>(
    context: context,
    builder: (context) => StatefulBuilder(
      builder: (context, change) {
        final filtered = choices
            .where((key) => key.toLowerCase().contains(query))
            .toList();
        return AlertDialog(
          title: const Text('Bind Python'),
          scrollable: true,
          content: SizedBox(
            width: 500,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 12,
              children: [
                if (signature != null)
                  Text(
                    'Replace the unbound form with a matching function, or create ${signature['name']} from your inputs. Python decides the final controls and defaults.',
                  )
                else
                  const Text(
                    'Place your sketch before the selected module’s tools. Visibility, access and behavior stay in place. Review the layout before saving.',
                  ),
                if (layout != 'inherit')
                  Text(
                    'Your layout choice (${_layouts[layout]}) will apply to the whole module after review. Choose Inherited on the canvas to keep the existing layout.',
                  ),
                if (choices.isEmpty)
                  const Text(
                    'Create a function or add ordinary Python in your editor. After implementing it, choose Bind Python again. Registered pages use the page editor.',
                  )
                else ...[
                  TextField(
                    autofocus: true,
                    decoration: const InputDecoration(
                      labelText: 'Search by file or function',
                    ),
                    onChanged: (v) =>
                        change(() => query = v.toLowerCase().trim()),
                  ),
                  if (filtered.isEmpty)
                    const Text('No matching function.')
                  else
                    SizedBox(
                      height: 240,
                      child: ListView.builder(
                        itemCount: filtered.length,
                        itemBuilder: (_, i) => ListTile(
                          title: Text(filtered[i]),
                          onTap: () => Navigator.pop(context, filtered[i]),
                        ),
                      ),
                    ),
                ],
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton.icon(
              onPressed: () => Navigator.pop(context, ''),
              icon: const Icon(Icons.add),
              label: const Text('New function'),
            ),
          ],
        );
      },
    ),
  );
}
