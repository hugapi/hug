part of 'visual_style.dart';

// Content differences share the style target, but live on one placement.
extension _PlacementTarget on _VisualStyleState {
  Data get block => widget.block!;
  String? get field => widget.input?['name'];
  Data get variants =>
      (field == null ? block['variants'] : block['inputs']?[field]) as Data? ??
      {};
  void applyRules(Data next) {
    final updated = {...block};
    final key = field == null ? 'variants' : 'inputs';
    final rules = field == null
        ? next
        : <String, dynamic>{...?block['inputs'] as Data?};
    if (field != null) {
      if (next.isEmpty) {
        rules.remove(field);
      } else {
        rules[field!] = next;
      }
    }
    if (rules.isEmpty) {
      updated.remove(key);
    } else {
      updated[key] = rules;
    }
    widget.onBlock!(updated);
  }

  Data get local => variants[target] as Data? ?? {};

  void patch(String key, Object? value) {
    if (target == 'shared' || widget.onBlock == null) return;
    final next = {...variants};
    final entry = {...local};
    if (value == null) {
      entry.remove(key);
    } else {
      if (conflict(key, variants) != null) return;
      entry[key] = value;
    }
    if (entry.isEmpty) {
      next.remove(target);
    } else {
      next[target] = entry;
    }
    applyRules(next);
  }

