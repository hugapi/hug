import 'appearance.dart' show matchingAppearanceRules;
import 'controls.dart' show hugSiteSpacing;
import 'projection.dart';

/// Only site tokens that actually supersede the page's Flutter cascade.
/// A serif-headings choice leaves body typography in the cascade.
Data siteOverrides(Data? site) => {
  if (site?['accent'] != null) 'accent': site!['accent'],
  if (const {'mono', 'serif', 'system'}.contains(site?['font']))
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

class SourceTrace {
  SourceTrace(List<Declaration> matching)
    : declarations = List.unmodifiable(matching.reversed);

  // Winning declaration first. Equal values at different scopes still matter
  // when one is removed or its parent is edited.
  final List<Declaration> declarations;
  Declaration get current => declarations.first;
  Declaration? get inherited => declarations.elementAtOrNull(1);
}

Map<String, SourceTrace> traceSources(List<Data> layers, Set<String> axes) {
  final history = <String, List<Declaration>>{};
  for (final (index, layer) in layers.indexed) {
    // Scope first, then selector specificity. Retain both declarations
    // for a local override so reset can explain what will become visible.
    final sources = [if (layer['original'] case final Data base) base, layer];
    final keys = {
      for (final source in sources) ...(source['rules'] as Data).keys,
    };
    for (final rule in matchingAppearanceRules(keys, axes)) {
      for (final source in sources) {
        final values = source['rules'][rule] as Data?;
        if (values == null) continue;
        for (final token in values.entries) {
          (history[token.key] ??= []).add((
            index: index,
            owner: source['scope'] as String,
            rule: rule,
            value: token.value as Object,
          ));
        }
      }
    }
  }
  return history.map((key, items) => MapEntry(key, SourceTrace(items)));
}

const resultKinds = {
  'auto': 'Automatic',
  'table': 'Table',
  'cards': 'Cards',
  'list': 'List',
  'grid': 'Grid',
  'timeline': 'Timeline',
  'calendar': 'Calendar',
  'chart': 'Chart',
  'summary': 'Summary',
  'selection': 'Selection',
  'custom': 'Custom',
  'json': 'JSON',
};

Data resultRules(Data presentation) => {
  for (final key in ['shared', 'narrow', 'wide'])
    if (presentation.containsKey(key)) key: presentation[key],
  ...?presentation['targets'] as Data?,
};

const resultNames = {
  'kind': 'Result view',
  'fields': 'Field selection',
  'title': 'Title field',
  'subtitle': 'Subtitle field',
  'time': 'Time field',
  'clock': 'Time display',
  'end': 'End field',
  'metric': 'Metric field',
  'badge': 'Badge field',
  'group': 'Group field',
  'icon': 'Result icon',
  'format': 'Title format',
  'companion': 'Companion view',
  'decimals': 'Decimal places',
  'search': 'Local search',
};

/// Follow presentation links only. Never inspect example or live rows.
Map<String, SourceTrace> resultSources(Data result, Set<String> axes) {
  final rules = resultRules(result['presentation'] as Data? ?? const {});
  return traceSources([
    {
      'scope': result['page_scope'] ?? result['view_source'] ?? 'This result',
      'rules': rules,
    },
  ], axes);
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
const arrangements = {'row': 'Row', 'column': 'Column', 'grid': 'Grid'};
const placementNames = {
  'layout': 'Arrangement',
  'order': 'Reading order',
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

// A staged set replaces the saved one. Missing properties are resets.
String inputOrigin(Data field, String key) {
  final Data saved = field['saved'] ?? <String, dynamic>{};
  final Data current = field['draft'] ?? saved;
  if (!current.containsKey(key)) return 'Automatic';
  return saved[key] == current[key] ? 'Saved' : 'Draft';
}

Iterable<Data> _inputLayers(Data base) sync* {
  final Data current = base['draft'] ?? base['saved'] ?? <String, dynamic>{};
  for (final scope in ['Automatic', 'Saved', 'Draft']) {
    final Data values = scope == 'Automatic' ? base['automatic'] : current;
    yield {
      'scope': scope,
      'rules': {
        'shared': {
          for (final key in inputNames.keys)
            if (values[key] != null &&
                (scope == 'Automatic' || inputOrigin(base, key) == scope))
              key: values[key],
        },
      },
    };
  }
}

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
  if (input && base != null && base['automatic'] != null) {
    return traceSources([
      ..._inputLayers(base),
      if (variants != null) {'scope': field, 'rules': variants},
    ], axes);
  }
  final shared = <String, dynamic>{
    for (final key in names.keys)
      if (key == 'layout' && arrangements.containsKey(node['kind']))
        key: node['kind']
      else if (key == 'order' &&
          arrangements.containsKey(node['kind']) &&
          variants?.values.any((v) => v['order'] != null) == true)
        key: [for (final child in node['children'] ?? []) child['id']]
      else if (key == 'width' || key == 'height') ...{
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
  'layout' => arrangements[value] ?? 'Check arrangement',
  'width' || 'height' => axisSummary(value),
  'scale' => '$value%',
  'spacing' || 'radius' || 'padding' || 'gap' => '$value px',
  'kind' || 'companion' => resultKinds[value] ?? 'Check mapping',
  'order' when value is List => value.join(' → '),
  'fields' when value is List => value.join(', '),
  'decimals' when value is Map =>
    value.isEmpty
        ? 'Original numbers'
        : value.entries.map((e) => '${e.key} (${e.value})').join(', '),
  'search' || 'visible' || 'wrap' => value == true ? 'Yes' : 'No',
  _ => value.toString(),
};
