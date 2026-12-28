part of 'explorer.dart';

class _CatalogPicker extends StatefulWidget {
  const _CatalogPicker({required this.load});
  final Future<ExplorerData> load;
  @override
  State<_CatalogPicker> createState() => _CatalogPickerState();
}

class _CatalogPickerState extends State<_CatalogPicker> {
  String query = '';
  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Switch libraries'),
    content: SizedBox(
      width: 480,
      height: 440,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ListTile(
            leading: const Icon(Icons.local_library_outlined),
            title: const Text('Python standard library'),
            onTap: () => Navigator.pop(context, 'stdlib'),
          ),
          TextField(
            autofocus: true,
            decoration: const InputDecoration(
              labelText: 'Search installed packages',
              prefixIcon: Icon(Icons.search),
            ),
            onChanged: (s) => setState(() => query = s.trim().toLowerCase()),
          ),
          Expanded(
            child: FutureBuilder<ExplorerData>(
              future: widget.load,
              builder: (context, snapshot) {
                if (!snapshot.hasData) {
                  return const Center(child: CircularProgressIndicator());
                }
                final data = snapshot.data!;
                if (data['error'] case String error) return Text(error);
                final matches = [
                  for (final item in data['packages'])
                    for (final root in item['roots'])
                      if ("${item['name']} $root".toLowerCase().contains(query))
                        (item['name'] as String, root as String),
                ];
                if (matches.isEmpty) {
                  return const Center(child: Text('No matching import names.'));
                }
                return ListView.builder(
                  itemCount: matches.length,
                  itemBuilder: (context, index) {
                    final (package, root) = matches[index];
                    return ListTile(
                      title: Text(package),
                      subtitle: Text('import $root'),
                      onTap: () => Navigator.pop(context, root),
                    );
                  },
                );
              },
            ),
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Cancel'),
      ),
    ],
  );
}
