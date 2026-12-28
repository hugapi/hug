import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:material_ui/material_ui.dart';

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

class _LibraryExplorerState extends State<LibraryExplorer> {
  final modules = TextEditingController();
  final symbols = TextEditingController();
  final arguments = <String, TextEditingController>{};
  final moduleSearch = FocusNode();
  final symbolSearch = FocusNode();
  final inputs = <String, FocusNode>{};
  FocusNode? lastInput;
  final detail = ScrollController();
  late final catalog = (widget.inventory['modules'] as List? ?? [])
      .cast<ExplorerData>();
  late final packages = {
    for (final item in catalog)
      if ((item['name'] as String).contains('.'))
        (item['name'] as String).split('.')..removeLast(),
  }.map((parts) => parts.join('.')).toSet();
  String package = '';
  String? kind;
  final recent = <String>[];
  final runs = <(String, String)>[];
  bool get external => widget.inventory['external'] == true;
  String get title =>
      external ? 'Installed Python libraries' : 'Python standard library';
  ExplorerData? get selectedModule =>
      catalog.where((item) => item['name'] == module?['name']).firstOrNull;
  late final kinds = <String, int>{
    for (final type
        in catalog.map((item) => item['kind']).whereType<String>().toSet())
      type: catalog.where((item) => item['kind'] == type).length,
  };
  ExplorerData? module, symbol, output;
  bool busy = false;
  String? error;

  @override
  void initState() {
    super.initState();
    error = widget.inventory['error'];
    final name = widget.inventory['module'] as String? ?? '';
    if (name.isNotEmpty) {
      _describe(name, initial: widget.inventory['symbol'] ?? '');
    }
  }

  void _clear() {
    for (final field in arguments.values) {
      field.dispose();
    }
    arguments.clear();
    for (final node in inputs.values) {
      node.dispose();
    }
    inputs.clear();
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
    detail.dispose();
    _clear();
    super.dispose();
  }

