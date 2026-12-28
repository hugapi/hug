part of 'explorer.dart';

class _PickerChoices {
  _PickerChoices(this.original);
  final Data original;
  late final available = _strings(original['available']).toSet();
  late final inherited = _strings(original['inherited_exclusions']).toSet();
  late final initiallyCurated = original['included_modules'] != null;
  late final originalPaths = _strings(
    original[initiallyCurated ? 'included_modules' : 'excluded_modules'],
  ).toSet();
  late bool curated = initiallyCurated;
  late Set<String> paths = {...originalPaths};
  String query = '';
  int limit = 12;

  Data? change(bool reset) {
    final fixed = !reset && curated;
    final names = reset ? <String>{} : paths;
    if (fixed == initiallyCurated &&
        names.length == originalPaths.length &&
        names.containsAll(originalPaths))
      return null;
    return {
      'included_modules': fixed ? names.toList() : null,
      'excluded_modules': fixed ? <String>[] : names.toList(),
    };
  }

  Widget panel(StateSetter update) {
    final visible = available
        .where(
          (path) =>
              !inherited.contains(path) && paths.contains(path) == curated,
        )
        .toSet();
    final entries = {
      ...available,
      ...paths,
    }.where((path) => path.toLowerCase().contains(query)).toList()..sort();
    return ExpansionTile(
      maintainState: true,
      tilePadding: EdgeInsets.zero,
      title: const Text('Modules in this interface'),
      subtitle: Text(
        '${visible.length} of ${available.length} · ${curated ? "Curated" : "Automatic"}',
      ),
      children: [
        const Text(
          'These choices affect the running app’s module picker and search. You can still open a file directly. Access rules stay the same.',
        ),
        SwitchListTile(
          title: const Text('Only selected modules'),
          subtitle: Text(
            curated
                ? 'New modules stay out until you select them.'
                : 'New modules join automatically unless excluded elsewhere.',
          ),
          value: curated,
          onChanged: (value) => update(() {
            paths = value
                ? visible
                : available.difference(paths).difference(inherited);
            curated = value;
          }),
        ),
        if (visible.isEmpty) const Text('No modules will appear here.'),
        if (available.length + paths.difference(available).length > 12)
          TextField(
            decoration: const InputDecoration(labelText: 'Filter module paths'),
            onChanged: (value) => update(() {
              query = value.trim().toLowerCase();
              limit = 12;
            }),
          ),
        if (entries.isEmpty && query.isNotEmpty)
          const Text('No matching modules'),
        for (final path in entries.take(limit))
          if (!available.contains(path))
            ListTile(
              title: Text(path),
              subtitle: const Text('Missing from this scan'),
              trailing: TextButton(
                onPressed: () => update(() => paths.remove(path)),
                child: const Text('Forget'),
              ),
            )
          else
            CheckboxListTile(
              title: Text(path),
              value: visible.contains(path),
              subtitle: inherited.contains(path)
                  ? const Text(
                      'Excluded by another scope. Restore it there first.',
                    )
                  : null,
              onChanged: inherited.contains(path)
                  ? null
                  : (enabled) => update(() {
                      if (enabled == curated) {
                        paths.add(path);
                      } else {
                        paths.remove(path);
                      }
                    }),
            ),
        if (entries.length > limit)
          TextButton(
            onPressed: () => update(() => limit += 12),
            child: const Text('Show more modules'),
          ),
        if (curated || paths.isNotEmpty)
          TextButton(
            onPressed: () => update(() {
              curated = false;
              paths.clear();
            }),
            child: const Text('Reset module choices'),
          ),
      ],
    );
  }
}
