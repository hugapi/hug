import 'dart:async';
import 'dart:convert';

import 'package:flutter/semantics.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'controls.dart';
import 'new_function.dart';
import 'projection.dart';
import 'publication.dart';

import 'surface_editor.dart';
import 'reset_button.dart';
import 'pages.dart';
import 'explorer.dart';
import 'launch_actions.dart';
import 'examples.dart';
import 'pipe.dart' if (dart.library.js_interop) 'browser.dart' as bridge;

const blue = Color(0xff245c90);
const ink = Color(0xff153b60);
const muted = Color(0xff46627a);
const line = Color(0xffd0dfed);

void main([List<String> args = const []]) {
  WidgetsFlutterBinding.ensureInitialized();
  final semantics = SemanticsBinding.instance.ensureSemantics();
  AppLifecycleListener(onDetach: semantics.dispose);
  runApp(
    Studio(request: bridge.request, publication: args.contains('publication')),
  );
}

class Studio extends StatelessWidget {
  const Studio({super.key, required this.request, this.publication = false});
  final bool publication;
  final Request request;

  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: 'hug studio',
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(
        seedColor: blue,
        primary: blue,
        surface: Colors.white,
      ),
      scaffoldBackgroundColor: const Color(0xfff3f7fc),
      fontFamily: 'Roboto',
      inputDecorationTheme: const InputDecorationTheme(
        border: OutlineInputBorder(),
        filled: true,
        fillColor: Colors.white,
      ),
    ),
    builder: (_, child) => LaunchStatus(child: child!),
    home: publication
        ? Publication(request: request)
        : Editor(request: request),
  );
}

class Editor extends StatefulWidget {
  const Editor({super.key, required this.request});
  final Request request;
  @override
  State<Editor> createState() => _EditorState();
}

Data copy(Data data) => jsonDecode(jsonEncode(data)) as Data;

class _EditorState extends State<Editor> {
  List<Data> targets = [];
  int? selected;
  Data? doc;
  Data draft = {};
  final history = <Data>[];
  final future = <Data>[];
  String? editing;
  String? problem;
  String? notice;
  int generation = 0;
  bool busy = false;
  bool canCreate = false;
  Data? get repair => doc?['repair'];
  Data get original =>
      repair == null ? doc!['overrides'] : {'fields': <String, dynamic>{}};
  bool get dirty => doc != null && jsonEncode(draft) != jsonEncode(original);
  bool get canReview {
    final issue = repair;
    if (issue == null) return dirty;
    return !changed &&
        (draft['fields'] as Data).length == (issue['stale'] as Data).length &&
        (issue['order'] == null || draft['order'] != null);
  }

  @override
  void initState() {
    super.initState();
    load();
    watch = Timer.periodic(const Duration(seconds: 2), (_) => checkFiles());
  }

  late final Timer watch;
  bool polling = false;
  Data project = {};
  bool changed = false;
  @override
  void dispose() {
    watch.cancel();
    super.dispose();
  }

  Future<void> checkFiles() async {
    final current = doc;
    if (current == null ||
        polling ||
        changed ||
        busy ||
        project['version'] == null ||
        ModalRoute.of(context)?.isCurrent != true)
      return;
    polling = true;
    try {
      final status = await call({'op': 'status', 'target': selected});
      if (mounted &&
          identical(current, doc) &&
          !busy &&
          (status['revision'] != current['revision'] ||
              status['example_revision'] != current['example_revision'])) {
        setState(() => changed = true);
      }
    } on FormatException catch (_) {
      if (mounted && identical(current, doc) && !busy)
        setState(() => changed = true);
    } catch (_) {
      // A transport failure is not evidence of a source edit.
    } finally {
      polling = false;
    }
  }

  Future<Data> call(Data request) async {
    final answer = await widget.request(request);
    if (answer['ok'] != true) {
      throw FormatException(
        answer['error'] ?? 'The editor refused the change.',
      );
    }
    return answer['result'] as Data;
  }

