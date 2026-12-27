import 'package:flutter/foundation.dart' show mapEquals;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'projection.dart';
import 'visual_design.dart';

/// Only the selected input's presentation travels across a successful save.
/// A later review still requires the same standalone source revision.
typedef FieldUndo = ({
  VisualInput input,
  String revision,
  Data before,
  bool redo,
});

class FieldDraft {
  FieldDraft._(this.input, Data doc)
    : revision = doc['revision'],
      settings = doc['settings'],
      _overrides = doc['overrides'] {
    final name = input.name;
    final defaults = doc['defaults']['fields'][name];
    final field = (doc['fields'] as List).singleWhere((f) => f['name'] == name);
    inherited = {
      'label': field['record_label'] ?? defaults['label']['value'],
      'hint': defaults['hint']['value'],
      'rows': doc['preview_rows']?[name] ?? field['rows'],
    };
    initial = values = before;
  }

  final VisualInput input;
  final String revision, settings;
  final Data _overrides;
  late final Data inherited;
  late Data initial, values;
  FieldUndo? inverse;
  Data get before =>
      _overrides['fields']?[input.name] ?? const <String, dynamic>{};
  Data get presentation => {...inherited, ...values};
  bool get dirty => !mapEquals(values, initial);
  bool get matchesDisk => mapEquals(values, before);

  void resume(Data staged) {
    final request = staged['request'];
    if (request['target'] != input.target ||
        request['control'] != input.control ||
        request['revision'] != revision) {
      throw const FormatException(
        'This staged field changed on disk. Compare the draft with disk before editing.',
      );
    }
    initial = values = request['values'];
  }

  static FieldDraft read(VisualInput input, Data doc) {
    const changed = FormatException(
      'This input is no longer editable here. Refresh the canvas and check its Python and presentation.',
    );
    final names = input.tool.split(':');
    final module = names.first.split('/').last;
    if (names.length != 2 ||
        !module.endsWith('.py') ||
        doc['name'] != names.last ||
        doc['page'] != null ||
        doc['repair'] != null ||
        doc['source_only'] != null ||
        (doc['surfaces'] as List?)?.isNotEmpty == true ||
        doc['settings'] !=
            '${module.substring(0, module.length - 3)}.hug.toml' ||
        doc['revision'] is! String ||
        doc['revision'].isEmpty ||
        doc['overrides'] is! Data ||
        doc['fields'] is! List ||
        doc['defaults']?['fields']?[input.name]?['label']?['value']
            is! String) {
      throw changed;
    }
    final fields = (doc['fields'] as List).where(
      (f) => f['name'] == input.name,
    );
    if (fields.length != 1 || fields.single['control'] != input.control)
      throw changed;
    return FieldDraft._(input, doc);
  }

  // Preserve every unrelated override, including other properties of the same
  // input. Rendering facts, layout edits and samples are never submitted.
  Data get payload {
    final overrides = <String, dynamic>{..._overrides};
    final fields = <String, dynamic>{...?_overrides['fields']};
    if (values.isEmpty) {
      fields.remove(input.name);
    } else {
      fields[input.name] = values;
    }
    if (fields.isEmpty) {
      overrides.remove('fields');
    } else {
      overrides['fields'] = fields;
    }
    return {
      'target': input.target,
      'revision': revision,
      'overrides': overrides,
    };
  }
}

class VisualFieldEditor extends StatefulWidget {
  const VisualFieldEditor({
    super.key,
    required this.draft,
    required this.preview,
    required this.request,
    required this.confirm,
    required this.onSaved,
    required this.close,
    this.stage,
  });

  final FieldDraft draft;
  final Widget Function(Data presentation) preview;
  final Request request;
  final Future<bool> Function(String? diff) confirm;
  final Future<void> Function(FieldUndo) onSaved;
  final VoidCallback close;
  final VoidCallback? stage;

  @override
  State<VisualFieldEditor> createState() => _VisualFieldEditorState();
}

class _VisualFieldEditorState extends State<VisualFieldEditor> {
  FieldDraft get draft => widget.draft;
  final past = <Data>[], future = <Data>[];
  int generation = 0;
  bool busy = false, committed = false;
  String? editing, problem;

  @override
  void initState() {
    super.initState();
    if (draft.dirty) past.add(draft.initial);
  }

  void edit(String key, Object? value, {bool reset = false}) {
    if (busy || committed) return;
    final next = {...draft.values};
    if (reset ||
        value == draft.inherited[key] ||
        value == null ||
        (key == 'hint' && value == '')) {
      next.remove(key);
    } else {
      next[key] = value;
    }
    if (mapEquals(next, draft.values)) return;
    setState(() {
      if (reset || key == 'rows' || editing != key) {
        past.add(draft.values);
        if (past.length > 60) past.removeAt(0);
      }
      future.clear();
      if (reset) generation++;
      editing = reset ? null : key;
      draft.values = next;
    });
  }

  void restore(List<Data> from, List<Data> to) {
    if (busy || committed || from.isEmpty) return;
    setState(() {
      to.add(draft.values);
      draft.values = from.removeLast();
      editing = null;
      generation++;
    });
  }

  Future<void> leave() async {
    if (busy) return;
    if (committed) {
      Navigator.of(context).pop();
      return;
    }
    if (!draft.dirty || await widget.confirm(null)) {
      if (mounted) widget.close();
    }
  }