  Future<void> editVariant(String key, String label, Object? previous) async {
    final scope = widget.scope, axis = target, editingField = field;
    final range = switch (key) {
      'padding' || 'gap' => (0, 128),
      'flex' => (1, 24),
      'rows' => (2, 40),
      _ => null,
    };
    var text = previous?.toString() ?? '';
    final form = GlobalKey<FormState>();
    final answer = await showDialog<Object>(
      context: context,
      builder: (d) => AlertDialog(
        scrollable: true,
        title: Text('$label · ${_name(axis)}'),
        content: Form(
          key: form,
          child: TextFormField(
            autofocus: true,
            initialValue: text,
            maxLength: field != null && range == null ? 256 : null,
            maxLines: key == 'text' ? 4 : 1,
            keyboardType: range != null ? TextInputType.number : null,
            decoration: InputDecoration(
              labelText: label,
              helperText: range == null ? null : '${range.$1} – ${range.$2}',
            ),
            onChanged: (v) => text = v,
            validator: (v) {
              if (range == null)
                return text.trim().isEmpty
                    ? 'Enter text or reset to inherit.'
                    : null;
              final n = int.tryParse(text, radix: 10);
              return n == null || n < range.$1 || n > range.$2
                  ? 'Enter a whole number in range.'
                  : null;
            },
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(d),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              if (form.currentState!.validate())
                Navigator.pop(
                  d,
                  range == null ? text : int.parse(text, radix: 10),
                );
            },
            child: const Text('Apply'),
          ),
        ],
      ),
    );
    if (mounted &&
        scope == widget.scope &&
        target == axis &&
        editingField == field &&
        answer != null)
      patch(key, answer);
  }

  Future<void> editOrder(List<String> previous) async {
    final selected = widget.scope, axis = target;
    final names = <String, String>{
      for (final child in (block['children'] as List? ?? const []).cast<Data>())
        child['id']: visualLayerName(child),
    };
    // Keep excluded siblings in their own slots for later restoration.
    final all = {...previous, ...names.keys}.toList();
    final ids = all.where(names.containsKey).toList();
    final apply = await showDialog<bool>(
      context: context,
      builder: (dialog) => StatefulBuilder(
        builder: (_, redraw) {
          void move(int from, int to) => redraw(() {
            final item = ids.removeAt(from);
            ids.insert(to, item);
          });
          Widget arrow(int index, int offset) {
            final next = index + offset, id = ids[index];
            final text =
                'Move ${names[id]} ($id) ${offset < 0 ? "earlier" : "later"}';
            return IconButton(
              tooltip: text,
              icon: Icon(
                offset < 0 ? Icons.arrow_upward : Icons.arrow_downward,
                semanticLabel: kIsWeb ? null : text,
              ),
              onPressed: next < 0 || next >= ids.length
                  ? null
                  : () => move(index, next),
            );
          }

          return AlertDialog(
            title: Text('Reading order · ${_name(axis)}'),
            content: SizedBox(
              width: 440,
              height: 380,
              child: ReorderableListView.builder(
                buildDefaultDragHandles: false,
                header: const Text(
                  'Drag or use the arrows. This target keeps its own order. New items follow in shared order.',
                ),
                itemCount: ids.length,
                onReorderItem: move,
                itemBuilder: (_, index) {
                  final id = ids[index], label = names[id]!;
                  return Row(
                    key: ValueKey(id),
                    children: [
                      ReorderableDragStartListener(
                        index: index,
                        child: const Padding(
                          padding: EdgeInsets.all(8),
                          child: Icon(Icons.drag_handle),
                        ),
                      ),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              label,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                            Text(
                              id,
                              style: Theme.of(dialog).textTheme.bodySmall,
                            ),
                          ],
                        ),
                      ),
                      arrow(index, -1),
                      arrow(index, 1),
                    ],
                  );
                },
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialog, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(dialog, true),
                child: const Text('Apply order'),
              ),
            ],
          );
        },
      ),
    );
    if (!mounted || apply != true || axis != target || selected != widget.scope)
      return;
    var next = 0;
    patch('order', [
      for (final id in all) names.containsKey(id) ? ids[next++] : id,
    ]);
  }

  Widget placement() {
    final kind = block['kind'];
    final input = widget.input;
    final props = input != null
        ? {
            'label': 'Field label',
            'hint': 'Field hint',
            if (const {
              'text',
              'nullable_text',
              'textarea',
              'nullable_textarea',
            }.contains(input['control']))
              'rows': 'Text rows',
          }
        : {
            if (arrangements.containsKey(kind)) ...{
              'layout': 'Arrangement',
              if ((block['children'] as List? ?? const []).length > 1 ||
                  local.containsKey('order'))
                'order': 'Reading order',
            },
            if (!widget.tab &&
                (block['manual_visibility'] == true ||
                    const {
                      'heading',
                      'text',
                      'label',
                      'help',
                      'icon',
                      'divider',
                      'spacer',
                    }.contains(kind)))
              'visible': 'Show on target',
            if (block['text'] != null) 'text': 'Content',
            if (kind == 'icon') 'icon': 'Symbol',
            'label': 'Label',
            'padding': 'Padding',
            'flex': 'Proportion',
            if (visualContainers.contains(kind)) ...{
              if (kind != 'stack') 'gap': 'Gap',
              'align': 'Alignment',
            },
            if (kind == 'row') 'wrap': 'Wrap',
            if (kind != 'reuse') ...{
              'width': 'Target width',
              'height': 'Target height',
            },
          };
    final inherited = resolveAppearance([
      {
        'rules': {
          for (final rule in variants.entries)
            if (rule.key != target)
              rule.key: {
                for (final pair in (rule.value as Data).entries)
                  pair.key: (value: pair.value, owner: _name(rule.key)),
              },
        },
      },
    ], parts);
    final layout = local['layout'] ?? inherited['layout']?.value ?? kind;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          input == null
              ? 'Content and layout · ${_name(target)}'
              : '$field · ${_name(target)}',
          style: Theme.of(context).textTheme.titleSmall,
        ),
        if (props.containsKey('visible') && kind == 'tool')
          const Text(
            'Hiding a form changes this view only. Access stays the same. Drafts are kept, and pending work stays visible.',
          ),
        if (kind == 'stack' && local.containsKey('gap'))
          TextButton(
            onPressed: () => patch('gap', null),
            child: const Text('Remove unused target stack gap'),
          ),
        for (final prop in props.entries)
          Builder(
            builder: (context) {
              final key = prop.key;
              final size = key == 'width' || key == 'height';
              final here = local.containsKey(key);
              final tie = conflict(key, variants);
              final ancestor = inherited[key];
              final base =
                  ancestor?.value ??
                  (key == 'layout'
                      ? kind
                      : size
                      ? sharedAxis(block, key)
                      : (input ?? block)[key]) ??
                  (key == 'visible' ? true : null);
              final origin =
                  ancestor?.owner ??
                  (input?['automatic'] == null
                      ? 'Shared'
                      : '${inputOrigin(input!, key)} · Shared');
              final value = local[key] ?? base;
              final enabled =
                  tie == null && (variants.length < 96 || local.isNotEmpty);
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(child: Text(prop.value)),
                      resetButton(
                        tooltip: size
                            ? 'Reset target $key'
                            : 'Reset target ${prop.value}',
                        onPressed: here ? () => patch(key, null) : null,
                      ),
                    ],
                  ),
                  if (!enabled)
                    Text(
                      tie == null
                          ? 'Reset one target before adding another.'
                          : '${_name(tie)} already supplies this property at equal specificity.',
                    )
                  else if (size)
                    OutlinedButton(
                      key: ValueKey('variant:$key'),
                      onPressed: () async {
                        final original = widget.scope, axis = target;
                        final answer = await _editAxis(
                          context,
                          key,
                          _name(axis),
                          value,
                        );
                        if (mounted &&
                            original == widget.scope &&
                            axis == target &&
                            field == null &&
                            answer != null)
                          patch(key, answer);
                      },
                      child: Text('${prop.value} · ${axisSummary(value)}'),
                    )
                  else if (key == 'icon')
                    VisualIconPicker(
                      key: ValueKey('$target:$value'),
                      token: value,
                      choose: (v) => patch(key, v),
                    )
                  else if (key == 'order')
                    OutlinedButton.icon(
                      onPressed:
                          (block['children'] as List? ?? const []).length < 2
                          ? null
                          : () => editOrder(
                              (value as List? ?? const []).cast<String>(),
                            ),
                      icon: const Icon(Icons.swap_vert),
                      label: const Text('Arrange items'),
                    )
                  else if (key == 'layout') ...[
                    DropdownButton<String>(
                      key: const ValueKey('variant:layout'),
                      isExpanded: true,
                      value: value,
                      items: [
                        for (final option in arrangements.entries)
                          DropdownMenuItem(
                            value: option.key,
                            child: Semantics(
                              label: 'Arrangement',
                              child: Text(option.value),
                            ),
                          ),
                      ],
                      onChanged: (v) => patch(key, v),
                    ),
                    const Text(
                      'Keeps the same items and reading order. Rows and grids can wrap to fit.',
                    ),
                  ] else if (key == 'align')
                    DropdownButton<String>(
                      isExpanded: true,
                      value: value,
                      hint: const Text('Automatic'),
                      items: [
                        for (final option in [
                          'start',
                          'center',
                          'end',
                          'stretch',
                        ])
                          DropdownMenuItem(value: option, child: Text(option)),
                      ],
                      onChanged: (v) => patch(key, v),
                    )
                  else if (key == 'visible')
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(
                        value == false
                            ? 'Hidden · select in Layers to restore'
                            : 'Visible',
                      ),
                      subtitle: const Text(
                        'Presentation only. The content remains in the application.',
                      ),
                      value: value,
                      onChanged: (v) => patch(key, v),
                    )
                  else if (key == 'wrap' && layout != 'row')
                    const Text('Applies when this layout is a row.')
                  else if (key == 'wrap')
                    Switch(
                      value: value ?? true,
                      onChanged: (v) => patch(key, v),
                    )
                  else
                    OutlinedButton(
                      key: ValueKey('variant:$key'),
                      onPressed: () => editVariant(key, prop.value, value),
                      child: Text(
                        value?.toString() ?? 'Automatic',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  Text(
                    '${here ? 'Override · ' : ''}Inherits ${size
                        ? axisSummary(base!)
                        : key == 'order'
                        ? base is List
                              ? base.join(' → ')
                              : 'child order'
                        : key == 'layout'
                        ? arrangements[base]
                        : base ?? 'automatic'} from $origin',
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              );
            },
          ),
        TextButton(
          onPressed: local.isEmpty
              ? null
              : () => applyRules({...variants}..remove(target)),
          child: Text(
            field == null
                ? 'Reset content and layout for target'
                : 'Reset field for target',
          ),
        ),
        const Divider(),
      ],
    );
  }
}