  Future<void> protect(Future<void> Function() work) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = notice = null;
    });
    try {
      await work();
    } on FormatException catch (e) {
      if (mounted) setState(() => problem = e.message);
    } catch (_) {
      if (mounted)
        setState(
          () => problem = 'Lost contact with hug studio. Check the files before trying again.',
        );
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void install(Data? next) {
    changed = false;
    doc = next;
    draft = next == null ? {} : copy(original);
    history.clear();
    future.clear();
    editing = null;
    generation++;
  }

  Future<bool> confirm(String title, Widget body, String action) async =>
      await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(title),
          scrollable: true,
          content: SizedBox(width: 560, child: body),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(action),
            ),
          ],
        ),
      ) ??
      false;

  Future<void> load({int? target, bool refresh = false}) => protect(() async {
    if (dirty &&
        !await confirm(
          'Discard the draft?',
          const Text('Changes since the last save will be lost.'),
          'Discard and open',
        ))
      return;
    if (!mounted) return;
    if (refresh && project['deferred'] == true) {
      final tree = await call({'op': 'project_tree', 'module': ''});
      if (tree['deferred'] == true) {
        project = {...tree, 'targets': <Data>[]};
        return;
      }
    }
    await open(target: target, refresh: refresh);
    if (mounted && project['deferred'] == true) {
      await browse();
      return;
    }
    if (mounted && pageDoc != null && !refresh) await pages(selected);
  });

  Future<void> browse({bool enterPage = true}) async {
    final pick = await explore(context, call, project);
    if (!mounted) return;
    if (pick == null && project['deferred'] == true) {
      final tree = await call({'op': 'project_tree', 'module': ''});
      if (tree['deferred'] == true) {
        project = {...tree, 'targets': <Data>[]};
        return;
      }
    }
    if (pick != null) selected = pick;
    await open();
    if (enterPage && mounted && pick != null && pageDoc != null)
      await pages(selected);
  }

  Future<void> startBlank() async {
    if (!canCreate || dirty || targets.isNotEmpty) return;
    final pick = await designModule(context, call, blankPlan(project));
    if (!mounted) return;
    if (pick != null) selected = pick;
    await open(refresh: true);
  }

  Future<void> openCanvas() async {
    final pick = await designModule(context, call, project['adaptive']);
    if (!mounted) return;
    if (pick != null) selected = pick;
    await open();
  }

  Data? pageDoc;
  Future<void> pages(int? target) async {
    if (dirty) return;
    await editPages(
      context,
      call,
      project,
      target: target,
      onSelected: (id) => selected = id,
    );
    if (mounted) await open(refresh: true);
  }

  Future<void> create() async {
    if (busy || !canCreate || dirty) return;
    final id = await newFunction(context, call);
    if (id == null || !mounted) return;
    await protect(() async {
      selected = id;
      await open();
      notice =
          'Created ${doc!['name']}. Replace raise NotImplementedError in ${targets.firstWhere((t) => t['target'] == id)['file']} with your Python, then refresh.';
    });
  }

  Future<void> open({int? target, bool refresh = false}) async {
    if (target == null) {
      final first = project.isEmpty;
      final result = await call({'op': refresh ? 'rescan' : 'project'});
      project = result;
      if (project['surface'] != null) {
        watch.cancel();
        return;
      }
      canCreate = result['can_create'] == true;
      targets = (result['targets'] as List).cast<Data>();
      if ((result['recovery'] as List?)?.isNotEmpty == true) {
        install(null);
        pageDoc = null;
        selected = null;
        targets = [];
        return;
      }
      final authored = targets.where(
        (t) => (t['surfaces'] as List).contains('page'),
      );
      if (first && !refresh && mounted && authored.isEmpty) {
        if (canDesign(project['adaptive'])) {
          await openCanvas();
          return;
        }
        if (project['adaptive'] != null && targets.length > 1) {
          await browse(enterPage: false);
          return;
        }
      }
      if (!targets.any((t) => t['target'] == selected)) {
        // Keep all page choices in the page editor, even when a helper
        // function appears before the first page in this module.
        final available = targets.where((t) => (t['surfaces'] as List).isEmpty);
        selected =
            (authored.firstOrNull ??
            available.firstOrNull ??
            targets.firstOrNull)?['target'];
      }
    } else {
      selected = target;
    }
    pageDoc = null;
    install(null);
    if (selected == null) return;
    var result = await call({'op': 'open', 'target': selected});
    result = {
      ...result,
      'file': targets.firstWhere((t) => t['target'] == selected)['file'],
    };
    if (result['page'] != null) {
      pageDoc = result;
      return;
    }
    if (result['repair'] == null) projection(result, result['overrides']);
    install(result);
  }

  void change(String? path, void Function(Data) edit) {
    if (busy) return;
    final next = copy(draft);
    edit(next);
    if (jsonEncode(next) == jsonEncode(draft)) return;
    setState(() {
      if (path == null || editing != path) {
        history.add(draft);
        if (history.length > 60) history.removeAt(0);
      }
      editing = path;
      if (path == null) generation++;
      future.clear();
      notice = problem = null;
      draft = next;
    });
  }

  void restore(List<Data> source, List<Data> destination) {
    if (busy || source.isEmpty) return;
    setState(() {
      destination.add(draft);
      draft = source.removeLast();
      generation++;
      editing = notice = problem = null;
    });
  }

  Future<void> review() => protect(() async {
    if (!canReview) return;
    final repairing = repair != null;
    final payload = {
      'target': selected,
      'revision': doc!['revision'],
      if (repairing) 'plan': copy(draft) else 'overrides': copy(draft),
    };
    final result = await call({
      ...payload,
      'op': repairing ? 'repair' : 'review',
      if (repairing) 'mode': 'review',
    });
    if (!mounted) return;
    final diff = result['diff'] as String;
    if (diff.isEmpty) {
      install(doc);
      notice = 'No changes on disk.';
      return;
    }
    final ok = await confirm(
      'Review ${doc!['settings']}',
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          const Text(
            'Only the presentation file will change. Python stays untouched.',
          ),
          const SizedBox(height: 16),
          ColoredBox(
            color: const Color(0xffedf5fc),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Semantics(
                label: diff,
                excludeSemantics: true,
                child: SelectableText(
                  diff,
                  style: const TextStyle(
                    color: ink,
                    fontFamily: 'monospace',
                    height: 1.5,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
      'Save changes',
    );
    if (!ok || !mounted) return;
    final previous = repairing ? null : copy(original);
    final saved = await call({
      ...payload,
      'op': repairing ? 'repair' : 'save',
      if (repairing) 'mode': 'save',
      'digest': result['digest'],
    });
    install(saved);
    if (previous == null) {
      notice = 'Saved ${saved['settings']}. The form now uses the new inputs.';
      return;
    }
    history.add(previous);
    notice = 'Saved ${saved['settings']}. Undo prepares a draft for review.';
  });

  Widget property(String label, String key, {String? field}) {
    final defaults = doc!['defaults'];
    final fallback = field == null
        ? (key == 'title' || key == 'button' ? defaults['button']['value'] : '')
        : (key == 'label'
                  ? (doc!['fields'] as List).firstWhere(
                      (f) => f['name'] == field,
                    )['record_label']
                  : null) ??
              defaults['fields'][field][key]['value'] ??
              '';
    final value = field == null ? draft[key] : draft['fields']?[field]?[key];
    final path = '$field/$key';
    return TextFormField(
      key: ValueKey('$generation/$path'),
      initialValue: value ?? fallback,
      readOnly: busy,
      autofillHints: null,
      decoration: InputDecoration(
        labelText: label,
        suffixIcon: value == null
            ? null
            : resetButton(
                tooltip: 'Reset $label',
                onPressed: busy
                    ? null
                    : () => change(null, (d) => write(d, field, key, null)),
                size: 20,
              ),
      ),
      onChanged: (text) => change(
        path,
        (d) => write(
          d,
          field,
          key,
          text == fallback || (key == "hint" && text.isEmpty) ? null : text,
        ),
      ),
    );
  }

  void write(Data data, String? field, String key, Object? value) {
    Data part = data;
    if (field != null) {
      final fields = data['fields'] ??= <String, dynamic>{};
      part = fields[field] ??= <String, dynamic>{};
    }
    if (value == null) {
      part.remove(key);
    } else {
      part[key] = value;
    }
    if (field != null && part.isEmpty) {
      final fields = data['fields'] as Data;
      fields.remove(field);
      if (fields.isEmpty) data.remove('fields');
    }
  }

  void move(int index, int delta) => change(null, (d) {
    final names = orderOf(doc!, d).toList();
    names.insert(index + delta, names.removeAt(index));
    if (jsonEncode(names) == jsonEncode(orderOf(doc!, {}))) {
      d.remove('order');
    } else {
      d['order'] = names;
    }
  });

  Widget panel(Widget child) => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(
      color: Colors.white,
      border: Border.all(color: line),
      borderRadius: BorderRadius.circular(18),
    ),
    child: Material(type: MaterialType.transparency, child: child),
  );

  Widget heading(String value) => Semantics(
    header: true,
    child: Text(
      value,
      style: const TextStyle(
        fontSize: 19,
        fontWeight: FontWeight.w600,
        color: ink,
      ),
    ),
  );

  Widget repairPanel(Data issue) {
    final stale = issue['stale'] as Data;
    final choices = draft['fields'] as Data;
    final order = issue['order'] as List?;
    final keepOrder = order?.length == (issue['fields'] as List).length;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: panel(
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            heading('Repair renamed inputs'),
            Text(
              'Choose where to move each saved setting in ${doc!['settings']}. Review the changes before saving. Python stays untouched.',
            ),
            for (final old in stale.keys) ...[
              Text('$old · ${(stale[old] as List).join(', ')}'),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final name in issue['candidates'] as List)
                    ChoiceChip(
                      label: Text('$old to $name'),
                      selected: choices[old] == name,
                      onSelected:
                          busy ||
                              (choices[old] != name &&
                                  choices.containsValue(name))
                          ? null
                          : (selected) => change(null, (d) {
                              if (selected) {
                                d['fields'][old] = name;
                              } else {
                                d['fields'].remove(old);
                              }
                            }),
                    ),
                ],
              ),
            ],
            if (order != null) ...[
              Text('Saved order: ${order.join(', ')}'),
              if (!keepOrder)
                const Text(
                  'The number of inputs changed. Use Python order to include every input.',
                ),
              Wrap(
                spacing: 8,
                children: [
                  for (final option in {
                    if (keepOrder) 'remap': 'Keep saved order',
                    'reset': 'Use Python order',
                  }.entries)
                    ChoiceChip(
                      label: Text(option.value),
                      selected: draft['order'] == option.key,
                      onSelected: busy
                          ? null
                          : (_) => change(null, (d) => d['order'] = option.key),
                    ),
                ],
              ),
            ],
            TextButton(
              onPressed: busy || !dirty
                  ? null
                  : () => setState(() {
                      draft = copy(original);
                      history.clear();
                      future.clear();
                      notice = problem = null;
                    }),
              child: const Text('Cancel repair'),
            ),
          ],
        ),
      ),
    );
  }

  Widget recovery() => panel(
    Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        heading('Review interrupted saves'),
        const Text(
          'Wait for active saves to finish. Stop other writers, apps and automatic reload. Back up the entire project privately, including hidden files.',
        ),
        const Text(
          'Check these project-relative names in your file manager. Never follow links, execute commands or automatically replay recovery files.',
        ),
        for (final name in project['recovery'])
          SelectionArea(
            child: Text(
              jsonEncode(name).replaceAllMapped(
                RegExp(r'[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]'),
                (match) =>
                    '\\u${match[0]!.codeUnitAt(0).toRadixString(16).padLeft(4, "0")}',
              ),
            ),
          ),
        const Text(
          'Compare temporary files to Python and TOML in the same folder. A temporary name does not identify the destination or the newest copy.',
        ),
        const Text(
          'For grouped saves, compare all affected modules with trusted history. Treat review.json as a clue. Compare .old, .new and .retracted versions in a separate copy.',
        ),
        const Text(
          'After reconciling every affected file, move the markers out of the project. Keep your backup. Refresh from disk to check again.',
        ),
      ],
    ),
  );
  Widget settings() {
    final names = orderOf(doc!, draft);
    final explanations = {
      for (final field in (doc!['fields'] as List).cast<Data>())
        field['name']: field,
    };
    return panel(
      Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          heading('Presentation'),
          property('Form title', 'title'),
          property('Button caption', 'button'),
          for (final (index, name) in names.indexed) ...[
            const Divider(height: 1, color: line),
            Row(
              children: [
                Expanded(
                  child: Text(
                    name,
                    style: const TextStyle(
                      color: ink,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
                moveButton(
                  'Move $name up',
                  Icons.arrow_upward,
                  busy || index == 0 ? null : () => move(index, -1),
                ),
                moveButton(
                  'Move $name down',
                  Icons.arrow_downward,
                  busy || index == names.length - 1
                      ? null
                      : () => move(index, 1),
                ),
              ],
            ),
            if (explanations[name] case final Data field) ...[
              if (field['reason'] case final String reason)
                Text(reason, style: const TextStyle(color: muted)),
              if (field['type'] != null)
                Text(
                  "${field['type']} · ${field['control']}",
                  style: const TextStyle(color: muted),
                ),
              if (field['bounds'] != null)
                Text(
                  "Declared bounds  ${jsonEncode(field['bounds']['limits'])}",
                ),
              if (field['validation'] != null)
                Text("Validation  ${field['validation']}"),
              if (field['control'] == 'text' ||
                  field['control'] == 'nullable_text')
                DropdownButtonFormField<int>(
                  key: ValueKey('rows/$generation/$name'),
                  initialValue: draft['fields']?[name]?['rows'] ?? 1,
                  decoration: InputDecoration(labelText: 'Rows for $name'),
                  items: [
                    for (int i = 1; i <= 40; i++)
                      DropdownMenuItem(
                        value: i,
                        child: Text(i == 1 ? 'Automatic' : '$i'),
                      ),
                  ],
                  onChanged: busy
                      ? null
                      : (n) => change(
                          null,
                          (d) => write(d, name, 'rows', n == 1 ? null : n),
                        ),
                ),
            ],
            property('Label for $name', 'label', field: name),
            property('Hint for $name', 'hint', field: name),
          ],
          const Divider(),
          heading('Result'),
          property('Result label', 'result_label'),
          property('Result hint', 'result_hint'),
          CheckboxListTile(
            title: const Text('Wrap result text'),
            value: draft['wrap_result'] ?? true,
            onChanged: busy
                ? null
                : (v) => change(
                    null,
                    (d) =>
                        write(d, null, 'wrap_result', v == true ? null : false),
                  ),
          ),
          Text(
            'Changes save to ${doc!['settings']}',
            style: const TextStyle(color: muted),
          ),
        ],
      ),
    );
  }

  Widget canvas() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    mainAxisSize: MainAxisSize.min,
    spacing: 14,
    children: [
      Row(
        children: [
          const Icon(Icons.visibility_outlined, color: blue, size: 20),
          const SizedBox(width: 8),
          heading('Preview'),
        ],
      ),
      panel(
        HugForm(
          key: ValueKey('$generation-$selected'),
          form: projection(doc!, draft),
          inert: true,
          submit: (_) => throw StateError('A preview cannot submit.'),
        ),
      ),
      const Text(previewNotice, style: TextStyle(color: muted)),
    ],
  );

  Widget toolbarAction(String label, IconData icon, VoidCallback? activate) =>
      Tooltip(
        message: label,
        excludeFromSemantics: true,
        child: Semantics(
          label: label,
          button: true,
          enabled: activate != null,
          excludeSemantics: true,
          onTap: activate,
          child: IconButton(onPressed: activate, icon: Icon(icon)),
        ),
      );

  Future<void> showPanels() async {
    if (busy || ModalRoute.of(context)?.isCurrent != true) return;
    final catalog = call({'op': 'extensionpanels'}).catchError(
      (Object _) => <String, dynamic>{'warning': true, 'panels': []},
    );
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Extension panels'),
        content: SizedBox(
          width: 520,
          child: FutureBuilder<Data>(
            future: catalog,
            builder: (context, result) {
              if (result.connectionState != ConnectionState.done) {
                return const LinearProgressIndicator();
              }
              const warning = Text(
                'Some panels are unavailable. Run hug extensions check.',
              );
              final data = result.data;
              if (data == null || data['panels'] is! List) return warning;
              final panels = data['panels'] as List;
              return SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (data['warning'] == true)
                      warning
                    else if (panels.isEmpty)
                      const Text('No extension panels installed.'),
                    for (final panel in panels)
                      if (panel case [String title, String body]) ...[
                        const SizedBox(height: 12),
                        Text(
                          title,
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const SizedBox(height: 6),
                        // A disabled web textarea can expose an empty value.
                        // Give readers the same static text as the canvas.
                        Semantics(
                          container: true,
                          label: body,
                          excludeSemantics: true,
                          child: SelectableText(body),
                        ),
                      ] else
                        warning,
                  ],
                ),
              );
            },
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  Widget toolbar(double width) {
    const logo = Text.rich(
      TextSpan(
        text: 'hug ',
        style: TextStyle(
          color: blue,
          fontWeight: FontWeight.bold,
          fontSize: 24,
          letterSpacing: -0.5,
        ),
        children: [
          TextSpan(
            text: 'studio',
            style: TextStyle(fontWeight: FontWeight.w400, color: ink),
          ),
        ],
      ),
    );
    final actions = Wrap(
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (canDesign(project['adaptive']))
          TextButton.icon(
            onPressed: busy || dirty ? null : () => protect(openCanvas),
            icon: const Icon(Icons.dashboard_outlined),
            label: const Text('Canvas'),
          ),
        if (canCreate ||
            project['adaptive'] != null ||
            project['deferred'] == true)
          TextButton.icon(
            onPressed: busy || dirty ? null : () => protect(browse),
            icon: const Icon(Icons.account_tree_outlined),
            label: const Text('Project'),
          ),
        if (project['version'] != null && repair == null)
          LaunchActions(
            call: call,
            target: selected,
            document: doc ?? pageDoc,
            dirty: dirty || changed,
            busy: busy,
          ),
        if (canCreate)
          TextButton.icon(
            onPressed: busy || dirty ? null : () => protect(() => pages(null)),
            icon: const Icon(Icons.dashboard_customize_outlined),
            label: const Text('New page'),
          ),
        if (repair == null &&
            (doc?['example_editable'] == true ||
                doc?['examples'] != null ||
                doc?['example_issues'] != null))
          TextButton.icon(
            onPressed: busy || dirty || changed
                ? null
                : () => protect(() async {
                    final view = Examples(call, selected!, doc!);
                    await Navigator.of(context)
                        .push(MaterialPageRoute(builder: (_) => view));
                    if (mounted) await open(target: selected);
                  }),
            icon: const Icon(Icons.science_outlined),
            label: const Text('Examples'),
          ),
        if (canCreate && targets.isNotEmpty)
          Tooltip(
            excludeFromSemantics: true,
            message: dirty
                ? 'Review or undo edits before creating another function.'
                : 'Create a typed Python function',
            child: TextButton.icon(
              onPressed: busy || dirty ? null : create,
              icon: const Icon(Icons.add),
              label: const Text('New function'),
            ),
          ),
        toolbarAction(
          'Extension panels (F8)',
          Icons.extension_outlined,
          busy ? null : showPanels,
        ),
        toolbarAction(
          'Refresh from disk',
          Icons.refresh,
          busy ? null : () => load(refresh: true),
        ),
        toolbarAction(
          'Undo',
          Icons.undo,
          busy || history.isEmpty ? null : () => restore(history, future),
        ),
        toolbarAction(
          'Redo',
          Icons.redo,
          busy || future.isEmpty ? null : () => restore(future, history),
        ),
        FilledButton(
          onPressed: busy || !canReview ? null : review,
          child: const Text('Review changes'),
        ),
      ],
    );
    return Container(
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(bottom: BorderSide(color: line)),
      ),
      padding: EdgeInsets.symmetric(
        horizontal: width >= 640 ? 28 : 12,
        vertical: 10,
      ),
      child: Wrap(
        alignment: WrapAlignment.spaceBetween,
        runSpacing: 8,
        spacing: 16,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Tooltip(
            message: 'embrace simplicity.',
            excludeFromSemantics: true,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Image.asset(
                  'logo.png',
                  width: 36,
                  height: 36,
                  excludeFromSemantics: true,
                ),
                const SizedBox(width: 9),
                logo,
              ],
            ),
          ),
          actions,
        ],
      ),
    );
  }

  Widget picker() => DropdownButtonFormField<int>(
    key: ValueKey('target-$selected-$generation-$busy'),
    initialValue: selected,
    isExpanded: true,
    decoration: const InputDecoration(
      labelText: 'Python function',
      prefixIcon: Icon(Icons.code),
    ),
    items: [
      for (final item in targets)
        DropdownMenuItem<int>(
          value: item['target'],
          child: Text(
            "${item['file']}  /  ${item['name']}",
            overflow: TextOverflow.ellipsis,
          ),
        ),
    ],
    onChanged: busy
        ? null
        : (value) {
            if (value != selected) load(target: value);
          },
  );

  Widget editorShortcuts({required Widget child}) => CallbackShortcuts(
    bindings: {
      const SingleActivator(LogicalKeyboardKey.f8): showPanels,
      const SingleActivator(LogicalKeyboardKey.keyS, control: true): review,
      const SingleActivator(LogicalKeyboardKey.keyS, meta: true): review,
    },
    child: Focus(
      autofocus: true,
      skipTraversal: true,
      includeSemantics: false,
      child: child,
    ),
  );

  @override
  Widget build(BuildContext context) => project['surface'] != null
      ? SurfaceEditor(initial: project['surface'], request: call)
      : project['library'] == true
      ? LibraryExplorer(request: call)
      : editorShortcuts(
          child: Scaffold(
            body: SafeArea(
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final width = constraints.maxWidth;
                  final wide = width >= 820;
                  final tiny = constraints.maxHeight < 420;
                  Widget scroll(Widget child) => SingleChildScrollView(
                    padding: const EdgeInsets.only(bottom: 22),
                    child: child,
                  );
                  final content = Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (tiny) toolbar(width),
                      if (busy) const LinearProgressIndicator(minHeight: 2),
                      if (changed)
                        Semantics(
                          liveRegion: true,
                          child: const Padding(
                            padding: EdgeInsets.all(8),
                            child: Text(
                              'Files changed on disk. Refresh from disk to review the latest source. Your draft is still here.',
                            ),
                          ),
                        ),
                      if (problem != null || notice != null)
                        Semantics(
                          liveRegion: true,
                          child: Container(
                            padding: const EdgeInsets.all(12),
                            color: problem != null
                                ? const Color(0xffffeee7)
                                : const Color(0xffdbf2ec),
                            child: Text(
                              problem ?? notice!,
                              style: TextStyle(
                                color: problem != null
                                    ? const Color(0xff8e2b10)
                                    : ink,
                              ),
                            ),
                          ),
                        ),
                      if ((project['recovery'] as List?)?.isNotEmpty == true)
                        if (wide && !tiny)
                          Expanded(child: scroll(recovery()))
                        else
                          recovery(),
                      if (project['deferred'] == true)
                        const Padding(
                          padding: EdgeInsets.all(20),
                          child: Text(
                            'Choose Project to browse modules. Full discovery starts only when you choose to edit.',
                          ),
                        ),
                      if (targets.isNotEmpty)
                        Padding(
                          padding: EdgeInsets.symmetric(
                            horizontal: wide ? 28 : 12,
                            vertical: 18,
                          ),
                          child: Semantics(container: true, child: picker()),
                        ),
                      if (pageDoc != null)
                        Padding(
                          padding: const EdgeInsets.all(24),
                          child: FilledButton.icon(
                            onPressed: busy
                                ? null
                                : () => protect(() => pages(selected)),
                            icon: const Icon(Icons.dashboard_outlined),
                            label: const Text('Edit page'),
                          ),
                        ),
                      if (repair != null)
                        if (wide && !tiny)
                          Expanded(child: scroll(repairPanel(repair!)))
                        else
                          repairPanel(repair!)
                      else if (doc != null)
                        if (wide && !tiny)
                          Expanded(
                            child: Padding(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 28,
                              ),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Expanded(flex: 3, child: scroll(canvas())),
                                  const SizedBox(width: 24),
                                  Expanded(flex: 2, child: scroll(settings())),
                                ],
                              ),
                            ),
                          )
                        else
                          Padding(
                            padding: const EdgeInsets.symmetric(horizontal: 12),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              spacing: 20,
                              children: [canvas(), settings()],
                            ),
                          )
                      else if (!busy &&
                          targets.isEmpty &&
                          project['deferred'] != true &&
                          problem == null &&
                          (project['recovery'] as List? ?? []).isEmpty)
                        Padding(
                          padding: const EdgeInsets.all(24),
                          child: panel(
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              spacing: 14,
                              children: [
                                heading(
                                  canCreate
                                      ? 'Start an application'
                                      : 'Start with a Python function',
                                ),
                                if (canCreate) ...[
                                  const Text(
                                    'Arrange content on a blank canvas or start with a typed Python function. Review the files before saving.',
                                  ),
                                  Wrap(
                                    spacing: 12,
                                    runSpacing: 8,
                                    children: [
                                      FilledButton.icon(
                                        onPressed: () => protect(startBlank),
                                        label: const Text('Blank canvas'),
                                        icon: const Icon(
                                          Icons.dashboard_outlined,
                                        ),
                                      ),
                                      OutlinedButton.icon(
                                        onPressed: create,
                                        label: const Text('New function'),
                                        icon: const Icon(Icons.add),
                                      ),
                                    ],
                                  ),
                                ] else
                                  const Text(
                                    'Add a function to the Python file and refresh.',
                                  ),
                                const Text('Or try this in file.py'),
                                const SelectableText(
                                  'def double(amount: int) -> int:\n    return amount * 2',
                                  style: TextStyle(
                                    fontFamily: 'monospace',
                                    color: ink,
                                  ),
                                ),
                                TextButton.icon(
                                  onPressed: () => load(refresh: true),
                                  label: const Text('Refresh project'),
                                  icon: const Icon(Icons.refresh),
                                ),
                              ],
                            ),
                          ),
                        ),
                    ],
                  );
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (!tiny) toolbar(width),
                      Expanded(
                        child: Align(
                          alignment: Alignment.topCenter,
                          child: ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 1260),
                            child: wide && !tiny ? content : scroll(content),
                          ),
                        ),
                      ),
                    ],
                  );
                },
              ),
            ),
          ),
        );
}
