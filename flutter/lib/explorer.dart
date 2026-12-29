import 'dart:convert';
import 'dart:ui' show SemanticsRole;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart'
    show Clipboard, ClipboardData, LogicalKeyboardKey;
import 'package:material_ui/material_ui.dart';

part 'explorer_result.dart';
part 'explorer_rows.dart';
part 'object_workspace.dart';
part 'workflow_function.dart';
part 'adaptation.dart';
part 'catalog_picker.dart';
part 'launcher.dart';

typedef ExplorerData = Map<String, dynamic>;

class LibraryExplorer extends StatefulWidget {
  const LibraryExplorer({
    super.key,
    required this.inventory,
    required this.request,
  });

  final ExplorerData inventory;
  final Future<ExplorerData> Function(ExplorerData) request;

  @override
  State<LibraryExplorer> createState() => _LibraryExplorerState();
}

// A compositor can ignore a write even after Flutter accepted the request.
// Never read back the user's clipboard to decide what to show.
Future<String> _requestCopy(String text, {bool command = false}) async {
  try {
    await Clipboard.setData(ClipboardData(text: text));
    return command
        ? 'Copy requested. Check the pasted command before running it.'
        : 'Copy requested. Check the pasted text.';
  } catch (_) {
    return 'Clipboard unavailable. Select the text to copy it manually.';
  }
}

Future<void> _copyText(
  BuildContext context,
  String text, {
  bool command = false,
}) async {
  final status = await _requestCopy(text, command: command);
  if (context.mounted) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(status)));
  }
}

// Chromium exposes SelectableText as an empty disabled editor. Preserve
// selection while exposing the actual content to the browser accessibility tree.
Widget _readable(String text, {TextStyle? style, int? headingLevel}) => kIsWeb
    ? Semantics(
        container: true,
        headingLevel: headingLevel,
        child: SelectionArea(child: Text(text, style: style)),
      )
    : Semantics(
        headingLevel: headingLevel,
        child: SelectableText(text, style: style),
      );

mixin _ParameterFields<T extends StatefulWidget> on State<T> {
  final arguments = <String, TextEditingController>{};
  final inputs = <String, FocusNode>{};
  bool busy = false;
  ({String source, String text})? kept;
  void _edited() {}
  void _disposeFields() {
    for (final field in arguments.values) {
      field.dispose();
    }
    arguments.clear();
    for (final node in inputs.values) {
      node.dispose();
    }
    inputs.clear();
  }

  void _focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && node.context != null && node.canRequestFocus) {
        node.requestFocus();
      }
    });
  }

  // AT-SPI needs a label on the icon. Chromium already uses the tooltip
  // as the accessible name and would announce both.
  Widget _iconAction({
    required String label,
    required IconData icon,
    required VoidCallback? onPressed,
  }) => IconButton(
    tooltip: label,
    icon: Icon(icon, semanticLabel: kIsWeb ? null : label),
    onPressed: onPressed,
  );

  // Check syntax on demand without changing the string sent to Python.
  void _checkJson(TextEditingController field, ExplorerData parameter) {
    String message;
    try {
      final value = jsonDecode(field.text);
      message = switch (parameter['kind']) {
        'VAR_POSITIONAL' when value is! List =>
          'Use a JSON array, such as ["one", "two"].',
        'VAR_KEYWORD' when value is! Map =>
          'Use a JSON object, such as {"count": 2}.',
        _ => 'Valid JSON syntax. Python checks the argument when you run.',
      };
    } on FormatException catch (error) {
      message =
          'Check JSON at character ${(error.offset ?? 0) + 1}. Use double quotes for strings and keys.';
    }
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(content: Text("${parameter['name']} · $message")),
      );
    _focus(inputs[parameter['name']]!);
  }

  Widget _field(ExplorerData p) {
    final name = p['name'] as String;
    final field = arguments[name]!;
    final control = p['control'];
    final type = switch (control) {
      'integer' => 'Integer',
      'number' => 'Number',
      'boolean' => 'True or false',
      'choice' => 'Choose one',
      'json' => switch (p['kind']) {
        'VAR_POSITIONAL' => 'JSON array of arguments, e.g. ["one", "two"]',
        'VAR_KEYWORD' => 'JSON object of keyword arguments, e.g. {"count": 2}',
        _ => 'JSON, e.g. [1, 2] or {"key": "value"}',
      },
      'auto' => 'JSON or plain text',
      'utf8' => 'Text encoded as UTF-8 bytes',
      _ => 'Text',
    };
    final fallback = p['default'] as String? ?? '';
    final hint = [
      type,
      if (p['required'] == true)
        'Required'
      else if (fallback.isEmpty || fallback == '...')
        'Optional · Leave blank for default'
      else
        'Optional · Default $fallback',
    ].join('  ·  ');
    final decoration = InputDecoration(
      labelText: name,
      helperText: hint,
      prefixIcon: kept == null || control == 'choice' || control == 'boolean'
          ? null
          : _iconAction(
              label: 'Replace $name with text from ${kept!.source}',
              icon: Icons.input,
              onPressed: busy
                  ? null
                  : () {
                      field.text = kept!.text;
                      _edited();
                      _focus(inputs[name]!);
                    },
            ),
      suffixIcon: control != 'json'
          ? null
          : _iconAction(
              label: 'Check JSON for $name',
              icon: Icons.data_object,
              onPressed: busy ? null : () => _checkJson(field, p),
            ),
      helperMaxLines: 4,
    );
    if (control == 'boolean' || control == 'choice') {
      final options = control == 'boolean'
          ? const {'true': 'True', 'false': 'False'}
          : {
              for (final value in (p['choices'] as List).cast<String>())
                if (value.isNotEmpty) value: value,
            };
      return DropdownButtonFormField<String>(
        key: ObjectKey(field),
        focusNode: inputs[name],
        decoration: decoration,
        initialValue: options.containsKey(field.text) ? field.text : '',
        items: [
          DropdownMenuItem(
            value: '',
            child: Text(
              p['required'] == true ? 'Choose a value' : 'Use default',
            ),
          ),
          for (final option in options.entries)
            DropdownMenuItem(
              value: option.key,
              child: Text(option.value, overflow: TextOverflow.ellipsis),
            ),
        ],
        isExpanded: true,
        onChanged: busy
            ? null
            : (value) {
                field.text = value!;
                _edited();
              },
      );
    }
    // Flutter web keeps hidden autofill copies of arguments after disposal.
    final input = TextField(
      autofillHints: null,
      controller: field,
      focusNode: inputs[name],
      readOnly: busy,
      onChanged: (_) => _edited(),
      decoration: decoration,
      keyboardType: switch (control) {
        'integer' || 'number' => TextInputType.numberWithOptions(
          signed: true,
          decimal: control == 'number',
        ),
        _ => TextInputType.multiline,
      },
      minLines: control == 'json' ? 2 : 1,
      maxLines: control == 'json' || control == 'auto' || control == 'text'
          ? 6
          : 1,
    );
    if (control != 'json' && control != 'auto') return input;
    return FocusTraversalGroup(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          input,
          TextButton.icon(
            icon: const Icon(Icons.table_rows_outlined),
            label: const Text('Edit as rows'),
            onPressed: busy
                ? null
                : () async {
                    final original = field.text;
                    final result = await showDialog<String>(
                      context: context,
                      builder: (_) => _ExplorerRows(name, original, p['kind']),
                    );
                    if (!mounted ||
                        arguments[name] != field ||
                        field.text != original) {
                      return;
                    }
                    if (result != null && result != original) {
                      field.text = result;
                      _edited();
                    }
                    _focus(inputs[name]!);
                  },
          ),
        ],
      ),
    );
  }
}