Future<Object?> _editAxis(
  BuildContext context,
  String axis,
  String target,
  Object previous,
) {
  var mode = previous is int
      ? 'Fixed'
      : previous is Map
      ? 'Range'
      : 'Automatic';
  final values = {
    'Fixed': previous is int ? '$previous' : '',
    'Minimum': previous is Map ? previous['min']?.toString() ?? '' : '',
    'Maximum': previous is Map ? previous['max']?.toString() ?? '' : '',
  };
  final form = GlobalKey<FormState>();
  int? number(String name) => int.tryParse(values[name]!, radix: 10);
  return showDialog<Object>(
    context: context,
    builder: (dialog) => StatefulBuilder(
      builder: (context, update) => AlertDialog(
        scrollable: true,
        title: Text('Target $axis · $target'),
        content: Form(
          key: form,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Wrap(
                children: [
                  for (final option in ['Automatic', 'Fixed', 'Range'])
                    TextButton(
                      onPressed: () => update(() => mode = option),
                      style: TextButton.styleFrom(
                        backgroundColor: mode == option
                            ? Theme.of(context).colorScheme.secondaryContainer
                            : null,
                      ),
                      child: Text(option),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              if (mode == 'Automatic')
                Text(
                  'Remove both $axis limits on this target. Use Reset in the inspector to inherit instead.',
                ),
              if (mode == 'Range')
                const Text(
                  'Set either limit or both. Blank limits replace inherited limits.',
                ),
              for (final name in values.keys)
                if (mode == 'Fixed' && name == 'Fixed' ||
                    mode == 'Range' && name != 'Fixed')
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: TextFormField(
                      key: ValueKey(name),
                      initialValue: values[name],
                      keyboardType: TextInputType.number,
                      decoration: InputDecoration(
                        labelText: '$name $axis',
                        suffixText: 'px',
                      ),
                      onChanged: (v) => values[name] = v.trim(),
                      validator: (_) {
                        final lower = name == 'Minimum' ? 0 : 1;
                        if (values[name]!.isEmpty && mode == 'Range') {
                          if (name == 'Minimum' && values['Maximum']!.isEmpty)
                            return 'Set at least one limit.';
                          return null;
                        }
                        final n = number(name);
                        if (n == null || n < lower || n > 4096)
                          return 'Enter a whole number from $lower to 4096.';
                        if (name == 'Maximum' && n < (number('Minimum') ?? 0))
                          return 'Maximum must be at least the minimum.';
                        return null;
                      },
                    ),
                  ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              if (!form.currentState!.validate()) return;
              Navigator.pop<Object>(dialog, switch (mode) {
                'Fixed' => number('Fixed')!,
                'Range' => <String, dynamic>{
                  if (number('Minimum') case final min?) 'min': min,
                  if (number('Maximum') case final max?) 'max': max,
                },
                _ => 'auto',
              });
            },
            child: const Text('Apply'),
          ),
        ],
      ),
    ),
  );
}
