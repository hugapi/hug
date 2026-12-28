import 'appearance.dart' show resolveAppearance;
import 'controls.dart' show hugSiteSpacing;
import 'projection.dart';

/// Only site tokens that actually supersede the page's Flutter cascade.
/// A serif-headings choice leaves body typography in the cascade.
Data siteOverrides(Data? site) => {
  if (site?['accent'] != null) 'accent': site!['accent'],
  if (site?['font'] == 'mono' || site?['font'] == 'serif')
    'font': site!['font'],
  if (site?['spacing'] != null) 'spacing': hugSiteSpacing(site!).toInt(),
};

Object sharedAxis(Data block, String axis) {
  final min = block['min_$axis'], max = block['max_$axis'];
  if (min == max) return min ?? 'auto';
  return <String, dynamic>{
    if (min != null) 'min': min,
    if (max != null) 'max': max,
  };
}

String axisSummary(Object value) {
  if (value is int) return '$value px';
  if (value is! Map) return 'Automatic';
  final min = value['min'], max = value['max'];
  if (min == null) return 'Up to $max px';
  if (max == null) return 'At least $min px';
  return '$min – $max px';
}

typedef Declaration = ({int index, String owner, String rule, Object value});
typedef SourceTrace = ({Declaration current, Declaration? inherited});

/// Reset one winning declaration per property, then let the renderer pick
/// the next match. Scopes can have identical human-readable labels.
Map<String, SourceTrace> traceSources(List<Data> layers, Set<String> axes) {
  Map<String, Declaration> resolve(Map<String, Declaration> skip) =>
      resolveAppearance([
        for (final (index, layer) in layers.indexed)
          {
            'rules': {
              for (final rule in (layer['rules'] as Data).entries)
                rule.key: <String, dynamic>{
                  for (final token in (rule.value as Data).entries)
                    if (skip[token.key]?.index != index ||
                        skip[token.key]?.rule != rule.key)
                      token.key: (
                        index: index,
                        owner: layer['scope'] as String,
                        rule: rule.key,
                        value: token.value as Object,
                      ),
                },
            },
          },
      ], axes).cast<String, Declaration>();
  final winners = resolve({});
  final inherited = resolve(winners);
  return {
    for (final e in winners.entries)
      e.key: (current: e.value, inherited: inherited[e.key]),
  };
}

const styleNames = {
  'accent': 'Accent',
  'density': 'Density',
  'emphasis': 'Emphasis',
  'interaction': 'Interaction outlines',
  'font': 'Font',
  'radius': 'Corner radius',
  'scale': 'Text size',
  'spacing': 'Spacing',
};
const placementNames = {
  'width': 'Width',
  'height': 'Height',
  'padding': 'Padding',
  'gap': 'Gap',
  'flex': 'Proportion',
  'align': 'Alignment',
  'wrap': 'Wrap',
  'visible': 'Visible',
  'text': 'Content',
  'label': 'Label',
  'icon': 'Symbol',
};
const inputNames = {
  'label': 'Field label',
  'hint': 'Field hint',
  'rows': 'Text rows',
};

/// A shared placement value is the final fallback for its own axis.
/// A parent's padding or width constrains its children but is never inherited.
Map<String, SourceTrace> placementSources(
  Data node,
  Set<String> axes, {
  String? field,
}) {
  final input = field != null;
  final names = input ? inputNames : placementNames;
  final Data? variants = input ? (node['inputs']?[field]) : node['variants'];
  final Data? base = input
      ? (node['form']?['fields'] as List?)
            ?.cast<Data>()
            .where((f) => f['name'] == field)
            .firstOrNull
      : node;
  final shared = <String, dynamic>{
    for (final key in names.keys)
      if (key == 'width' || key == 'height') ...{
        if (node['min_$key'] != null || node['max_$key'] != null)
          key: sharedAxis(node, key),
      } else if (base?[key] != null && (!input || variants != null))
        key: base![key],
  };
  return traceSources([
    {
      'scope': field ?? node['id'],
      'rules': {'shared': shared, ...?variants},
    },
  ], axes);
}

String sourceValue(String key, Object value) => switch (key) {
  'width' || 'height' => axisSummary(value),
  'scale' => '$value%',
  'spacing' || 'radius' || 'padding' || 'gap' => '$value px',
  'visible' || 'wrap' => value == true ? 'Yes' : 'No',
  _ => value.toString(),
};