class _LibraryExplorerState extends State<LibraryExplorer>
    with _ParameterFields<LibraryExplorer> {
  final modules = TextEditingController();
  final symbols = TextEditingController();

  final moduleSearch = FocusNode();
  final symbolSearch = FocusNode();

  FocusNode? lastInput;
  final resultFocus = FocusNode(skipTraversal: true);
  final detail = ScrollController();
  late ExplorerData inventory = widget.inventory;
  late final catalog = (inventory['modules'] as List? ?? [])
      .cast<ExplorerData>()
      .toList();
  late final packages = {
    for (final item in catalog)
      if ((item['name'] as String).contains('.'))
        (item['name'] as String).split('.')..removeLast(),
  }.map((parts) => parts.join('.')).toSet();
  String package = '';
  String? kind;
  final recent = <String>[];
  final runs = <(String, String)>[];
  bool get external => inventory['external'] == true;
  String get title =>
      external ? 'Installed Python libraries' : 'Python standard library';
  ExplorerData? get selectedModule =>
      catalog.where((item) => item['name'] == module?['name']).firstOrNull;
  Map<String, int> get kinds => <String, int>{
    for (final type
        in catalog.map((item) => item['kind']).whereType<String>().toSet())
      type: catalog.where((item) => item['kind'] == type).length,
  };
  ExplorerData? module, symbol, output;

  bool runnableOnly = false;
  bool showDoc = true;
  String? error;

  // Editable examples use the same static descriptions as manual selection.
  static const examples = [
    ('math', 'sqrt', {'x': '144'}),
    ('datetime', 'date', {'year': '2024', 'month': '2', 'day': '29'}),
    ('statistics', 'mean', {'data': '[10, 20, 30]'}),
    ('collections', 'Counter', {'iterable': 'aba'}),
    ('pathlib', 'PurePath', {'args': '["reports", "trial.csv"]'}),
  ];

  bool _runnable(ExplorerData item) => (item['reason'] ?? '') == '';

  @override
  void initState() {
    super.initState();
    error = inventory['error'];
    final name = inventory['module'] as String? ?? '';
    if (name.isNotEmpty) {
      _describe(name, initial: inventory['symbol'] ?? '');
    }
  }

  void _clear() {
    _disposeFields();
    lastInput = null;
    symbol = output = null;
    error = null;
  }

  @override
  void dispose() {
    moduleSearch.dispose();
    symbolSearch.dispose();
    modules.dispose();
    symbols.dispose();
    resultFocus.dispose();
    detail.dispose();
    _clear();
    super.dispose();
  }

  Future<ExplorerData> _send(ExplorerData message) async {
    try {
      final response = await widget.request(message);
      if (message['action'] == 'save_adapt' && response['saved'] is String) {
        _remember((response['saved'] as String).split('.').first);
      }
      return response;
    } catch (_) {
      return {
        'error': 'Connection lost. Check the outcome before trying again.',
      };
    }
  }

  Future<void> _describe(
    String name, {
    String initial = '',
    Map<String, String> draft = const {},
  }) async {
    if (busy) return;
    setState(() {
      _clear();
      symbols.clear();
      runnableOnly = false;
      module = null;
      busy = true;
    });
    final reply = await _send({'action': 'describe', 'module': name});
    if (!mounted) return;
    setState(() {
      busy = false;
      if ((reply['error'] ?? '') != '') {
        error = reply['error'];
        _focus(moduleSearch);
        return;
      }
      module = reply;
      final children = (reply['children'] as List? ?? []).cast<ExplorerData>();
      if (children.isNotEmpty) {
        final known = {for (final entry in catalog) entry['name']};
        catalog.addAll(children.where((child) => known.add(child['name'])));
        packages.add(name);
      }
      recent.remove(name);
      recent.insert(0, name);
      if (recent.length > 5) recent.removeLast();
      if (initial.isNotEmpty) {
        final match = _symbols.where((s) => s['name'] == initial).firstOrNull;
        if (match != null) {
          _select(match);
          for (final entry in draft.entries) {
            arguments[entry.key]?.text = entry.value;
          }
        } else {
          error = 'No public symbol named $initial in $name.';
        }
      }
      if (inputs.isEmpty) _focus(symbolSearch);
    });
  }

  List<ExplorerData> get _symbols =>
      (module?['symbols'] as List? ?? []).cast<ExplorerData>();
  List<ExplorerData> get _parameters =>
      (symbol?['parameters'] as List? ?? []).cast<ExplorerData>();

  void _select(ExplorerData entry) {
    if (entry['name'] == symbol?['name'] &&
        entry['variant'] == symbol?['variant']) {
      if (inputs.isNotEmpty) _focus(inputs.values.first);
      return;
    }
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    // A method constructs a fresh instance. Carry forward only its visible
    // constructor arguments from the same class, never a previous result.
    final constructor = <String, String>{};
    if (const {'class', 'method', 'property'}.contains(entry['kind']) &&
        symbol != null &&
        entry['name'] != symbol!['name'] &&
        entry['name'].split('.').first == symbol!['name'].split('.').first) {
      for (final field in arguments.entries) {
        if (symbol!['kind'] != 'class' && !field.key.startsWith('new.')) {
          continue;
        }
        final key = symbol!['kind'] == 'class'
            ? field.key
            : field.key.substring(4);
        constructor[entry['kind'] == 'class' ? key : 'new.$key'] =
            field.value.text;
      }
    }
    _clear();
    symbol = entry;
    if (detail.hasClients) detail.jumpTo(0);
    if (!_runnable(entry)) return;
    for (final p in _parameters) {
      final node = FocusNode();
      node.addListener(() {
        if (node.hasFocus) lastInput = node;
      });
      inputs[p['name']] = node;
      final previous = constructor[p['name']];
      final compatible = switch (p['control']) {
        'boolean' => const {'true', 'false'}.contains(previous),
        'choice' => (p['choices'] as List).contains(previous),
        _ => true,
      };
      arguments[p['name']] = TextEditingController(
        text: compatible ? previous : null,
      );
    }
    if (inputs.isNotEmpty) _focus(inputs.values.first);
  }

  Future<bool> _confirmImport() async {
    final target = "${module!['name']}.${symbol!['name']}";
    final origin = selectedModule?['origin'] ?? module?['origin'];
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: Text('Run $target?'),
            content: SingleChildScrollView(
              child: _readable(
                [
                  'This imports and calls installed Python code with your account’s access to files and the network. Continue only if you trust the package.',
                  if (symbol!['defined_in'] case final String defining)
                    'Defined in  ·  $defining',
                  if (origin is String && origin.isNotEmpty)
                    'Origin  ·  $origin',
                ].join('\n\n'),
              ),
            ),
            actions: [
              TextButton(
                autofocus: true,
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Import and run'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _run() async {
    if (busy || symbol == null || !_runnable(symbol!)) return;

    if (external && (!await _confirmImport() || !mounted)) return;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    // Release Chromium's editor before making the field read-only. On
    // failure, restore it after the editable semantics node is mounted.
    if (kIsWeb) FocusScope.of(context).unfocus();
    setState(() {
      output = null;
      busy = true;
    });
    final reply = await _send({
      'action': 'run',
      if (external) 'trust': true,
      'module': module!['name'],
      'symbol': symbol!['name'],
      if (symbol!['variants'] != null) 'variant': symbol!['variant'],
      'values': {
        for (final p in _parameters)
          if (p['required'] == true || arguments[p['name']]!.text.isNotEmpty)
            p['name']: arguments[p['name']]!.text,
      },
    });
    if (!mounted) return;
    setState(() {
      busy = false;
      output = reply;
      if ((reply['error'] ?? '') != '') {
        // Conversion errors identify the parameter. Domain errors may not.
        final message = reply['error'] as String;
        final field = inputs.keys
            .where(
              (key) =>
                  message.startsWith('ValueError: $key ') ||
                  message.startsWith(
                    'ValueError: Fill the earlier positional inputs before $key.',
                  ),
            )
            .firstOrNull;
        final node = inputs[field] ?? lastInput;
        if (node != null) _focus(node);
      } else {
        final target = (module!['name'] as String, symbol!['name'] as String);
        runs.remove(target);
        runs.insert(0, target);
        if (runs.length > 5) runs.removeLast();
        // Chromium released the editor before submission. Restore a focus
        // inside the explorer so its keyboard shortcuts work after success.
        if (kIsWeb) _focus(resultFocus);
      }
    });
    if (detail.hasClients) detail.jumpTo(0);
  }

  Future<bool> _canLeaveForm() async {
    if (busy) return false;
    if (arguments.values.any((field) => field.text.isNotEmpty)) {
      final discard = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Discard these arguments?'),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Keep editing'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Discard'),
            ),
          ],
        ),
      );
      return mounted && discard == true;
    }
    return true;
  }

  Future<void> _back() async {
    if (!await _canLeaveForm() || !mounted) return;
    setState(() {
      if (symbol == null) {
        if (module == null) {
          package = (package.split('.')..removeLast()).join('.');
        }
        module = null;
      }
      _clear();
      _focus(module == null ? moduleSearch : symbolSearch);
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Title(
      title: '$title · Hug',
      color: theme.colorScheme.primary,
      child: LayoutBuilder(builder: (_, box) => _browser(theme, box)),
    );
  }

  void _search() {
    if (busy) return;
    final controller = module == null ? modules : symbols;
    controller.selection = TextSelection(
      baseOffset: 0,
      extentOffset: controller.text.length,
    );
    final search = module == null ? moduleSearch : symbolSearch;
    search.requestFocus();
    if (search.context case final field?) Scrollable.ensureVisible(field);
  }

  Widget _openInputs() => Align(
    alignment: Alignment.centerLeft,
    child: TextButton.icon(
      onPressed: busy ? null : _workspace,
      icon: const Icon(Icons.layers_outlined),
      label: const Text('Open inputs in Objects'),
    ),
  );

  void _workspace() {
    final target = symbol == null
        ? ''
        : "${module!['name']}.${symbol!['name']}";
    Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => _ObjectWorkspace(
          target: target,
          request: _send,
          initial: {
            for (final item in arguments.entries)
              if (item.value.text.isNotEmpty) item.key: item.value.text,
          },
          initialVariant: symbol?['variant'],
        ),
      ),
    );
  }

  final _projects = <String>[];

  void _remember(String name) {
    _projects.remove(name);
    _projects.insert(0, name);
    if (_projects.length > 5) _projects.removeLast();
  }

  Future<void> _launcher() async {
    if (busy) return;
    setState(() => busy = true);
    final guide = await _send({'action': 'launcher'});
    if (!mounted) return;
    setState(() => busy = false);
    final choice = await showDialog<_Destination>(
      context: context,
      builder: (_) => _Launcher(
        guide: guide,
        readable: _readable,
        request: _send,
        runs: runs,
        projects: _projects,
        remember: _remember,
      ),
    );
    if (!mounted || choice == null || busy) return;
    if (choice.library == 'packages') return _chooseCatalog();
    if (!await _canLeaveForm() || !mounted) return;
    if (choice.library == 'stdlib' && (external || choice.module.isEmpty)) {
      await _switchCatalog('stdlib');
      if (!mounted || external || error != null) return;
    }
    if (choice.module.isNotEmpty) {
      await _describe(
        choice.module,
        initial: choice.member,
        draft: choice.draft,
      );
    }
  }

  Future<void> _chooseCatalog() async {
    final selected = await showDialog<String>(
      context: context,
      builder: (_) => _CatalogPicker(load: _send({'action': 'packages'})),
    );
    if (!mounted || selected == null || busy) return;
    if (!await _canLeaveForm() || !mounted) return;
    await _switchCatalog(selected);
  }

  Future<void> _switchCatalog(String selected) async {
    setState(() => busy = true);
    final data = await _send({'action': 'catalog', 'target': selected});
    if (!mounted) return;
    setState(() {
      busy = false;
      if (data['error'] case String message) {
        error = message;
        return;
      }
      _clear();
      module = null;
      inventory = data;
      catalog
        ..clear()
        ..addAll((data['modules'] as List).cast<ExplorerData>());
      packages.clear();
      for (final item in catalog) {
        final name = item['name'] as String;
        if (name.contains('.')) {
          packages.add(name.substring(0, name.lastIndexOf('.')));
        }
      }
      modules.clear();
      symbols.clear();
      recent.clear();
      runs.clear();
      package = '';
      kind = null;
    });
    if (data['module'] case String name when name.isNotEmpty) {
      await _describe(name);
    } else if (error == null) {
      _focus(moduleSearch);
    }
  }

  Widget _browser(ThemeData theme, BoxConstraints box) {
    final wide = box.maxWidth >= 1050;
    final split = box.maxWidth >= 700;
    final showModules = module == null || wide;
    final showSymbols = module != null && (symbol == null || split);
    final compact = box.maxWidth < 540;
    final back = symbol != null || module != null || package.isNotEmpty;
    final header = Material(
      color: theme.colorScheme.surface,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (back)
                  _iconAction(
                    onPressed: busy ? null : _back,
                    label: 'Back',
                    icon: Icons.arrow_back,
                  )
                else
                  Icon(
                    Icons.local_library_outlined,
                    color: theme.colorScheme.primary,
                  ),
                const SizedBox(width: 12),
                Flexible(
                  child: Semantics(
                    container: true,
                    headingLevel: 1,
                    child: Text(
                      title,
                      style: compact
                          ? theme.textTheme.titleMedium
                          : theme.textTheme.titleLarge,
                    ),
                  ),
                ),
              ],
            ),
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                // Keep each button's focus and accessibility identity when
                // Back and Modules disappear together on catalog return.
                if (inventory['workspace'] == true)
                  if (!split)
                    _iconAction(
                      label: 'Launcher',
                      icon: Icons.apps,
                      onPressed: busy ? null : _launcher,
                    )
                  else
                    TextButton.icon(
                      key: const ValueKey('Launcher'),
                      icon: const Icon(Icons.apps),
                      label: const Text('Launcher'),
                      onPressed: busy ? null : _launcher,
                    ),
                if (inventory['workspace'] == true && compact)
                  _iconAction(
                    label: 'Objects',
                    icon: Icons.layers_outlined,
                    onPressed: busy ? null : _workspace,
                  )
                else if (inventory['workspace'] == true)
                  TextButton.icon(
                    key: const ValueKey('Objects'),
                    icon: const Icon(Icons.layers_outlined),
                    label: const Text('Objects'),
                    onPressed: busy ? null : _workspace,
                  ),
                if (kept != null)
                  _iconAction(
                    label: 'Forget result from ${kept!.source}',
                    onPressed: () => setState(() => kept = null),
                    icon: Icons.bookmark_remove_outlined,
                  ),
                if (runs.isNotEmpty && module == null && !split)
                  PopupMenuButton<(String, String)>(
                    tooltip: 'Recently run',
                    icon: const Icon(Icons.history),
                    enabled: !busy,
                    onSelected: (target) =>
                        _describe(target.$1, initial: target.$2),
                    itemBuilder: (_) => [
                      for (final target in runs)
                        PopupMenuItem(
                          value: target,
                          child: Text('${target.$1}.${target.$2}'),
                        ),
                    ],
                  ),
                if (module != null &&
                    (inventory['workspace'] != true || !compact))
                  TextButton.icon(
                    key: const ValueKey('Modules'),
                    onPressed: busy
                        ? null
                        : () => setState(() {
                            _clear();
                            module = null;
                            modules.clear();
                            _focus(moduleSearch);
                            package = '';
                            kind = null;
                          }),
                    icon: const Icon(Icons.apps),
                    label: const Text('Modules'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
    return CallbackShortcuts(
      bindings: {
        if (symbol == null || split)
          const SingleActivator(LogicalKeyboardKey.keyF, control: true):
              _search,
        if (output != null && (output!['error'] ?? '') == '')
          const SingleActivator(LogicalKeyboardKey.keyI, control: true): () =>
              resultFocus.traversalDescendants.firstOrNull?.requestFocus(),
        if (inventory['workspace'] == true)
          const SingleActivator(LogicalKeyboardKey.keyL, alt: true): _launcher,
        if (back) const SingleActivator(LogicalKeyboardKey.escape): _back,
      },
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Leave a usable search pane when the keyboard shortens the view.
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: box.maxHeight / 2),
            child: SingleChildScrollView(
              primary: false,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  header,
                  if (error != null && error!.isNotEmpty) _notice(error!, true),
                ],
              ),
            ),
          ),
          if (busy)
            const LinearProgressIndicator()
          else
            const Divider(height: 4),
          Expanded(
            // Traverse a whole pane before the next. The default reading
            // order otherwise interleaves rows across all three columns.
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (showModules)
                  SizedBox(
                    width: split ? (wide ? 270 : 290) : box.maxWidth,
                    child: FocusTraversalGroup(child: _index(true, split)),
                  ),
                if (showModules && split) const VerticalDivider(width: 1),
                if (showSymbols)
                  SizedBox(
                    width: split ? 280 : box.maxWidth,
                    child: FocusTraversalGroup(child: _index(false, split)),
                  ),
                if (showSymbols && split) const VerticalDivider(width: 1),
                if (symbol != null || split)
                  Expanded(child: FocusTraversalGroup(child: _detail())),
              ],
            ),
          ),
        ],
      ),
    );
  }

  List<ExplorerData> _matches(bool library, String query) {
    final prefix = package.isEmpty ? '' : '$package.';
    final items = (library ? catalog : _symbols).where((entry) {
      final name = entry['name'] as String;
      if (!library && runnableOnly && !_runnable(entry)) return false;
      if (library && kind != null && entry['kind'] != kind) return false;
      if (query.isNotEmpty) return name.toLowerCase().contains(query);
      if (!library || kind != null) return true;
      return name.startsWith(prefix) &&
          !name.substring(prefix.length).contains('.');
    }).toList();
    if (!library && !runnableOnly && external) {
      // Match immediate submodules in the current search field. The full
      // name distinguishes a module from a same-named exported function.
      for (final child
          in (module?['children'] as List? ?? []).cast<ExplorerData>()) {
        final name = child['name'] as String;
        if (name.toLowerCase().contains(query)) {
          items.add({...child, 'child': true});
        }
      }
    }
    if (library && query.length >= 2 && kind == null) {
      final hints = inventory['reviewed'] as Map? ?? {};
      for (final entry in hints.entries) {
        for (final member in (entry.value as List).cast<String>()) {
          final target = '${entry.key}.$member';
          if (member.toLowerCase().contains(query) ||
              target.toLowerCase() == query) {
            items.add({
              'name': target,
              'kind': 'Check declaration',
              'module': entry.key,
              'member': member,
            });
          }
        }
      }
    }
    if (query.isNotEmpty) {
      int rank(String name) => name == query
          ? 0
          : name.startsWith(query)
          ? 1
          : 2;
      items.sort((a, b) {
        // Keep module navigation stable when a function has the same name.
        if (a.containsKey('member') != b.containsKey('member')) {
          return a.containsKey('member') ? 1 : -1;
        }
        final x = ((a['member'] ?? a['name']) as String).toLowerCase();
        final y = ((b['member'] ?? b['name']) as String).toLowerCase();
        final order = rank(x).compareTo(rank(y));
        if (order != 0) return order;
        return (a['name'] as String).toLowerCase().compareTo(
          (b['name'] as String).toLowerCase(),
        );
      });
    } else if (library) {
      // Lead with public modules, keeping interpreter internals discoverable.
      items.sort((a, b) {
        final x = a['name'] as String;
        final y = b['name'] as String;
        final hidden = x.split('.').last.startsWith('_');
        if (hidden != y.split('.').last.startsWith('_')) return hidden ? 1 : -1;
        return x.compareTo(y);
      });
    }
    return items;
  }

  void _browseChildren(String name) {
    setState(() {
      package = name;
      kind = null;
      modules.clear();
      module = null;
      _clear();
      _focus(moduleSearch);
    });
  }

  Widget _index(bool library, bool split) {
    final includeChildren =
        !library && external && (module?['children'] as List? ?? []).isNotEmpty;
    final controller = library ? modules : symbols;
    final query = controller.text.trim().toLowerCase();
    final items = _matches(library, query);
    void choose(ExplorerData item) {
      if (busy) return;
      if (library || item['child'] == true) {
        if (item['available'] == false) {
          setState(() {
            _clear();
            module = null;
            error = item['reason'];
            _focus(moduleSearch);
          });
        } else {
          _describe(
            item['module'] ?? item['name'],
            initial: item['member'] ?? '',
          );
        }
      } else {
        setState(() => _select(item));
      }
    }

    final search = Padding(
      padding: const EdgeInsets.fromLTRB(14, 16, 14, 8),
      child: _catalogSearch(
        context,
        label: library
            ? 'Search modules'
            : includeChildren
            ? 'Search symbols and modules'
            : 'Search symbols',
        focusNode: library ? moduleSearch : symbolSearch,
        autofocus: library && module == null,
        controller: controller,
        suffixIcon: controller.text.isEmpty
            ? null
            : _iconAction(
                label: 'Clear search',
                icon: Icons.close,
                onPressed: () {
                  setState(controller.clear);
                  (library ? moduleSearch : symbolSearch).requestFocus();
                },
              ),
        onChanged: (_) => setState(() {}),
        onSubmitted: (value) {
          // A fast Enter can arrive before the next search frame.
          final matches = _matches(library, value.trim().toLowerCase());
          if (matches.isNotEmpty) {
            choose(matches.first);
          } else {
            (library ? moduleSearch : symbolSearch).requestFocus();
          }
        },
      ),
    );
    final controls = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (library && module == null && !split) _starters(compact: true),
        if (!library)
          CheckboxListTile(
            dense: true,
            controlAffinity: ListTileControlAffinity.leading,
            value: runnableOnly,
            title: const Text('Runnable only'),
            onChanged: (value) => setState(() => runnableOnly = value!),
          ),
        if (!library && !split)
          TextButton.icon(
            icon: const Icon(Icons.info_outline),
            label: Text("About ${module!['name']}"),
            onPressed: () => showDialog<void>(
              context: context,
              builder: (context) => AlertDialog(
                scrollable: true,
                title: Text(module!['name']),
                content: _readable(
                  [
                    module!['doc'],
                    catalog
                        .where((item) => item['name'] == module!['name'])
                        .firstOrNull?['origin'],
                  ].whereType<String>().where((s) => s.isNotEmpty).join('\n\n'),
                ),
                actions: [
                  TextButton(
                    onPressed: () => Navigator.of(context).pop(),
                    child: const Text('Close'),
                  ),
                ],
              ),
            ),
          ),
        if (library && kind != null)
          TextButton.icon(
            onPressed: () => setState(() => kind = null),
            icon: const Icon(Icons.close),
            label: Text('Filter · $kind'),
          ),
        if (library && package.isNotEmpty)
          TextButton.icon(
            onPressed: busy
                ? null
                : () => setState(() {
                    package = '';
                    modules.clear();
                  }),
            icon: const Icon(Icons.folder_open),
            label: Text('All modules / $package'),
          ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 8),
          child: Semantics(
            container: true,
            child: Text(
              library
                  ? query.length >= 2 &&
                            items.any((item) => item['member'] != null)
                        ? "${items.length} matches · check availability on open"
                        : "${items.length} module${items.length == 1 ? '' : 's'}"
                  : items.any((item) => item['child'] == true)
                  ? "${module!['name']}  ·  ${items.length} entries"
                  : "${module!['name']}  ·  ${items.length} symbol${items.length == 1 ? '' : 's'}",
              style: Theme.of(context).textTheme.labelLarge,
            ),
          ),
        ),
      ],
    );
    // Keep search in place when there is room. On short screens the
    // enlarged label and field can occupy the entire remaining pane.
    return LayoutBuilder(
      builder: (context, pane) {
        final pin =
            pane.maxHeight >= 15 * MediaQuery.textScalerOf(context).scale(16);
        return Column(
          children: [
            if (pin) search,
            Expanded(
              child: CustomScrollView(
                primary: false,
                key: ValueKey((
                  library,
                  package,
                  module?['name'],
                  pin ? query : null,
                )),
                slivers: [
                  if (!pin) SliverToBoxAdapter(child: search),
                  SliverToBoxAdapter(child: controls),
                  if (items.isEmpty)
                    SliverFillRemaining(
                      hasScrollBody: false,
                      child: Center(
                        child: Semantics(
                          container: true,
                          role: SemanticsRole.status,
                          child: const Text('No matches'),
                        ),
                      ),
                    )
                  else
                    SliverList.builder(
                      itemCount: items.length,
                      itemBuilder: (context, i) {
                        final item = items[i];
                        final name = item['name'] as String;
                        final unavailable = item['available'] == false;
                        return ListTile(
                          selected:
                              (library ? module : symbol)?['name'] == name,
                          selectedTileColor: Theme.of(context)
                              .colorScheme
                              .secondaryContainer,
                          title: Text(name),
                          subtitle: Text(
                            unavailable
                                ? 'Unavailable'
                                : item['child'] == true
                                ? 'Submodule'
                                : !library && !_runnable(item)
                                ? "${item['kind']} · read only"
                                : item['kind'] ?? '',
                          ),
                          trailing: library && packages.contains(name)
                              ? _iconAction(
                                  label: 'Browse $name submodules',
                                  icon: Icons.folder_open,
                                  onPressed: busy
                                      ? null
                                      : () => _browseChildren(name),
                                )
                              : null,
                          onTap: busy ? null : () => choose(item),
                        );
                      },
                    ),
                ],
              ),
            ),
          ],
        );
      },
    );
  }

  Widget _notice(String text, bool error) {
    final colors = Theme.of(context).colorScheme;
    return Semantics(
      liveRegion: true,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(16),
        color: error ? colors.errorContainer : colors.secondaryContainer,
        child: _readable(
          error ? 'Error: $text' : text,
          style: TextStyle(
            color: error
                ? colors.onErrorContainer
                : colors.onSecondaryContainer,
          ),
        ),
      ),
    );
  }

  @override
  void _edited() {
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    if (output != null) setState(() => output = null);
  }

  void _keep(String path, String text) {
    final target = "${module!['name']}.${symbol!['name']}";
    setState(() {
      kept = (source: path == r'$' ? target : '$target · $path', text: text);
    });
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        const SnackBar(
          content: Text(
            'Kept in this window. Use the arrow in an input to replace its text.',
          ),
        ),
      );
  }

  String _summary(String doc) => doc
      .replaceAll(RegExp(r':(?:\w+:)?\w+:`~?'), '')
      .replaceAll('`', '')
      .replaceAllMapped(RegExp(r'\*\*([^*]+)\*\*'), (match) => match[1]!)
      .replaceFirst(RegExp(r'::$'), ':');

  Widget _detail() {
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(
          LogicalKeyboardKey.enter,
          control: true,
          includeRepeats: false,
        ): _run,
      },
      child: _content(),
    );
  }

  Widget _starters({bool compact = false}) {
    if (external) return const SizedBox.shrink();
    final available = catalog
        .where((m) => m['available'] != false)
        .map((m) => m['name'])
        .toSet();
    final starters = examples.where((item) => available.contains(item.$1));
    if (starters.isEmpty) return const SizedBox.shrink();
    if (compact) {
      return PopupMenuButton<(String, String, Map<String, String>)>(
        enabled: !busy,
        tooltip: 'Open an editable example',
        onSelected: (item) =>
            _describe(item.$1, initial: item.$2, draft: item.$3),
        itemBuilder: (_) => [
          for (final item in starters)
            PopupMenuItem(
              value: item,
              child: Text('Try ${item.$1}.${item.$2}'),
            ),
        ],
        child: const Padding(
          padding: EdgeInsets.all(12),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Flexible(child: Text('Try an example')),
              Icon(Icons.arrow_drop_down),
            ],
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      child: Wrap(
        spacing: 8,
        runSpacing: 6,
        children: [
          for (final (name, member, draft) in starters)
            OutlinedButton.icon(
              icon: const Icon(Icons.edit_outlined, size: 16),
              label: Text('Try $name.$member'),
              onPressed: busy
                  ? null
                  : () => _describe(name, initial: member, draft: draft),
            ),
        ],
      ),
    );
  }

  Widget _related(ExplorerData current) {
    final owner = (current['name'] as String).split('.').first;
    final related = _symbols
        .where(
          (item) =>
              item['name'] != current['name'] &&
              _runnable(item) &&
              (item['name'] == owner && item['kind'] == 'class' ||
                  (item['name'] as String).startsWith('$owner.') &&
                      const {'method', 'property'}.contains(item['kind'])),
        )
        .toList();
    if (related.isEmpty) return const SizedBox.shrink();
    return Align(
      alignment: Alignment.centerLeft,
      child: PopupMenuButton<ExplorerData>(
        enabled: !busy,
        tooltip: 'Choose a constructor, method or property',
        onSelected: (item) => setState(() => _select(item)),
        itemBuilder: (_) => [
          for (final item in related)
            PopupMenuItem(
              value: item,
              child: Text("${item['name']} · ${item['kind']}"),
            ),
        ],
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(
                child: Text(
                  'Explore $owner (${related.length})',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
              ),
              const Icon(Icons.arrow_drop_down),
            ],
          ),
        ),
      ),
    );
  }

  String _declaration(ExplorerData current) {
    final lines = <String>[current['signature']];
    if (current['defined_in'] case final String defining) {
      lines.add('Defined in  ·  $defining');
    }
    void evidence(String label, ExplorerData data) {
      if (data['resolved'] case final String resolved) {
        lines.add('$label resolves to $resolved');
      }
      for (final alias in data['aliases'] ?? const []) {
        lines.add("$label alias  ·  ${alias['name']} (${alias['source']})");
      }
      for (final entry in (data['structures'] as Map? ?? {}).entries) {
        final structure = entry.value;
        final details = [
          for (final field in (structure['fields'] as Map? ?? {}).entries)
            "${field.key}: ${field.value}",
          ...?structure['members'] as List?,
        ];
        lines.add("$label  ·  ${entry.key} (${structure['kind']})");
        if (details.isNotEmpty) lines.add(details.join(', '));
      }
    }

    for (final field in _parameters) {
      evidence(field['name'], field);
    }
    if (current['return_type'] case final ExplorerData result) {
      evidence('Return', result);
    }
    return lines.join('\n');
  }

  bool _canPreview(ExplorerData current) {
    final target = "${module!['name']}.${current['name']}";
    final signature = current['signature'] as String? ?? '';
    return const {
          'function',
          'class',
          'classmethod',
          'staticmethod',
        }.contains(current['kind']) &&
        current['requires_own_interface'] != true &&
        signature.isNotEmpty &&
        (_parameters.isNotEmpty || signature.startsWith('()')) &&
        RegExp(r'^[a-zA-Z]\w*(\.[a-zA-Z]\w*)+$').hasMatch(target);
  }

  Widget _content() {
    final theme = Theme.of(context);
    final type = theme.textTheme;
    final current = symbol ?? module;
    if (current == null) {
      return Center(
        child: SingleChildScrollView(
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    Icons.local_library_outlined,
                    size: 44,
                    color: theme.colorScheme.primary,
                  ),
                  const SizedBox(height: 20),
                  Text('Explore Python', style: type.headlineMedium),
                  const SizedBox(height: 12),
                  Text(
                    'Choose a module to read its documentation and inspect its functions, classes and constants.',
                    style: type.titleMedium,
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Enter opens the first match. Ctrl+F focuses search.',
                  ),
                  if (inventory['workspace'] == true)
                    TextButton.icon(
                      onPressed: busy ? null : _chooseCatalog,
                      icon: const Icon(Icons.inventory_2_outlined),
                      label: const Text('Browse installed packages'),
                    ),
                  _starters(),
                  const SizedBox(height: 24),
                  Text(
                    '${catalog.length} modules and packages',
                    style: type.titleSmall,
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: [
                      for (final group in kinds.entries)
                        ChoiceChip(
                          label: Text('${group.key} · ${group.value}'),
                          selected: kind == group.key,
                          onSelected: busy
                              ? null
                              : (selected) => setState(() {
                                  package = '';
                                  modules.clear();
                                  error = null;
                                  kind = selected ? group.key : null;
                                }),
                        ),
                    ],
                  ),
                  if (runs.isNotEmpty) ...[
                    const SizedBox(height: 20),
                    Text('Recently run', style: type.titleSmall),
                    Wrap(
                      spacing: 8,
                      children: [
                        for (final (name, member) in runs)
                          ActionChip(
                            label: Text('$name.$member'),
                            onPressed: busy
                                ? null
                                : () => _describe(name, initial: member),
                          ),
                      ],
                    ),
                  ],
                  if (recent.isNotEmpty) ...[
                    const SizedBox(height: 20),
                    Text('Recently viewed', style: type.titleSmall),
                    Wrap(
                      spacing: 8,
                      children: [
                        for (final name in recent)
                          ActionChip(
                            label: Text(name),
                            onPressed: busy ? null : () => _describe(name),
                          ),
                      ],
                    ),
                  ],
                  const SizedBox(height: 24),
                  const Text(
                    'Browsing uses static descriptions. Only Run imports a module and calls Python.',
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }
    final name = module!['name'];
    final info = selectedModule;
    final doc = current['doc'] as String? ?? '';
    final paragraph = doc.split('\n\n').first;
    final examples = current['doc_examples'] as String? ?? '';
    final reason = current['reason'] as String? ?? '';
    final alternatives = (current['overloads'] as List? ?? []).cast<String>();
    final variants = (current['variants'] as List? ?? []).cast<ExplorerData>();
    final canOpenInputs =
        inventory['workspace'] == true &&
        current['kind'] != 'constant' &&
        !current['name'].contains('.');
    final iteratorPreview =
        output?['truncated'] == true &&
        output?['iterator_preview'] == true &&
        (output?['error'] ?? '') == '';
    final fields = _parameters;
    // Keep the first input and a simple second positional option (e.g.
    // textwrap.fill width) visible alongside every required argument.
    // A method's required arguments can precede every constructor
    // argument. Keep the first field for the new instance visible too.
    final firstConstructor = fields.indexWhere(
      (field) => field['name'].startsWith('new.'),
    );
    final extra = [
      for (final (index, field) in fields.indexed)
        if (index > 0 &&
            index != firstConstructor &&
            field['required'] != true &&
            (index > 1 ||
                field['kind'] == 'KEYWORD_ONLY' ||
                field['control'] == 'auto'))
          field,
    ];
    return Material(
      color: theme.colorScheme.surface,
      child: SingleChildScrollView(
        controller: detail,
        padding: const EdgeInsets.all(22),
        child: Align(
          alignment: Alignment.topLeft,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  [
                        if (symbol != null) current['kind'],
                        if (symbol == null) info?['kind'],
                        current['source'],
                        if (showDoc && current['doc_source'] != null)
                          "Help from ${current['doc_source']}",
                        if (symbol != null)
                          reason.isNotEmpty
                              ? 'Read only'
                              : external
                              ? 'Confirmation required'
                              : 'Runnable',
                      ]
                      .whereType<String>()
                      .where((s) => s.isNotEmpty)
                      .join('  ·  '),
                  style: type.labelLarge?.copyWith(
                    color: theme.colorScheme.primary,
                  ),
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(
                      child: _readable(
                        symbol == null ? name : "$name.${current['name']}",
                        headingLevel: 2,
                        style: type.headlineSmall,
                      ),
                    ),
                    if (doc.isNotEmpty)
                      _iconAction(
                        label: showDoc ? 'Hide docstring' : 'Show docstring',
                        icon: showDoc ? Icons.info : Icons.info_outline,
                        onPressed: () => setState(() => showDoc = !showDoc),
                      ),
                  ],
                ),
                if (showDoc && doc.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  if (doc.length <= 240 && !doc.contains('\n\n'))
                    _readable(_summary(doc), style: type.bodyLarge)
                  else
                    ExpansionTile(
                      key: ValueKey(('doc', name, current['name'])),
                      tilePadding: EdgeInsets.zero,
                      title: Text(
                        _summary(paragraph.replaceAll('\n', ' ')),
                        maxLines: 3,
                        overflow: TextOverflow.ellipsis,
                        style: type.bodyLarge,
                      ),
                      children: [
                        _readable(
                          paragraph.length > 100
                              ? doc
                              : doc.substring(paragraph.length).trimLeft(),
                        ),
                      ],
                    ),
                ],
                if (examples.isNotEmpty)
                  ExpansionTile(
                    key: ValueKey(('examples', name, current['name'])),
                    tilePadding: EdgeInsets.zero,
                    title: const Text('Docstring examples'),
                    children: [_readable(examples)],
                  ),
                if (symbol != null &&
                    const {
                      'class',
                      'method',
                      'property',
                    }.contains(current['kind']))
                  _related(current),
                if (output != null) ...[
                  const SizedBox(height: 12),
                  FocusTraversalGroup(
                    child: Focus(
                      focusNode: resultFocus,
                      child: _result(
                        output!,
                        iteratorPreview: iteratorPreview,
                        canOpenInputs: canOpenInputs,
                      ),
                    ),
                  ),
                ],
                if ((current['value'] ?? '') != '') ...[
                  const SizedBox(height: 12),
                  _readable(current['value'], style: type.titleMedium),
                ],
                if ((current['signature'] ?? '') != '') ...[
                  const SizedBox(height: 12),
                  ExpansionTile(
                    key: ValueKey(('signature', name, current['name'])),
                    tilePadding: EdgeInsets.zero,
                    title: const Text('Python signature'),
                    children: [_readable(_declaration(current))],
                  ),
                ],
                if (inventory['workspace'] == true &&
                    symbol != null &&
                    current['kind'] != 'constant' &&
                    (current['signature'] ?? '') != '')
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      onPressed: busy
                          ? null
                          : () => Navigator.push<void>(
                              context,
                              MaterialPageRoute(
                                builder: (_) => _Adaptation(
                                  module: name,
                                  form: current,
                                  request: _send,
                                ),
                              ),
                            ),
                      icon: const Icon(Icons.edit_note),
                      label: const Text('Adapt as Python'),
                    ),
                  ),
                if (canOpenInputs && !iteratorPreview) _openInputs(),
                if (alternatives.length > 1)
                  ExpansionTile(
                    key: ValueKey(('overloads', name, current['name'])),
                    tilePadding: EdgeInsets.zero,
                    title: Text('${alternatives.length} overloads'),
                    children: [
                      if (variants.isEmpty)
                        _readable(alternatives.join('\n\n'))
                      else ...[
                        const Text(
                          'Changing signatures clears the current arguments.',
                        ),
                        for (final (index, variant) in variants.indexed)
                          ListTile(
                            selected: current['variant'] == index,
                            title: Text(variant['signature']),
                            leading: Icon(
                              current['variant'] == index
                                  ? Icons.radio_button_checked
                                  : Icons.radio_button_unchecked,
                            ),
                            onTap: busy || current['variant'] == index
                                ? null
                                : () => setState(
                                    () => _select({
                                      ...current,
                                      ...variant,
                                      'variant': index,
                                    }),
                                  ),
                          ),
                      ],
                    ],
                  ),
                if ((current['kind'] == 'method' ||
                        current['kind'] == 'property') &&
                    fields.any((p) => p['name'].startsWith('new.'))) ...[
                  const SizedBox(height: 14),
                  Text(
                    "Run creates a new ${current['name'].split('.').first} with the fields marked new.",
                    style: type.bodyMedium,
                  ),
                ],
                if (reason.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  _notice(reason, false),
                  if (_canPreview(current))
                    _readable(
                      "Preview a Python wrapper in an empty directory. Review the code and its effects before running it.\n\nhug adapt $name.${current['name']} --preview",
                    )
                  else if (current['kind'] != 'constant' && variants.isEmpty)
                    const Padding(
                      padding: EdgeInsets.only(top: 12),
                      child: Text(
                        'For custom inputs or effects, write a Python wrapper that accepts simple values. Review what it calls before running it.',
                      ),
                    ),
                ] else if (symbol != null) ...[
                  for (final parameter in fields)
                    if (!extra.contains(parameter)) ...[
                      const SizedBox(height: 20),
                      _field(parameter),
                    ],
                  if (extra.isNotEmpty)
                    ExpansionTile(
                      key: ValueKey(('options', name, current['name'])),
                      tilePadding: EdgeInsets.zero,
                      initiallyExpanded: extra.any(
                        (field) => arguments[field['name']]!.text.isNotEmpty,
                      ),
                      title: Text('More options (${extra.length})'),
                      children: [
                        for (final parameter in extra) ...[
                          const SizedBox(height: 20),
                          _field(parameter),
                        ],
                      ],
                    ),
                  const SizedBox(height: 20),
                  Text(
                    external
                        ? 'Run asks for confirmation before importing and calling installed Python code with your account’s access.'
                        : 'Run imports this module and executes Python on your computer. Only run code you trust.',
                  ),
                  const SizedBox(height: 12),
                  const Text('Keyboard shortcut: Ctrl+Enter'),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: FilledButton.icon(
                      onPressed: busy ? null : _run,
                      icon: const Icon(Icons.play_arrow),
                      label: const Text('Run'),
                    ),
                  ),
                ],
                if ((info?['origin'] ?? '') != '') ...[
                  const SizedBox(height: 24),
                  _readable(
                    "Origin  ·  ${info!['origin']}",
                    style: type.bodySmall,
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
