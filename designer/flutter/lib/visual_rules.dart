import 'projection.dart';

const styleAxes = {
  'Renderer': {'native': 'Native', 'web': 'Web', 'terminal': 'Terminal'},
  'Width': {'narrow': 'Narrow', 'wide': 'Wide'},
  'Appearance': {'light': 'Light', 'dark': 'Dark'},
  'Platform': {
    'linux': 'Linux',
    'windows': 'Windows',
    'macos': 'macOS',
    'android': 'Android',
    'ios': 'iOS',
  },
};

/// A linked group and its original contribute to one placement. A copy
/// overrides only the properties it sets on the same selector.
Data linkedRules(Data original, Data local) => {
  for (final key in {...original.keys, ...local.keys})
    key: <String, dynamic>{...?original[key] as Data?, ...?local[key] as Data?},
};

Set<String> targetParts(String key) =>
    key == 'shared' ? {} : key.split('+').toSet();

bool tiedTargets(String a, String b) {
  if (a == b) return false;
  final left = targetParts(a), right = targetParts(b);
  if (left.length != right.length) return false;
  final both = left.union(right);
  return styleAxes.values.every(
    (axis) => both.where(axis.containsKey).length <= 1,
  );
}

// Both maps are already validated in isolation. Only check cross-map ties.
String? linkedConflict(Data original, Data local) {
  if (original.isEmpty || local.isEmpty) return null;
  if ({...original.keys, ...local.keys}.length > 96)
    return 'Use at most 96 style targets across the original and copy.';
  for (final localRule in local.entries) {
    final properties = (localRule.value as Data).keys;
    for (final base in original.entries) {
      if (!properties.any((base.value as Data).containsKey)) continue;
      if (tiedTargets(base.key, localRule.key)) {
        return 'The original’s ${base.key} and the copy’s ${localRule.key} styles tie. Choose a more specific target.';
      }
    }
  }
  return null;
}
