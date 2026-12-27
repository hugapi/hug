part of 'visual_style.dart';

// Content differences share the style target, but live on one placement.
extension _PlacementTarget on _VisualStyleState {
  Data get block => widget.block!;
  Data get variants => block['variants'] as Data? ?? {};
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
    final updated = {...block};
    if (next.isEmpty) {
      updated.remove('variants');
    } else {
      updated['variants'] = next;
    }
    widget.onBlock!(updated);
  }

  Future<void> editVariant(String key, String label, Object? previous) async {
    final scope = widget.scope, axis = target;
    final range = switch (key) {
      'padding' || 'gap' => (0, 128),
      'flex' => (1, 24),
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
    if (mounted && scope == widget.scope && target == axis && answer != null)
      patch(key, answer);
  }

  Widget placement() {
    final kind = block['kind'];
    final props = {
      if (!widget.tab &&
          const {
            'heading',
            'text',
            'label',
            'help',
            'icon',
            'divider',
            'spacer',
          }.contains(kind))
        'visible': 'Show on target',
      if (block['text'] != null) 'text': 'Content',
      if (kind == 'icon') 'icon': 'Symbol',
      'label': 'Label',
      'padding': 'Padding',
      'flex': 'Proportion',
      if (visualContainers.contains(kind)) ...{
        'gap': 'Gap',
        'align': 'Alignment',
      },
      if (kind == 'row') 'wrap': 'Wrap',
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Content and layout · ${_name(target)}',
          style: Theme.of(context).textTheme.titleSmall,
        ),
        for (final prop in props.entries)
          Builder(
            builder: (context) {
              final key = prop.key;
              final here = local.containsKey(key);
              final tie = conflict(key, variants);
              final ancestor = inherited[key];
              final base =
                  ancestor?.value ??
                  block[key] ??
                  (key == 'visible' ? true : null);
              final value = local[key] ?? base;
              final enabled =
                  tie == null && (variants.length < 96 || local.isNotEmpty);
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(child: Text(prop.value)),
                      IconButton(
                        tooltip: 'Reset target ${prop.value}',
                        onPressed: here ? () => patch(key, null) : null,
                        icon: const Icon(Icons.restart_alt),
                      ),
                    ],
                  ),
                  if (!enabled)
                    Text(
                      tie == null
                          ? 'Reset one target before adding another.'
                          : '${_name(tie)} already supplies this property at equal specificity.',
                    )
                  else if (key == 'icon')
                    VisualIconPicker(
                      key: ValueKey('$target:$value'),
                      token: value,
                      choose: (v) => patch(key, v),
                    )
                  else if (key == 'align')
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
                    '${here ? 'Override · ' : ''}Inherits ${base ?? 'automatic'} from ${ancestor?.owner ?? 'Shared'}',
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
              : () {
                  final rest = {...variants}..remove(target);
                  final updated = {...block};
                  if (rest.isEmpty) {
                    updated.remove('variants');
                  } else {
                    updated['variants'] = rest;
                  }
                  widget.onBlock!(updated);
                },
          child: const Text('Reset content and layout for target'),
        ),
        const Divider(),
      ],
    );
  }
}