  Future<void> review() async {
    if (busy || committed || !draft.dirty) return;
    if (widget.stage case final stage?) {
      stage();
      return;
    }
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      final payload = draft.payload;
      final reply = await widget.request({'op': 'review', ...payload});
      if (!mounted) return;
      final diff = reply['diff'], digest = reply['digest'];
      if (diff is! String ||
          diff.isEmpty ||
          digest is! String ||
          digest.isEmpty) {
        throw const FormatException(
          'No field changes were available to review.',
        );
      }
      if (!await widget.confirm(diff) || !mounted) return;
      final response = await widget.request({
        'op': 'save',
        ...payload,
        'digest': digest,
      });
      if (!mounted) return;
      // A write may have succeeded even if re-opening the source now fails.
      // Never replay that request against the previous module.
      committed = true;
      final saved = FieldDraft.read(draft.input, response);
      if (!mapEquals(saved.before, draft.values)) {
        throw const FormatException('The field changed after the save.');
      }
      final inverse = draft.inverse;
      await widget.onSaved((
        input: draft.input,
        revision: saved.revision,
        before: draft.before,
        redo:
            inverse != null &&
            !inverse.redo &&
            mapEquals(inverse.before, draft.values),
      ));
    } catch (e) {
      if (mounted) {
        problem = committed
            ? 'The save returned but the module could not be verified. Close the canvas and check the saved files.'
            : e is FormatException
            ? e.message
            : 'Could not confirm the edit. Check the files before trying again.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget property(String key, String label) => TextFormField(
    key: ValueKey('$generation/$key'),
    initialValue: draft.presentation[key] ?? '',
    decoration: InputDecoration(
      labelText: label,
      suffixIcon: !draft.values.containsKey(key)
          ? null
          : IconButton(
              tooltip: 'Reset $label',
              icon: const Icon(Icons.restart_alt),
              onPressed: () => edit(key, null, reset: true),
            ),
    ),
    readOnly: busy || committed,
    autofillHints: null,
    onChanged: (value) => edit(key, value),
  );

  Widget controls() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    mainAxisSize: MainAxisSize.min,
    spacing: 14,
    children: [
      Text('Field presentation', style: Theme.of(context).textTheme.titleLarge),
      Text(draft.input.name, style: Theme.of(context).textTheme.titleMedium),
      Text('Applies to this function wherever it uses ${draft.settings}.'),
      property('label', 'Field label'),
      property('hint', 'Field hint'),
      if (const {'text', 'nullable_text'}.contains(draft.input.control))
        DropdownButtonFormField<int>(
          key: ValueKey('$generation/rows'),
          initialValue: draft.values['rows'] ?? 1,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Text rows'),
          items: [
            for (var n = 1; n <= 40; n++)
              DropdownMenuItem(
                value: n,
                child: Text(n == 1 ? 'Automatic' : '$n'),
              ),
          ],
          onChanged: busy || committed
              ? null
              : (n) => edit('rows', n == 1 ? null : n),
        ),
      if (problem != null)
        Semantics(
          liveRegion: true,
          child: Text(
            problem!,
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ),
      if (!committed)
        FilledButton(
          onPressed: busy || !draft.dirty ? null : review,
          child: Text(
            widget.stage == null ? 'Review field change' : 'Apply to draft',
          ),
        ),
      Text(
        widget.stage == null
            ? 'Simulated inputs only. Python and the layout stay unchanged.'
            : 'Review shared fields and layout together before saving. Applying to the draft writes no files.',
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final preview = widget.preview(draft.presentation);
    return PopScope<int>(
      canPop: false,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) leave();
      },
      child: CallbackShortcuts(
        bindings: {
          for (final meta in [false, true]) ...{
            SingleActivator(
              LogicalKeyboardKey.keyS,
              control: !meta,
              meta: meta,
            ): review,
            SingleActivator(
              LogicalKeyboardKey.keyZ,
              control: !meta,
              meta: meta,
            ): () =>
                restore(past, future),
            SingleActivator(
              LogicalKeyboardKey.keyZ,
              control: !meta,
              meta: meta,
              shift: true,
            ): () =>
                restore(future, past),
          },
        },
        child: Scaffold(
          appBar: AppBar(
            leading: IconButton(
              tooltip: committed ? 'Close canvas' : 'Back to layout',
              onPressed: busy ? null : leave,
              icon: const Icon(Icons.arrow_back),
            ),
            title: Text(draft.input.tool, overflow: TextOverflow.ellipsis),
            actions: [
              IconButton(
                tooltip: 'Undo input edit',
                onPressed: busy || committed || past.isEmpty
                    ? null
                    : () => restore(past, future),
                icon: const Icon(Icons.undo),
              ),
              IconButton(
                tooltip: 'Redo input edit',
                onPressed: busy || committed || future.isEmpty
                    ? null
                    : () => restore(future, past),
                icon: const Icon(Icons.redo),
              ),
            ],
            bottom: busy
                ? const PreferredSize(
                    preferredSize: Size.fromHeight(4),
                    child: LinearProgressIndicator(),
                  )
                : null,
          ),
          body: SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: LayoutBuilder(
                builder: (context, bounds) => bounds.maxWidth >= 830
                    ? Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 18,
                        children: [
                          Expanded(child: preview),
                          SizedBox(
                            width: 300,
                            child: SingleChildScrollView(child: controls()),
                          ),
                        ],
                      )
                    : SingleChildScrollView(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          spacing: 14,
                          children: [
                            controls(),
                            SizedBox(height: 620, child: preview),
                          ],
                        ),
                      ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
