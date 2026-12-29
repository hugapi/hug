import 'dart:convert';

import 'package:flutter/foundation.dart' show listEquals, setEquals;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'projection.dart';

// Name the icon for AT-SPI. Avoid repeating the name when a tooltip
// opens under the pointer after a move.
Widget moveButton(
  String label,
  IconData icon,
  VoidCallback? onPressed, {
  FocusNode? focusNode,
  Key? key,
}) => Tooltip(
  excludeFromSemantics: true,
  richMessage: WidgetSpan(child: ExcludeSemantics(child: Text(label))),
  child: IconButton(
    key: key,
    focusNode: focusNode,
    onPressed: onPressed,
    icon: Icon(icon, size: 18, semanticLabel: label),
  ),
);

/// Only the reviewed model is previewed. No project assets or handlers run.
class SurfaceEditor extends StatefulWidget {
  const SurfaceEditor({
    super.key,
    required this.initial,
    required this.request,
  });
  final Data initial;
  final Request request;

  @override
  State<SurfaceEditor> createState() => _SurfaceEditorState();
}

class _SurfaceEditorState extends State<SurfaceEditor> {
  late Data result = widget.initial;
  late Data draft = jsonDecode(jsonEncode(result['style']));
  bool busy = false, dirty = false;
  int resetCount = 0;
  String message = '';
  final fields = <String, FocusNode>{};

  @override
  void dispose() {
    for (final field in fields.values) {
      field.dispose();
    }
    super.dispose();
  }

  void edit(VoidCallback change) => setState(() {
    change();
    dirty = true;
    message = 'Review to update the preview.';
  });

  String? selected, destination;
  String groupName = '';
  bool groupsExpanded = false;
  FocusNode groupFocus(String id) =>
      fields.putIfAbsent('group:$id', () => FocusNode(debugLabel: 'group:$id'));