  void _focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && node.context != null && node.canRequestFocus) {
        node.requestFocus();
      }
    });
  }

  Future<ExplorerData> _send(ExplorerData message) async {
    try {
      return await widget.request(message);
    } catch (_) {
      return {
        'error': 'Connection lost. Check the outcome before trying again.',
      };
    }
  }

  Future<void> _describe(String name, {String initial = ''}) async {
    if (busy) return;
    setState(() {
      _clear();
      symbols.clear();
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
      recent.remove(name);
      recent.insert(0, name);
      if (recent.length > 5) recent.removeLast();
      if (initial.isNotEmpty) {
        final match = _symbols.where((s) => s['name'] == initial).firstOrNull;
        if (match != null) {
          _select(match);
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
    if ((entry['reason'] ?? '') != '') return;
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
    if (busy || symbol == null || (symbol!['reason'] ?? '') != '') return;

    if (external && (!await _confirmImport() || !mounted)) return;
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
        if (lastInput != null) _focus(lastInput!);
      } else {
        final target = (module!['name'] as String, symbol!['name'] as String);
        runs.remove(target);
        runs.insert(0, target);
        if (runs.length > 5) runs.removeLast();
      }
    });
    if (detail.hasClients) detail.jumpTo(0);
  }

  Future<void> _back() async {
    if (busy) return;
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
      if (!mounted || discard != true) return;
    }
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
      child: _browser(theme),
    );
  }

  Widget _browser(ThemeData theme) {
    final back = symbol != null || module != null || package.isNotEmpty;
    return CallbackShortcuts(
      bindings: {
        if (back) const SingleActivator(LogicalKeyboardKey.escape): _back,
      },
      child: Column(
        children: [
          Material(
            color: theme.colorScheme.surface,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              child: Row(
                children: [
                  if (back)
                    IconButton(
                      onPressed: busy ? null : _back,
                      tooltip: 'Back',
                      icon: const Icon(Icons.arrow_back),
                    )
                  else
                    Icon(
                      Icons.local_library_outlined,
                      color: theme.colorScheme.primary,
                    ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Semantics(
                      container: true,
                      headingLevel: 1,
                      child: Text(title, style: theme.textTheme.titleLarge),
                    ),
                  ),
                  if (runs.isNotEmpty &&
                      module == null &&
                      MediaQuery.sizeOf(context).width < 700)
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
                  if (module != null)
                    TextButton.icon(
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
            ),
          ),
          if (busy)
            const LinearProgressIndicator()
          else
            const Divider(height: 4),
          if (error != null && error!.isNotEmpty) _notice(error!, true),
          Expanded(
            child: LayoutBuilder(
              builder: (context, box) {
                final wide = box.maxWidth >= 1050;
                final split = box.maxWidth >= 700;
                final showModules = module == null || wide;
                final showSymbols = module != null && (symbol == null || split);
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (showModules)
                      SizedBox(
                        width: split ? (wide ? 270 : 290) : box.maxWidth,
                        child: _index(true),
                      ),
                    if (showModules && split) const VerticalDivider(width: 1),
                    if (showSymbols)
                      SizedBox(
                        width: split ? 280 : box.maxWidth,
                        child: _index(false),
                      ),
                    if (showSymbols && split) const VerticalDivider(width: 1),
                    if (symbol != null || split) Expanded(child: _detail()),
                  ],
                );
              },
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
      if (library && kind != null && entry['kind'] != kind) return false;
      if (query.isNotEmpty) return name.toLowerCase().contains(query);
      if (!library || kind != null) return true;
      return name.startsWith(prefix) &&
          !name.substring(prefix.length).contains('.');
    }).toList();
    if (query.isNotEmpty) {
      int rank(String name) => name == query
          ? 0
          : name.startsWith(query)
          ? 1
          : 2;
      items.sort((a, b) {
        final x = (a['name'] as String).toLowerCase();
        final y = (b['name'] as String).toLowerCase();
        return rank(x).compareTo(rank(y)) != 0
            ? rank(x).compareTo(rank(y))
            : x.compareTo(y);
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

  Widget _index(bool library) {
    final controller = library ? modules : symbols;
    final query = controller.text.trim().toLowerCase();
    final items = _matches(library, query);
    void choose(ExplorerData item) {
      if (busy) return;
      if (library) {
        if (item['available'] == false) {
          setState(() {
            _clear();
            module = null;
            error = item['reason'];
            _focus(moduleSearch);
          });
        } else {
          _describe(item['name']);
        }
      } else {
        setState(() => _select(item));
      }
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 16, 14, 8),
          child: TextField(
            focusNode: library ? moduleSearch : symbolSearch,
            autofocus: library && module == null,
            controller: controller,
            decoration: InputDecoration(
              labelText: library ? 'Search modules' : 'Search symbols',
              prefixIcon: const Icon(Icons.search),
              suffixIcon: controller.text.isEmpty
                  ? null
                  : IconButton(
                      tooltip: 'Clear search',
                      icon: const Icon(Icons.close),
                      onPressed: () => setState(controller.clear),
                    ),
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
        ),
        if (!library && MediaQuery.sizeOf(context).width < 700)
          TextButton.icon(
            icon: const Icon(Icons.info_outline),
            label: Text("About ${module!['name']}"),
            onPressed: () => showDialog<void>(
              context: context,
              builder: (context) => AlertDialog(
                title: Text(module!['name']),
                content: SingleChildScrollView(
                  child: _readable(
                    [
                          module!['doc'],
                          catalog
                              .where((item) => item['name'] == module!['name'])
                              .firstOrNull?['origin'],
                        ]
                        .whereType<String>()
                        .where((s) => s.isNotEmpty)
                        .join('\n\n'),
                  ),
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
                  ? '${items.length} modules'
                  : "${module!['name']}  ·  ${items.length} symbols",
              style: Theme.of(context).textTheme.labelLarge,
            ),
          ),
        ),
        Expanded(
          child: items.isEmpty
              ? const Center(child: Text('No matches'))
              : ListView.builder(
                  primary: false,
                  key: ValueKey((library, query, package, module?['name'])),
                  itemCount: items.length,
                  itemBuilder: (context, i) {
                    final item = items[i];
                    final name = item['name'] as String;
                    final unavailable = item['available'] == false;
                    return ListTile(
                      selected: (library ? module : symbol)?['name'] == name,
                      selectedTileColor: Theme.of(context)
                          .colorScheme
                          .secondaryContainer,
                      title: Text(name),
                      subtitle: Text(
                        unavailable
                            ? 'Unavailable'
                            : !library && (item['reason'] ?? '') != ''
                            ? "${item['kind']} · read only"
                            : item['kind'] ?? '',
                      ),
                      trailing: library && packages.contains(name)
                          ? IconButton(
                              tooltip: 'Browse $name submodules',
                              icon: const Icon(Icons.folder_open),
                              onPressed: busy
                                  ? null
                                  : () => setState(() {
                                      package = name;
                                      kind = null;
                                      modules.clear();
                                      module = null;
                                      _clear();
                                    }),
                            )
                          : null,
                      onTap: busy ? null : () => choose(item),
                    );
                  },
                ),
        ),
      ],
    );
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

  void _edited() {
    if (output != null) setState(() => output = null);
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
        'VAR_POSITIONAL' => 'JSON array of arguments',
        'VAR_KEYWORD' => 'JSON object of keyword arguments',
        _ => 'JSON',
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
    return TextField(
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
  }

  Widget _result(ExplorerData reply) {
    if ((reply['error'] ?? '') != '') return _notice(reply['error'], true);
    // The Python rendering preserves integers beyond JavaScript precision.
    final text =
        reply['display'] ??
        const JsonEncoder.withIndent('  ').convert(reply['result']);
    final display = _notice(
      "Result${reply['truncated'] == true ? ' (truncated)' : ''}\n$text",
      false,
    );
    final result = reply['result'];
    if (result is! List && result is! Map) return display;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [_inspect('Inspect result', result), display],
    );
  }

  Widget _inspect(String label, Object? value) {
    if (value is List || value is Map) {
      final entries = value is List ? value.asMap() : value as Map;
      return ExpansionTile(
        tilePadding: EdgeInsets.zero,
        childrenPadding: const EdgeInsets.only(left: 12),
        expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
        title: Text(
          '$label · ${entries.length} ${value is List ? "items" : "keys"}',
        ),
        children: [
          for (final entry in entries.entries)
            _inspect(
              value is List ? '[${entry.key}]' : entry.key.toString(),
              entry.value,
            ),
        ],
      );
    }
    // JavaScript may round large numbers. Keep Python's original display authoritative.
    final text = kIsWeb && value is num && value.abs() >= 9007199254740992
        ? 'See exact number below'
        : jsonEncode(value);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: _readable('$label  ·  $text'),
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
    final reason = current['reason'] as String? ?? '';
    final alternatives = (current['overloads'] as List? ?? []).cast<String>();
    final variants = (current['variants'] as List? ?? []).cast<ExplorerData>();
    final fields = _parameters;
    // Keep the first input and a simple second positional option (e.g.
    // textwrap.fill width) visible alongside every required argument.
    final extra = [
      for (final (index, field) in fields.indexed)
        if (index > 0 &&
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
                      ]
                      .whereType<String>()
                      .where((s) => s.isNotEmpty)
                      .join('  ·  '),
                  style: type.labelLarge?.copyWith(
                    color: theme.colorScheme.primary,
                  ),
                ),
                const SizedBox(height: 6),
                _readable(
                  symbol == null ? name : "$name.${current['name']}",
                  headingLevel: 2,
                  style: type.headlineSmall,
                ),
                if (output != null) ...[
                  const SizedBox(height: 12),
                  _result(output!),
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
                    children: [_readable(current['signature'])],
                  ),
                ],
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
                if (doc.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  if (doc.length > 240)
                    ExpansionTile(
                      key: ValueKey((name, current['name'])),
                      tilePadding: EdgeInsets.zero,
                      title: Text(
                        _summary(doc.split('\n\n').first.replaceAll('\n', ' ')),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      children: [_readable(doc)],
                    )
                  else
                    _readable(_summary(doc)),
                ],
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
