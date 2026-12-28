part of 'explorer.dart';

// A floating Material label is a single line. Give enlarged labels their own
// space and keep their accessible name attached to the editable field.
Widget _catalogSearch(
  BuildContext context, {
  required String label,
  required bool autofocus,
  required ValueChanged<String> onChanged,
  FocusNode? focusNode,
  TextEditingController? controller,
  Widget? suffixIcon,
  ValueChanged<String>? onSubmitted,
}) {
  final separate = MediaQuery.textScalerOf(context).scale(16) > 20;
  return Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (separate)
        ExcludeSemantics(
          child: Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(label, style: Theme.of(context).textTheme.labelLarge),
          ),
        ),
      Semantics(
        label: separate ? label : null,
        child: TextField(
          autofocus: autofocus,
          focusNode: focusNode,
          controller: controller,
          decoration: InputDecoration(
            labelText: separate ? null : label,
            prefixIcon: const Icon(Icons.search),
            suffixIcon: suffixIcon,
          ),
          onChanged: onChanged,
          onSubmitted: onSubmitted,
        ),
      ),
    ],
  );
}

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
    insetPadding: const EdgeInsets.all(12),
    semanticLabel: 'Switch libraries',
    content: SizedBox(
      width: 480,
      height: 440,
      child: CustomScrollView(
        slivers: [
          SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Semantics(
                  headingLevel: 2,
                  child: Text(
                    'Switch libraries',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                ListTile(
                  leading: const Icon(Icons.local_library_outlined),
                  title: const Text('Python standard library'),
                  onTap: () => Navigator.pop(context, 'stdlib'),
                ),
                _catalogSearch(
                  context,
                  label: 'Search installed packages',
                  autofocus: true,
                  onChanged: (s) =>
                      setState(() => query = s.trim().toLowerCase()),
                ),
              ],
            ),
          ),
          FutureBuilder<ExplorerData>(
            future: widget.load,
            builder: (context, snapshot) {
              if (!snapshot.hasData) {
                return const SliverToBoxAdapter(
                  child: Center(child: CircularProgressIndicator()),
                );
              }
              final data = snapshot.data!;
              if (data['error'] case String error) {
                return SliverToBoxAdapter(child: Text(error));
              }
              final matches = [
                for (final item in data['packages'])
                  for (final root in item['roots'])
                    if ("${item['name']} $root".toLowerCase().contains(query))
                      (item['name'] as String, root as String),
              ];
              if (matches.isEmpty) {
                return const SliverToBoxAdapter(
                  child: Center(child: Text('No matching import names.')),
                );
              }
              return SliverList.builder(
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
