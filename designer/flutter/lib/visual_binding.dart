import 'dart:convert';

import 'projection.dart';
import 'visual_design.dart';

const _refresh =
    'Refresh the project and choose a complete, editable Python module.';

/// The rescan supplies eligible tools. Intersect with current membership
/// instead of turning an excluded or missing name into a new placement.
List<String> bindingTargets(Data visual, {bool formsOnly = false}) {
  try {
    final module = _module(visual);
    if (!formsOnly) return module.members;
    final placed = {
      for (final b in VisualDesign.flatten(module.blocks))
        if (b['kind'] == 'tool') b['target'],
    };
    return module.members
        .where(
          (name) => !placed.contains(name) && !module.results.containsKey(name),
        )
        .toList();
  } on FormatException {
    return const [];
  }
}

VisualDesign _module(Data visual) {
  if (visual['unfinished'] != null) {
    throw const FormatException(
      'Finish the Python implementation and refresh before binding.',
    );
  }
  if (visual['result_reset'] != null) {
    throw const FormatException(
      'Resolve the saved result mapping in its module before binding.',
    );
  }
  final scope = visual['scope'], revision = visual['revision'];
  final targets = visual['targets'], tools = visual['tools'];
  if (visual['blank'] == true ||
      visual['stale'] == true ||
      visual['incomplete'] == true ||
      revision is! String ||
      revision.trim().isEmpty ||
      revision == 'blank' ||
      scope is! String ||
      !scope.endsWith('.py') ||
      scope
          .substring(0, scope.length - 3)
          .split('/')
          .any((s) => s.isEmpty || s.contains(RegExp(r'[.:\\]'))) ||
      visual['design'] is! Data ||
      visual['design']['blocks'] is! List ||
      visual['design']['results'] is! Data ||
      targets is! List ||
      tools is! Data ||
      targets.length != tools.length) {
    throw const FormatException(_refresh);
  }
  final ids = <int>{};
  for (final key in targets) {
    final tool = tools[key];
    if (tool is! Data ||
        tool['name'] is! String ||
        tool['target'] is! int ||
        tool['target'] < 0 ||
        !ids.add(tool['target']) ||
        tool['fields'] is! List ||
        tool['name'].isEmpty ||
        key != '$scope:${tool['name']}' ||
        tool['name'].contains(RegExp(r'[.:/\\\s]'))) {
      throw const FormatException(_refresh);
    }
  }
  try {
    final model = VisualDesign(visual);
    final pinned = <String>{};
    for (final block in VisualDesign.flatten(model.blocks)) {
      if (block['kind'] == 'tool' &&
          (!tools.containsKey(block['target']) ||
              !pinned.add(block['target']))) {
        throw const FormatException(_refresh);
      }
    }
    _check(model.blocks);
    return model;
  } on TypeError {
    throw const FormatException(_refresh);
  }
}

void _check(List<Data> blocks) {
  final ids = <String>{};
  for (final layer in VisualDesign.flatten(blocks)) {
    final id = layer['id'];
    if (id is! String || id.isEmpty || !ids.add(id)) {
      throw const FormatException(
        'Check for missing or repeated layer IDs before binding.',
      );
    }
  }
  final problem = VisualGroups(blocks).check();
  if (problem != null) throw FormatException(problem);
}

const _scalars = {'str', 'int', 'float', 'bool'};

bool _matches(Data field, Data input) {
  final kind = field['kind'];
  final initial = field['initial'];
  final choices = field['choices'] ?? const [];
  final actual = input['choices'];
  if (!_scalars.contains(kind) ||
      field['nullable'] != false ||
      input['nullable'] == true ||
      input['inferred_from_default'] == true ||
      input['reference'] == true ||
      initial is! Data ||
      choices is! List ||
      actual is! List ||
      choices.length != actual.length) {
    return false;
  }
  // The public projection reports default presence only. Never fetch or
  // compare a Python default, or copy a suggested value into presentation.
  final required = initial['kind'] == 'required';
  if (input['required'] != required ||
      (!required &&
          (initial['kind'] != 'value' || initial['value'] is! String))) {
    return false;
  }
  final type = input['type'];
  final control = input['control'];
  if (choices.isNotEmpty) {
    return kind == 'str' &&
        type is String &&
        type.startsWith('Literal[') &&
        type.endsWith(']') &&
        control == 'select' &&
        choices.indexed.every(
          (pair) => pair.$2 is String && pair.$2 == actual[pair.$1],
        );
  }
  return type == kind &&
      switch (kind) {
        'str' =>
          control == 'text' || control == 'email' || control == 'textarea',
        'bool' => control == (required ? 'select' : 'checkbox'),
        'int' || 'float' => control == 'number',
        _ => false,
      };
}

