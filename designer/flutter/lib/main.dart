import 'dart:convert';

import 'package:flutter/semantics.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'controls.dart';
import 'new_function.dart';
import 'projection.dart';
import 'pipe.dart' if (dart.library.js_interop) 'browser.dart' as bridge;

const blue = Color(0xff245c90);
const ink = Color(0xff153b60);
const muted = Color(0xff46627a);
const line = Color(0xffd0dfed);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final semantics = SemanticsBinding.instance.ensureSemantics();
  AppLifecycleListener(onDetach: semantics.dispose);
  runApp(Studio(request: bridge.request));
}

class Studio extends StatelessWidget {
  const Studio({super.key, required this.request});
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
    home: Editor(request: request),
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
  bool get dirty =>
      doc != null && jsonEncode(draft) != jsonEncode(doc!['overrides']);

  @override
  void initState() {
    super.initState();
    load();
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
    doc = next;
    draft = next == null ? {} : copy(next['overrides']);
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
    await open(target: target, refresh: refresh);
  });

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
      final result = await call({'op': refresh ? 'rescan' : 'project'});
      canCreate = result['can_create'] == true;
      targets = (result['targets'] as List).cast<Data>();
      if (!targets.any((t) => t['target'] == selected)) {
        final available = targets.where((t) => (t['surfaces'] as List).isEmpty);
        selected = (available.firstOrNull ?? targets.firstOrNull)?['target'];
      }
    } else {
      selected = target;
    }
    install(null);
    if (selected == null) return;
    final result = await call({'op': 'open', 'target': selected});
    projection(result, result['overrides']);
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
    if (!dirty) return;
    final payload = {
      'target': selected,
      'revision': doc!['revision'],
      'overrides': copy(draft),
    };
    final result = await call({...payload, 'op': 'review'});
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
    final previous = copy(doc!['overrides']);
    final saved = await call({
      ...payload,
      'op': 'save',
      'digest': result['digest'],
    });
    install(saved);
    history.add(previous);
    notice = 'Saved ${saved['settings']}. Undo prepares a draft for review.';
  });

  Widget property(String label, String key, {String? field}) {
    final defaults = doc!['defaults'];
    final fallback = field == null
        ? defaults['button']['value']
        : defaults['fields'][field][key]['value'] ?? '';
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
            : IconButton(
                tooltip: 'Reset $label',
                onPressed: busy
                    ? null
                    : () => change(null, (d) => write(d, field, key, null)),
                icon: const Icon(Icons.restart_alt, size: 20),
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

  void write(Data data, String? field, String key, String? value) {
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
    child: child,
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

  Widget settings() {
    final names = orderOf(doc!, draft);
    final explanations = {
      for (final field in (doc!['fields'] as List).cast<Data>())
        if (field['type'] == null) field['name']: field['reason'],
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
                IconButton(
                  tooltip: 'Move $name up',
                  onPressed: busy || index == 0 ? null : () => move(index, -1),
                  icon: const Icon(Icons.arrow_upward, size: 18),
                ),
                IconButton(
                  tooltip: 'Move $name down',
                  onPressed: busy || index == names.length - 1
                      ? null
                      : () => move(index, 1),
                  icon: const Icon(Icons.arrow_downward, size: 18),
                ),
              ],
            ),
            if (explanations[name] case final String reason)
              Text(reason, style: const TextStyle(color: muted)),
            property('Label for $name', 'label', field: name),
            property('Hint for $name', 'hint', field: name),
          ],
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
      const Text(
        'Sample inputs only. Preview never runs your Python.',
        style: TextStyle(color: muted),
      ),
    ],
  );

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
        IconButton(
          tooltip: 'Refresh from disk',
          onPressed: busy ? null : () => load(refresh: true),
          icon: const Icon(Icons.refresh),
        ),
        IconButton(
          tooltip: 'Undo',
          onPressed: busy || history.isEmpty
              ? null
              : () => restore(history, future),
          icon: const Icon(Icons.undo),
        ),
        IconButton(
          tooltip: 'Redo',
          onPressed: busy || future.isEmpty
              ? null
              : () => restore(future, history),
          icon: const Icon(Icons.redo),
        ),
        FilledButton(
          onPressed: busy || !dirty ? null : review,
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

  @override
  Widget build(BuildContext context) => CallbackShortcuts(
    bindings: {
      const SingleActivator(LogicalKeyboardKey.keyS, control: true): review,
      const SingleActivator(LogicalKeyboardKey.keyS, meta: true): review,
    },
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
                if (targets.isNotEmpty)
                  Padding(
                    padding: EdgeInsets.symmetric(
                      horizontal: wide ? 28 : 12,
                      vertical: 18,
                    ),
                    child: Semantics(container: true, child: picker()),
                  ),
                if (doc != null)
                  if (wide && !tiny)
                    Expanded(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 28),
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
                else if (!busy && targets.isEmpty)
                  Padding(
                    padding: const EdgeInsets.all(24),
                    child: panel(
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        spacing: 14,
                        children: [
                          heading('Start with a Python function'),
                          const Text(
                            'Create a typed function here or add a Python file and refresh. For a full page with forms and tables, use hug design .',
                          ),
                          if (canCreate)
                            FilledButton.icon(
                              onPressed: create,
                              label: const Text('New function'),
                              icon: const Icon(Icons.add),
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
