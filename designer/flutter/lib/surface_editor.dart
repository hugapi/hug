import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'projection.dart';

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

  Future<void> send(String op) async {
    if (busy) return;
    if (op == "surface_save" && (dirty || result["ticket"] == null)) return;
    if (op == "surface_undo" && (dirty || result["ticket"] != null)) return;
    final focused = fields.values.where((node) => node.hasFocus).firstOrNull;
    setState(() => busy = true);
    try {
      final next = await widget.request({
        'op': op,
        if (op == 'surface_review') 'style': draft,
        if (op == 'surface_save') 'ticket': result['ticket'],
      });
      if (!mounted) return;
      result = next;
      draft = jsonDecode(jsonEncode(next['style']));
      dirty = false;

      message = op == 'surface_save'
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
        if (focused != null) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted && focused.context != null) focused.requestFocus();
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
      key: ValueKey(jsonEncode(result['style'])),
      child: Column(
        spacing: 16,
        children: [
          layout(),
          for (final name in names) layout(name),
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
        const Text('surface.style.json'),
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
                      onPressed: busy ? null : () => send('surface_review'),
                      child: const Text('Review changes'),
                    ),
                    OutlinedButton(
                      onPressed: busy || dirty || result['ticket'] == null
                          ? null
                          : () => send('surface_save'),
                      child: const Text('Save'),
                    ),
                    TextButton(
                      onPressed:
                          busy ||
                              dirty ||
                              result['ticket'] != null ||
                              result['undo'] != true
                          ? null
                          : () => send('surface_undo'),
                      child: const Text('Review undo'),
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