void _matchForm(Object? signature, Data tool) {
  if (signature is! Data || signature['fields'] is! List) {
    throw const FormatException('Review the sketched form before binding.');
  }
  final result = signature['result'];
  if (result != null &&
      (!_scalars.contains(result) || tool['result_type'] != result)) {
    throw const FormatException(
      'Choose a function with the sketched return annotation or edit the form.',
    );
  }
  // A saved presentation may reorder the fields. Match by public name,
  // retaining its order and labels. No target is inferred from the sketch.
  final fields = <String, Data>{};
  for (final input in tool['fields']) {
    if (input is! Data ||
        input['name'] is! String ||
        fields.containsKey(input['name'])) {
      throw const FormatException(_refresh);
    }
    fields[input['name']] = input;
  }
  for (final field in signature['fields']) {
    final name = field is Data ? field['name'] : null;
    if (field is! Data || name is! String) {
      throw const FormatException('Check each sketched input name.');
    }
    final input = fields.remove(name);
    if (input == null ||
        name.isEmpty ||
        name.startsWith('_') ||
        name.contains('.')) {
      throw const FormatException(
        'Match each public input by name exactly once.',
      );
    }
    if (!_matches(field, input)) {
      throw FormatException(
        'Check the annotation, choices and required or optional setting for $name.',
      );
    }
  }
  if (fields.isNotEmpty) {
    throw const FormatException(
      'The chosen function has additional inputs. Add them to the sketch first.',
    );
  }
}