  Future<void> send(String op, {List<String>? move}) async {
    if (busy) return;
    if (op == "surface_save" && (dirty || result["ticket"] == null)) return;
    if (op == 'surface_review' && !dirty && result['ticket'] != null) return;
    if ((op == 'surface_undo' || op == 'surface_redo') &&
        (dirty || result['ticket'] != null))
      return;
    var focused = fields.values.where((node) => node.hasFocus).firstOrNull;
    setState(() => busy = true);
    try {
      final next = await widget.request({
        'op': op,
        if (op == 'surface_review' || op == 'surface_move') 'style': draft,
        if (move != null) 'move': move,
        if (op == 'surface_save') 'ticket': result['ticket'],
      });
      if (!mounted) return;
      if (op == 'surface_reset') resetCount++;
      if (op == 'surface_move' ||
          focused?.debugLabel == 'group:reset' ||
          focused?.debugLabel == 'group:repair') {
        focused = fields['group:component'];
      }
      result = next;
      selected = null;
      destination = null;
      groupName = '';
      draft = jsonDecode(jsonEncode(next['style']));
      dirty = false;

      message = op == 'surface_reset'
          ? 'Draft discarded'
          : op == 'surface_save'
          ? 'Saved'
          : next['ticket'] == null
          ? 'No changes'
          : 'Check the diff before saving.';
    } on FormatException catch (e) {
      dirty = true;
      message = e.message;
    } catch (_) {
      dirty = true;
      message = 'Connection lost. Check files before reopening Studio.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        final restore = focused;
        if (restore != null) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted && restore.context != null) restore.requestFocus();
          });
        }
      }
    }
  }

  Widget layout([String? name]) {
    final current = name == null
        ? draft['layout']
        : draft['layouts']?[name] ?? '';
    final id = 'layout:${name ?? ''}';
    return DropdownButtonFormField<String>(
      key: ValueKey(id),
      focusNode: fields.putIfAbsent(id, () => FocusNode(debugLabel: id)),
      initialValue: current,
      isExpanded: true,
      decoration: InputDecoration(labelText: name ?? 'Root layout'),
      items: [
        if (name != null)
          DropdownMenuItem(
            value: '',
            child: Text('Inherit (${result['inherited'][name] ?? 'missing'})'),
          ),
        for (final kind in ['column', 'row'])
          DropdownMenuItem(value: kind, child: Text(defaultCaption(kind))),
      ],
      onChanged: busy
          ? null
          : (value) => edit(() {
              if (name == null) {
                draft['layout'] = value;
              } else if (value == '') {
                draft['layouts']?.remove(name);
              } else {
                (draft['layouts'] ??= <String, dynamic>{})[name] = value;
              }
            }),
    );
  }

  Color? color(String? value) =>
      value != null && RegExp(r'^#[a-fA-F0-9]{6}$').hasMatch(value)
      ? Color(0xff000000 | int.parse(value.substring(1), radix: 16))
      : null;

  Widget placementEditor(Data choices) {
    final parents = choices['parents'] as Data;
    final source = parents[selected];
    final adding = destination == '@row' || destination == '@column';
    final movable =
        selected != null &&
        destination != null &&
        (!adding || groupName.trim().isNotEmpty);
    final canReset =
        draft.containsKey('placements') || draft.containsKey('groups');
    String title(String name) => name == '@root' ? 'Root' : name;
    return ExpansionTile(
      initiallyExpanded: groupsExpanded,
      onExpansionChanged: (value) => groupsExpanded = value,
      title: const Text('Move between groups'),
      tilePadding: EdgeInsets.zero,
      childrenPadding: const EdgeInsets.only(bottom: 12),
      children: [
        DropdownButtonFormField<String>(
          key: const ValueKey('group:component'),
          focusNode: groupFocus('component'),
          initialValue: selected,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Component to move'),
          items: [
            for (final entry in parents.entries)
              DropdownMenuItem(
                value: entry.key,
                child: Text('${entry.key} · ${title(entry.value)}'),
              ),
          ],
          onChanged: busy
              ? null
              : (key) => setState(() {
                  groupFocus('component').requestFocus();
                  selected = key;
                  destination = null;
                  groupName = '';
                }),
        ),
        DropdownButtonFormField<String>(
          key: ValueKey(('destination', selected)),
          focusNode: groupFocus('destination'),
          initialValue: destination,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Destination group'),
          items: [
            for (final key in choices['groups'])
              if (key != source && key != selected)
                DropdownMenuItem(value: key as String, child: Text(title(key))),
            const DropdownMenuItem(value: '@row', child: Text('New row')),
            const DropdownMenuItem(value: '@column', child: Text('New column')),
          ],
          onChanged: busy || selected == null
              ? null
              : (key) => setState(() {
                  groupFocus('destination').requestFocus();
                  destination = key;
                  groupName = '';
                }),
        ),
        if (adding)
          TextFormField(
            key: ValueKey(('group', selected, destination)),
            decoration: const InputDecoration(labelText: 'New group key'),
            onChanged: (value) => setState(() => groupName = value),
          ),
        FilledButton(
          focusNode: groupFocus('review'),
          onPressed: busy || !movable
              ? null
              : () => send(
                  'surface_move',
                  move: [
                    selected!,
                    adding ? groupName.trim() : destination!,
                    if (adding) destination!.substring(1),
                  ],
                ),
          child: const Text('Review move'),
        ),
        if (result['repair'] case final Data repair)
          TextButton(
            focusNode: groupFocus('repair'),
            onPressed: busy
                ? null
                : () {
                    edit(() {
                      for (final key in repair['placements']) {
                        draft['placements']?.remove(key);
                      }
                      for (final key in repair['orders']) {
                        // Retain a fresh order made after resetting the stale one.
                        if (listEquals(
                          draft['orders']?[key] as List?,
                          result['style']['orders']?[key] as List?,
                        )) {
                          draft['orders']?.remove(key);
                        }
                      }
                    });
                    send('surface_review');
                  },
            child: const Text('Review removal of stale moves'),
          ),
        if (canReset)
          TextButton(
            focusNode: groupFocus('reset'),
            onPressed: busy
                ? null
                : () {
                    edit(() {
                      for (final key in draft['groups']?.keys ?? []) {
                        draft['layouts']?.remove(key);
                      }
                      draft.remove('groups');
                      draft.remove('placements');
                      draft.remove('orders');
                    });
                    send('surface_review');
                  },
            child: const Text('Reset groups and order'),
          ),
      ],
    );
  }

  Iterable<Widget> orderEditors() sync* {
    final groups = result['childOrders'] as Data? ?? {};
    final orders = draft['orders'] as Data? ?? {};
    for (final parent in <String>{...groups.keys, ...orders.keys}) {
      final source = groups[parent] as List? ?? [];
      final keys = orders[parent] as List? ?? source;
      final stale = !setEquals(keys.toSet(), source.toSet());

      void update(List next) => edit(() {
        if (listEquals(next, source)) {
          orders.remove(parent);
        } else {
          orders[parent] = next;
        }
        if (orders.isEmpty) {
          draft.remove('orders');
        } else {
          draft['orders'] = orders;
        }
      });

      Widget move(int index, int offset) {
        final key = keys[index];
        final target = index + offset;
        final label = 'Move $key ${offset < 0 ? "earlier" : "later"}';
        return moveButton(
          label,
          offset < 0 ? Icons.arrow_upward : Icons.arrow_downward,
          busy || target < 0 || target >= keys.length
              ? null
              : () {
                  final next = List.of(keys)..removeAt(index);
                  next.insert(target, key);
                  update(next);
                  final step = target == 0
                      ? 1
                      : target == keys.length - 1
                      ? -1
                      : offset;
                  final focus =
                      fields['Move $key ${step < 0 ? "earlier" : "later"}'];
                  WidgetsBinding.instance.addPostFrameCallback((_) {
                    if (mounted && focus?.context != null)
                      focus?.requestFocus();
                  });
                },
          key: ValueKey(label),
          focusNode: fields.putIfAbsent(
            label,
            () => FocusNode(debugLabel: label),
          ),
        );
      }

      yield Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Order · ${parent == "@root" ? "Root" : parent}',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          if (stale)
            const Text("Children changed. Reset to use source order.")
          else
            for (var i = 0; i < keys.length; i++)
              Row(
                key: ValueKey(keys[i]),
                children: [
                  Expanded(child: Text('${i + 1} · ${keys[i]}')),
                  move(i, -1),
                  move(i, 1),
                ],
              ),
          TextButton(
            onPressed: busy || !orders.containsKey(parent)
                ? null
                : () => update(source),
            child: const Text('Reset order'),
          ),
        ],
      );
    }
  }

  Widget token(String name) {
    final tokens = draft['tokens'] as Data;
    final inherited = result["inheritedTokens"][name];
    final sample = color(tokens[name] ?? inherited);
    return TextFormField(
      key: ValueKey(name),
      focusNode: fields.putIfAbsent(name, () => FocusNode()),
      readOnly: busy,
      initialValue: tokens[name] ?? '',
      decoration: InputDecoration(
        labelText: name,
        hintText: inherited ?? 'Inherited',
        suffixIcon: sample == null ? null : Icon(Icons.circle, color: sample),
      ),
      onChanged: (value) => edit(() {
        if (value.trim().isEmpty) {
          tokens.remove(name);
        } else {
          tokens[name] = value.trim();
        }
      }),
    );
  }

  void setField(String id, String property, String value) => edit(() {
    final overrides = draft['fields'] ??= <String, dynamic>{};
    final changes = overrides[id] ??= <String, dynamic>{};
    if (value.trim().isEmpty) {
      changes.remove(property);
      if (changes.isEmpty) overrides.remove(id);
    } else {
      changes[property] = value.trim();
    }
  });

  Iterable<Widget> fieldEditors() sync* {
    final defaults = result['fieldDefaults'] as Data? ?? {};
    for (final id in <String>{...defaults.keys, ...?draft['fields']?.keys}) {
      final original = defaults[id] as Data? ?? {};
      final settings = draft['fields']?[id] as Data? ?? {};
      yield Text(id, style: Theme.of(context).textTheme.titleMedium);
      for (final prop in ['label', 'hint']) {
        final key = 'field:$id:$prop';
        yield TextFormField(
          key: ValueKey(key),
          focusNode: fields.putIfAbsent(key, () => FocusNode()),
          readOnly: busy,
          initialValue: settings[prop] ?? '',
          decoration: InputDecoration(
            labelText: '$prop · $id',
            hintText: original[prop] ?? 'Inherited',
          ),
          onChanged: (value) => setField(id, prop, value),
        );
      }
      if (settings['control'] != null ||
          ['text', 'textarea'].contains(original['control'])) {
        final key = 'field:$id:control';
        yield DropdownButtonFormField<String>(
          key: ValueKey(key),
          focusNode: fields.putIfAbsent(key, () => FocusNode()),
          initialValue: settings['control'] ?? '',
          isExpanded: true,
          decoration: InputDecoration(labelText: 'control · $id'),
          items: [
            DropdownMenuItem(
              value: '',
              child: Text('Inherit (${original["control"] ?? "missing"})'),
            ),
            const DropdownMenuItem(value: 'text', child: Text('Text')),
            const DropdownMenuItem(value: 'textarea', child: Text('Text area')),
          ],
          onChanged: busy
              ? null
              : (value) => setField(id, 'control', value ?? ''),
        );
      }
    }
  }

  Widget preview(Data node, Color ink) {
    final children = (node['children'] as List).cast<Data>();
    final row = node['kind'] == 'row';
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        border: Border.all(color: ink.withAlpha(95)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            [node['kind'], node['key']].whereType<String>().join(' · '),
            style: TextStyle(color: ink, fontWeight: FontWeight.bold),
          ),
          for (final field in node['fields'] ?? [])
            Text(
              [
                field['label'],
                field['control'],
                if (field['nullable'] == true)
                  field['required'] == true
                      ? 'value or None'
                      : 'default, value or None',
                field['hint'],
                if (field['bounds'] != null)
                  "${field['bounds']['requirement']}${field['control'] == 'currency' ? ' cents' : ''}",
              ].whereType<String>().join(' · '),
              style: TextStyle(color: ink),
            ),
          if (children.isNotEmpty)
            Wrap(
              direction: row ? Axis.horizontal : Axis.vertical,
              spacing: 8,
              runSpacing: 8,
              children: [for (final child in children) preview(child, ink)],
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final model = result['model'];
    final tokens = model['tokens'];
    final names = <String>{
      ...result['inherited'].keys,
      ...?draft['layouts']?.keys,
    };
    final controls = KeyedSubtree(
      key: ValueKey((resetCount, jsonEncode(result['style']))),
      child: Column(
        spacing: 16,
        children: [
          layout(),
          for (final name in names) layout(name),
          ...orderEditors(),
          if (result['placementChoices'] case final Data choices)
            if ((choices['parents'] as Data).isNotEmpty ||
                draft.containsKey('placements') ||
                draft.containsKey('groups'))
              placementEditor(choices),
          ...fieldEditors(),
          const Text('Clear a token to inherit its value from surface.json.'),
          for (final name in result['tokenNames']) token(name),
        ],
      ),
    );
    final review = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        const Text('Reviewed structure'),
        Container(
          padding: const EdgeInsets.all(14),
          color: color(tokens['paper']) ?? Colors.white,
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: preview(model['root'], color(tokens['ink']) ?? Colors.black),
          ),
        ),
        Text(result['styleFile'] ?? 'surface.style.json'),
        SelectableText(
          dirty ? 'Unreviewed edits' : result['diff'],
          style: const TextStyle(fontFamily: 'monospace'),
        ),
      ],
    );
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.keyS, control: true): () =>
            send('surface_review'),
      },
      child: Scaffold(
        body: SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Wrap(
                  spacing: 12,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      model['title'],
                      style: Theme.of(context).textTheme.headlineSmall,
                    ),
                    FilledButton(
                      onPressed: busy || (!dirty && result['ticket'] != null)
                          ? null
                          : () => send('surface_review'),
                      child: const Text('Review changes'),
                    ),
                    OutlinedButton(
                      onPressed: busy || dirty || result['ticket'] == null
                          ? null
                          : () => send('surface_save'),
                      child: const Text('Save'),
                    ),
                    for (final action in ['undo', 'redo'])
                      TextButton(
                        onPressed:
                            busy ||
                                dirty ||
                                result['ticket'] != null ||
                                result[action] != true
                            ? null
                            : () => send('surface_$action'),
                        child: Text('Review $action'),
                      ),
                    TextButton(
                      onPressed: busy || (!dirty && result['ticket'] == null)
                          ? null
                          : () => send('surface_reset'),
                      child: const Text('Discard draft'),
                    ),
                  ],
                ),
                Semantics(
                  liveRegion: true,
                  child: Text(
                    [
                      message,
                      result['warning'],
                    ].where((s) => s != '').join(' '),
                  ),
                ),
                const Divider(height: 28),
                Expanded(
                  child: AbsorbPointer(
                    absorbing: busy,
                    child: Focus(
                      autofocus: true,
                      skipTraversal: true,
                      child: LayoutBuilder(
                        builder: (context, size) {
                          if (size.maxWidth < 680)
                            return ListView(
                              children: [
                                review,
                                const Divider(height: 32),
                                controls,
                              ],
                            );
                          return Row(
                            children: [
                              SizedBox(
                                width: 300,
                                child: ListView(
                                  padding: const EdgeInsets.all(8),
                                  children: [controls],
                                ),
                              ),
                              const VerticalDivider(width: 36),
                              Expanded(child: ListView(children: [review])),
                            ],
                          );
                        },
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