/// Begin a single reversible edit of the saved module. The caller retains
/// the original blank canvas. Rust still reviews the resulting proposal
/// against the module revision before any save.
/// The first draft in canvas order uses [target]. Other drafts must be
/// selected individually by layer ID, even when signatures are identical.
VisualDesign bindSketch(
  VisualDesign blank,
  Data visual,
  String target, {
  Map<String, String> additional = const {},
}) {
  if (blank.source['blank'] != true || blank.blocks.isEmpty) {
    throw const FormatException(
      'Add display content to a blank canvas before binding.',
    );
  }
  final layout = blank.draft['layout'];
  if (!const {'inherit', 'grid', 'stack', 'sidebar', 'auto'}.contains(layout) ||
      blank.draft['appearance'] != null) {
    throw const FormatException(
      'Choose Inherit and reset sketch-wide styles to keep the module layout and appearance.',
    );
  }
  if (blank.tools.isNotEmpty ||
      blank.curated ||
      blank.hidden.isNotEmpty ||
      blank.draft['organization']['groups'].isNotEmpty ||
      blank.design['results'].isNotEmpty ||
      blank.design['forms']?.isNotEmpty == true ||
      blank.prefills.isNotEmpty) {
    throw const FormatException(
      'Start with display layers only. Remove bindings and membership changes first.',
    );
  }
  final module = _module(jsonDecode(jsonEncode(visual)));
  final members = module.members.toSet();
  if (!members.contains(target)) {
    throw const FormatException(
      'Refresh and choose a visible function in this module. Restore excluded tools in the module first.',
    );
  }
  final incoming = (jsonDecode(jsonEncode(blank.blocks)) as List).cast<Data>();
  final added = VisualDesign.flatten(incoming).toList();
  final remaining = Map<String, String>.of(additional);
  final placed = {
    for (final block in VisualDesign.flatten(module.blocks))
      if (block['kind'] == 'tool') block['target'],
  };
  var hasForm = false;
  for (final layer in added) {
    final kind = layer['kind'];
    if (kind == 'draft') {
      if (layer.keys.any(
        (key) => !const {
          'id',
          'kind',
          'signature',
          'label',
          'style',
          'variants',
          'inputs',
          'padding',
          'flex',
          'min_width',
          'max_width',
          'min_height',
          'max_height',
        }.contains(key),
      )) {
        throw const FormatException(
          'Keep only the form signature and presentation on each unbound layer.',
        );
      }
      final chosen = hasForm ? remaining.remove(layer['id']) : target;
      if (chosen == null || !members.contains(chosen)) {
        throw const FormatException(
          'Choose a visible function in this module for each sketched form.',
        );
      }
      if (!placed.add(chosen)) {
        throw const FormatException(
          'This function already has a placement. Choose an unplaced function to keep the existing layout.',
        );
      }
      if (module.results.containsKey(chosen)) {
        throw const FormatException(
          'Choose a function with a scalar form instead of a record reader.',
        );
      }
      final signature = layer.remove('signature');
      try {
        _matchForm(signature, module.tools[chosen]);
      } on FormatException catch (error) {
        if (signature is! Map || signature['name'] is! String) rethrow;
        throw FormatException(
          "${signature['name']} → $chosen. ${error.message}",
        );
      }
      hasForm = true;
      layer['kind'] = 'tool';
      layer['target'] = chosen;
      continue;
    }
    if (!VisualDesign.containers.contains(kind) &&
            !const {
              'heading',
              'text',
              'label',
              'help',
              'icon',
              'divider',
              'spacer',
              'reuse',
            }.contains(kind) ||
        kind != 'reuse' && layer['target'] != null) {
      throw const FormatException(
        'Use a display-only sketch without tools or bindings.',
      );
    }
    if (const {'heading', 'text', 'label', 'help'}.contains(kind) &&
        (layer['text'] is! String || layer['text'].trim().isEmpty)) {
      throw const FormatException(
        'Fill in each text layer before binding the sketch.',
      );
    }
  }
  if (remaining.isNotEmpty) {
    throw const FormatException(
      'The sketch changed. Review the current form selections before binding.',
    );
  }
  // Check links within their original tree so an orphan cannot acquire
  // an unrelated definition with the same name in the destination.
  _check(incoming);
  if (hasForm &&
      added
          .where((b) => b['kind'] == 'stack')
          .any(
            (stack) =>
                VisualDesign.flatten([stack]).any((b) => b['kind'] == 'tool'),
          )) {
    throw const FormatException(
      'Move the form outside the layered stack before binding.',
    );
  }
  final complete = module.complete;
  final existing = VisualDesign.flatten(complete).toList();
  final reserved = existing.map((b) => b['id']).toSet();
  final used = [...existing, ...added];
  final renamed = <String, String>{};
  for (final layer in added) {
    final id = layer['id'] as String;
    if (reserved.contains(id)) {
      if (layer['kind'] == 'tool') {
        throw const FormatException(
          'The module already uses this form ID. Choose a different module or rename the saved layer ID first.',
        );
      }
      final next = module.nextId(layer['kind'], used);
      renamed[id] = next;
      layer['id'] = next;
    }
  }
  for (final layer in added) {
    if (layer['kind'] == 'reuse' && renamed.containsKey(layer['target'])) {
      layer['target'] = renamed[layer['target']];
    }
  }

  // complete appends automatic tools after all explicit placements. Pin
  // only explicitly bound forms, or the one chosen tool for a display sketch.
  final combined = <Data>[
    ...incoming,
    if (!hasForm)
      ...complete
          .skip(module.blocks.length)
          .where((b) => b['target'] == target),
    ...module.blocks,
  ];
  _check(combined);
  module.edit(() {
    module.design['blocks'] = combined;
    if (layout != 'inherit') module.draft['layout'] = layout;
  });
  if (module.rejection case final String reason) throw FormatException(reason);
  return module;
}
