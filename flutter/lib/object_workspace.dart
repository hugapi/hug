part of 'explorer.dart';

/// One route per visit. Python owns the objects until release or host exit.
class _ObjectWorkspace extends StatefulWidget {
  const _ObjectWorkspace({
    required this.target,
    required this.request,
    this.initial = const {},
    this.initialVariant,
  });
  final String target;
  final Map<String, String> initial;
  final int? initialVariant;
  final Future<ExplorerData> Function(ExplorerData) request;

  @override
  State<_ObjectWorkspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<_ObjectWorkspace>
    with _ParameterFields<_ObjectWorkspace> {
  static const examples = {
    'PIL.Image.new': '["RGB", [640, 480], "royalblue"]',
    'datetime.date': '[2024, 2, 29]',
    'collections.Counter': '[["red", "blue", "red"]]',
    'pathlib.PurePath': '["reports", "trial.csv"]',
    'pandas.DataFrame':
        '[[{"city":"Portland","count":3},{"city":"Salem","count":2}]]',
    'numpy.array': '[[1, 2, 3]]',
    'pint.Quantity': '[3, "meter"]',
  };
  final target = TextEditingController();
  final targetFocus = FocusNode();
  final args = TextEditingController();
  final kwargs = TextEditingController();
  final label = TextEditingController();
  final attribute = TextEditingController();
  final attributeFocus = FocusNode();
  final recoveryFocus = FocusNode();
  final filter = TextEditingController();
  final references = <ExplorerData>[];
  final namedObjects = <String, ExplorerData>{};
  List<ExplorerData> objects = [];
  // Releasing a handle does not remove the name from Python history.
  final usedNames = <String>{};
  ExplorerData? result;
  String? error;
  bool failedCall = false;
  // Inspecting another result must never retarget a prepared method.
  ({String method, String token, String label, String type, bool image})?
  receiver;
  String? get method => receiver?.method;
  ({String token, String label, String method})? completed;
  bool get savingImage => method == 'save' && receiver!.image;

  bool expanded = false;
  int generation = 0;

  ExplorerData? description;
  List<ExplorerData> parameters = [];
  bool raw = false;
  int variant = 0;
  bool get granted =>
      description?['has_grant'] == true &&
      description?['requires_once'] == false;

  void _select(String value, {bool member = false}) {
    setState(() => _draft(value, member: member));
    _describe();
  }

  void _inputError(String message) {
    setState(() {
      failedCall = false;
      error = message;
    });
  }

  Future<void> _describe({bool initial = false}) async {
    final name = target.text.trim();
    final dot = name.lastIndexOf('.');
    if (method == null && (dot <= 0 || dot == name.length - 1)) {
      _inputError('Enter a module and callable, such as PIL.Image.new.');
      return;
    }
    await _send({
      'op': 'describe',
      if (method == null) ...{
        'module': name.substring(0, dot),
        'name': name.substring(dot + 1),
      } else ...{
        'token': receiver!.token,
        'name': method,
      },
    }, initial: initial);
  }

  void _loadFields(int index, {Map<String, String> draft = const {}}) {
    _disposeFields();
    namedObjects.clear();
    references.clear();
    variant = index;
    final variants = description!['variants'] as List? ?? [];
    final form = variants.isEmpty ? description! : variants[index];
    parameters = (form['parameters'] as List).cast<ExplorerData>();
    raw = parameters.isEmpty && !(form['signature'] ?? '').startsWith('()');
    final example = jsonDecode(args.text) as List;
    final keywords = jsonDecode(kwargs.text) as Map;
    for (final (i, p) in parameters.indexed) {
      final name = p['name'] as String;
      inputs[name] = FocusNode();
      final value = p['kind'] == 'VAR_POSITIONAL'
          ? example.skip(i).toList()
          : i < example.length
          ? example[i]
          : keywords[name];
      final seed = draft.isNotEmpty
          ? draft[name]
          : value == null || (value is List && value.isEmpty)
          ? null
          : value is String && p['control'] != 'json'
          ? value
          : jsonEncode(value);
      arguments[name] = TextEditingController(text: seed);
    }
  }

  // Bind contiguous positional values first. A gap must preserve the Python
  // default, so subsequent arguments must be keyword-capable.
  (List, Map) _values() {
    final positional = <dynamic>[];
    final named = <String, dynamic>{};
    bool gap = false;
    for (final p in parameters) {
      final String name = p['name'];
      final text = arguments[name]!.text;
      final object = namedObjects[name];
      if (text.isEmpty && object == null) {
        if (p['required'] == true) {
          throw FormatException('Enter $name or choose a session object.');
        }
        if (p['kind'] == 'POSITIONAL_ONLY' ||
            p['kind'] == 'POSITIONAL_OR_KEYWORD') {
          gap = true;
        }
        continue;
      }
      dynamic value;
      if (object != null) {
        value = {r'$ref': object['token']};
      } else {
        try {
          value = switch (p['control']) {
            'integer' => int.parse(text, radix: 10),
            'number' => double.parse(text),
            'boolean' => text == 'true',
            'utf8' => {r'$utf8': text},
            'json' || 'auto' => jsonDecode(text),
            _ => text,
          };
        } on FormatException {
          if (p['control'] != 'auto') {
            throw FormatException(
              "Check $name. Enter a valid ${p['control']} value.",
            );
          }
          value = text;
        }
      }
      switch (p['kind']) {
        case 'VAR_POSITIONAL':
          if (value is! List || gap && value.isNotEmpty) {
            throw FormatException(
              'Use an array for $name and fill preceding positional fields.',
            );
          }
          positional.addAll(value);
        case 'VAR_KEYWORD':
          if (value is! Map<String, dynamic> ||
              value.keys.any(named.containsKey)) {
            throw FormatException(
              'Use an object with distinct keyword names for $name.',
            );
          }
          named.addAll(value);
        case 'KEYWORD_ONLY':
          named[name] = value;
        default:
          if (!gap) {
            positional.add(value);
          } else if (p['kind'] == 'POSITIONAL_ONLY') {
            throw FormatException(
              'Fill preceding positional fields before $name.',
            );
          } else {
            named[name] = value;
          }
      }
    }
    return (positional, named);
  }

  // InputChip without an onSelected callback exposes a disabled delete
  // action in Chromium. Keep removal separately named and focusable.
  Widget _binding(String text, VoidCallback remove) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Flexible(child: Text(text)),
      _iconAction(label: 'Remove $text', icon: Icons.close, onPressed: remove),
    ],
  );

  String? _referenceAdvice(ExplorerData field, ExplorerData item) {
    final expected = field['reference_types'] as List?;
    if (expected == null || expected.contains(item['type'])) return null;
    return "Check ${field['name']}: declared ${field['annotation']}. "
        "${item['label']} passes through unchanged as ${item['type']}.";
  }

  Widget _advice(String advice) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: colors.tertiaryContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline, size: 18, color: colors.onTertiaryContainer),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              advice,
              style: TextStyle(color: colors.onTertiaryContainer),
            ),
          ),
        ],
      ),
    );
  }

  // Flutter web exposes the editable value only after focus. Describe the
  // presence of text on the existing field without copying arbitrary Python
  // arguments into announcements or participating in browser autofill.
  Widget _draftInput(
    TextEditingController field,
    FocusNode focus,
    Widget child,
  ) {
    if (!kIsWeb) return child;
    return ListenableBuilder(
      listenable: Listenable.merge([field, focus]),
      child: child,
      builder: (context, child) => Semantics(
        // Keep the same browser input when the hint changes on focus.
        container: true,
        hint: !focus.hasFocus && field.text.isNotEmpty
            ? 'Contains text. Focus to read or edit.'
            : '',
        child: child,
      ),
    );
  }

  Widget _argumentInput(ExplorerData p) {
    final name = p['name'];
    final child = _field(p);
    if (p['control'] == 'boolean' || p['control'] == 'choice') return child;
    return _draftInput(arguments[name]!, inputs[name]!, child);
  }

  Widget _parameter(ExplorerData p) {
    final String name = p['name'];
    final object = namedObjects[name];
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: object == null
              ? _argumentInput(p)
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _binding(
                      "$name = ${object['label']}",
                      () => setState(() => namedObjects.remove(name)),
                    ),
                    if (_referenceAdvice(p, object) case String advice)
                      Semantics(liveRegion: true, child: _advice(advice)),
                  ],
                ),
        ),
        if (objects.isNotEmpty && !p['kind'].startsWith('VAR_'))
          PopupMenuButton<ExplorerData>(
            tooltip: 'Use an object for $name',
            icon: Icon(
              Icons.layers_outlined,
              semanticLabel: kIsWeb ? null : 'Use an object for $name',
            ),
            onSelected: (item) => setState(() => namedObjects[name] = item),
            itemBuilder: (_) => [
              for (final item in objects)
                PopupMenuItem(
                  value: item,
                  child: Text("${item['label']} · ${item['type']}"),
                ),
            ],
          ),
      ],
    );
  }

  Future<void> _stop() async {
    final active = generation;
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Stop and discard all objects?'),
        scrollable: true,
        content: const Text(
          'Stopping the Python process clears history and approvals. It cannot undo changes already made.',
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Stop and discard'),
          ),
        ],
      ),
    );
    if (!mounted || confirm != true || !busy || active != generation) return;
    generation++;
    final reply = await widget.request({
      'action': 'workspace',
      'request': {'op': 'stop'},
    });
    if (!mounted) return;
    setState(() {
      busy = false;
      _discard();
      error = reply['ok'] == true
          ? 'Stopped. Session objects and approvals were discarded.'
          : 'Stop could not be confirmed. Check the session before continuing.';
    });
  }

  final formStart = GlobalKey();
  final previewStart = GlobalKey();

  void _reveal(GlobalKey key) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (key.currentContext case final BuildContext anchor) {
        Scrollable.ensureVisible(
          anchor,
          // An animated scroll blocks semantic edits after the new field
          // has already accepted focus. Reveal editable forms immediately.
          duration: key == formStart
              ? Duration.zero
              : const Duration(milliseconds: 200),
        );
      }
    });
  }

  @override
  void initState() {
    super.initState();
    _draft(widget.target);
    if (widget.target.isEmpty) {
      _send({'op': 'list'});
    } else {
      _describe(initial: true);
    }
  }

  @override
  void dispose() {
    _disposeFields();
    targetFocus.dispose();
    attributeFocus.dispose();
    recoveryFocus.dispose();
    for (final field in [target, args, kwargs, label, attribute, filter]) {
      field.dispose();
    }
    super.dispose();
  }

  void _draft(String name, {bool member = false}) {
    _disposeFields();
    description = null;
    parameters = [];
    error = null;
    references.clear();
    namedObjects.clear();
    label.clear();
    receiver = member
        ? (
            method: name,
            token: result!['token'] as String,
            label: result!['label'] as String,
            type: result!['type'] as String,
            image: result!['preview']?['kind'] == 'image',
          )
        : null;
    if (!member) target.text = name;
    args.text = member
        ? switch (name) {
            'resize' => '[[160, 120]]',
            'convert' => '["L"]',
            'most_common' => '[3]',
            'with_suffix' => '[".json"]',
            'to' => '["centimeter"]',
            _ => '[]',
          }
        : examples[name] ?? '[]';
    kwargs.text =
        member && name == 'replace' && receiver?.type == 'datetime.date'
        ? '{"year":2028}'
        : '{}';
  }

  void _discard() {
    usedNames.clear();
    objects = [];
    completed = null;
    result = null;
    tableOptions = {};
    filter.clear();
    expanded = false;
    failedCall = false;
    _draft('');
  }

  Future<ExplorerData> _functionRequest(ExplorerData message) async {
    final reply = await widget.request(message);
    if (mounted && reply['expired'] == true) {
      setState(() {
        _discard();
        error = reply['error'];
      });
    }
    return reply;
  }

  Future<void> _send(
    ExplorerData request, {
    bool initial = false,
    bool fieldRead = false,
  }) async {
    if (busy) return;
    if (request['op'] != 'list' && !initial) {
      FocusManager.instance.primaryFocus?.unfocus();
    }
    setState(() {
      busy = true;
      failedCall = false;
      error = null;
    });
    final active = ++generation;
    final reply = await widget.request({
      'action': 'workspace',
      'request': request,
    });
    if (!mounted || active != generation) return;
    setState(() {
      busy = false;
      if (reply['ok'] != true) {
        if (reply['expired'] == true) {
          _discard();
        } else if (request['op'] == 'call' || request['op'] == 'invoke') {
          failedCall = true;
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted && recoveryFocus.context != null) {
              recoveryFocus.requestFocus();
            }
          });
          description?['has_grant'] = false;
        }
        error = reply['error'] ?? 'Check the outcome before trying again.';
        return;
      }
      objects = (reply['objects'] as List).cast<ExplorerData>();
      if (request['op'] == 'reset') usedNames.clear();
      usedNames.addAll(objects.map((obj) => obj['label'] as String));
      if (reply['description'] case ExplorerData info) {
        description = info;
        final index = initial ? widget.initialVariant : null;
        final count = (info['variants'] as List?)?.length ?? 0;
        _loadFields(
          index != null && index >= 0 && index < count
              ? index
              : info['variant'] ?? 0,
          draft: initial ? widget.initial : const {},
        );
      }
      if (request['op'] == 'revoke') description?['has_grant'] = false;
      if (reply['result'] != null ||
          {'release', 'reset'}.contains(request['op'])) {
        completed =
            request['op'] == 'invoke' &&
                reply['result']?['preview']?['kind'] == 'none'
            ? (
                token: receiver!.token,
                label: receiver!.label,
                method: request['name'] as String,
              )
            : null;
        result = reply['result'];
        tableOptions = {
          for (final key in ['columns', 'sort', 'descending', 'query'])
            if (request.containsKey(key)) key: request[key],
        };
        if (!request.containsKey('offset')) {
          expanded = false;
          filter.clear();
          if (request['op'] == 'call' && !fieldRead) {
            label.clear();
            if (request['approval'] == 'session') {
              description?['has_grant'] = true;
            }
          } else if (!fieldRead && request['op'] != 'inspect') {
            _draft('');
          }
        }
        if (result != null) _reveal(previewStart);
      }
    });
    if ((request['op'] == 'source' || request['op'] == 'function_options') &&
        request['prefix'] != true &&
        reply['ok'] == false &&
        reply['recoverable'] == true) {
      final review = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Export earlier steps?'),
          scrollable: true,
          content: Text(
            reply['guarded'] == true
                ? 'Only steps before the first replay stop can become a function. The guarded operation and all later steps will be omitted. Export Python keeps the whole script with its stops.'
                : reply['interrupted'] == true
                ? 'The worker stopped. Review the earlier Python and check for effects before running it. The interrupted action will not be repeated.'
                : 'Review the Python up to the first failure. The failed operation may have changed objects or files. Exporting cannot undo those changes.',
          ),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(
                reply['guarded'] == true
                    ? 'Use earlier steps'
                    : 'Export before failure',
              ),
            ),
          ],
        ),
      );
      if (mounted && review == true) {
        await _send({'op': request['op'], 'prefix': true});
      }
      return;
    }
    if (reply['options'] case ExplorerData options) {
      await showDialog<void>(
        context: context,
        builder: (_) =>
            _WorkflowFunction(options: options, request: _functionRequest),
      );
      return;
    }
    if (reply['history'] case List steps) {
      final export = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Operation history'),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              if (steps.isEmpty) const Text('No operations yet.'),
              for (final step in steps)
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _readable(
                      step['callable'],
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    Text(
                      step['status'] == 'failed'
                          ? "Attempted name · ${step['label']}"
                          : "Result · ${step['label']}",
                    ),
                    Text(
                      [
                        step['status'],
                        if (step['exception'] != null) step['exception'],
                        switch (step['replay']) {
                          'consequential' => 'Stop before replay',
                          'review' => 'Review before replay',
                          _ => 'Effects unknown',
                        },
                      ].join(' · '),
                    ),
                  ],
                ),
            ],
          ),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
            if (steps.any((step) => step['status'] == 'failed'))
              TextButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Review Python export'),
              ),
          ],
        ),
      );
      if (mounted && export == true) await _send({'op': 'source'});
    } else if (reply['suggestions'] case List hints) {
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text('Inputs for $method'),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 10,
            children: [
              const Text(
                'Type names are hints. Check that the method accepts the chosen object by keyword.',
              ),
              if (hints.isEmpty)
                const Text(
                  'No simple type hints found. You can still append an object by position.',
                ),
              for (final hint in hints) ...[
                Text(
                  "${hint['parameter']} · ${hint['type']}",
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                if (hint['tokens'].isEmpty)
                  const Text('No matching objects in this session.'),
                for (final item in objects)
                  if (hint['tokens'].contains(item['token']))
                    TextButton(
                      onPressed: () {
                        setState(() => namedObjects[hint['parameter']] = item);
                        Navigator.pop(context);
                      },
                      child: Text(
                        "Use ${item['label']} for ${hint['parameter']}",
                      ),
                    ),
              ],
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } else if (reply['saved'] case String file) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Saved $file in the launch folder.')),
      );
    } else if (reply['source'] case String source) {
      final prefix = request['prefix'] == true;
      String filename = prefix ? 'before_failure.py' : 'workflow.py';
      final save = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          scrollable: true,
          title: Text(prefix ? 'Python before failure' : 'Python history'),
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              if (prefix)
                const Text(
                  'The failed operation and all later steps are excluded.',
                ),
              const Text(
                'Review inputs before sharing. Running this code can repeat writes and other effects.',
              ),
              _readable(source.isEmpty ? 'No operations yet.' : source),
              if (source.isNotEmpty && reply['digest'] != null)
                TextFormField(
                  autofillHints: null,
                  initialValue: filename,
                  onChanged: (value) => filename = value.trim(),
                  decoration: const InputDecoration(
                    labelText: 'Python filename',
                    helperText: 'Create a new .py file in the launch folder.',
                    helperMaxLines: 2,
                  ),
                ),
            ],
          ),
          actions: [
            if (source.isNotEmpty && reply['digest'] != null)
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Save Python'),
              ),
            if (source.isNotEmpty)
              TextButton.icon(
                icon: const Icon(Icons.copy),
                label: const Text('Copy Python'),
                onPressed: () async {
                  try {
                    await Clipboard.setData(ClipboardData(text: source));
                    if (context.mounted) Navigator.pop(context);
                  } catch (_) {
                    if (context.mounted) {
                      await showDialog<void>(
                        context: context,
                        builder: (context) => AlertDialog(
                          content: const Text(
                            'Clipboard unavailable. Select the Python to copy it manually.',
                          ),
                          actions: [
                            TextButton(
                              onPressed: () => Navigator.pop(context),
                              child: const Text('OK'),
                            ),
                          ],
                        ),
                      );
                    }
                  }
                },
              ),
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );
      if (save == true && mounted) {
        await _send({
          'op': 'save',
          if (prefix) 'prefix': true,
          'filename': filename,
          'digest': reply['digest'],
        });
      }
    }
    if (reply['ok'] == true && request['op'] == 'revoke' && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Session approvals revoked.')),
      );
    }
  }

  Future<void> _run() async {
    if (busy) return;
    final name = target.text.trim();
    final dot = name.lastIndexOf('.');
    if (method == null && (dot <= 0 || dot == name.length - 1)) {
      _inputError('Enter a module and callable, such as PIL.Image.new.');
      return;
    }
    Object? positional, named;
    late String literalArgs, literalKeywords;
    try {
      if (raw) {
        positional = jsonDecode(args.text);
        named = jsonDecode(kwargs.text);
      } else {
        (positional, named) = _values();
      }
      // Never execute a silently rounded integer, including when a previous
      // approval would otherwise allow the browser to skip the review.
      Object? display(Object? value) {
        if (value is num && !value.isFinite) {
          throw JsonUnsupportedObjectError(value);
        }
        if (kIsWeb && value is int && value.abs() > 9007199254740991) {
          throw const FormatException(
            'This browser cannot preserve integers beyond ±9007199254740991. Use hug tui for this call.',
          );
        }
        if (value is Map && value.length == 1 && value.containsKey(r'$ref')) {
          final item = objects
              .where((o) => o['token'] == value[r'$ref'])
              .firstOrNull;
          return {'object': item?['label'] ?? 'expired'};
        }
        if (value is List) return value.map(display).toList();
        if (value is Map) return value.map((k, v) => MapEntry(k, display(v)));
        return value;
      }

      literalArgs = jsonEncode(display(positional));
      literalKeywords = jsonEncode(display(named));
    } on JsonUnsupportedObjectError {
      _inputError('Use finite JSON numbers.');
      return;
    } on FormatException catch (e) {
      if (!raw || (positional is List && named is Map)) {
        _inputError(e.message);
        return;
      }
    }
    if (positional is! List || named is! Map) {
      _inputError(
        'Use a JSON list for arguments and a JSON object for keywords.',
      );
      return;
    }
    if (raw && namedObjects.keys.any(named.containsKey)) {
      _inputError(
        'A keyword has both a literal and an object. Remove one before running.',
      );
      return;
    }
    final action = method == null ? name : "${receiver!.label}.$method";
    final onceOnly = description?['requires_once'] != false;
    final approval = granted
        ? 'previous'
        : await showDialog<String>(
            context: context,
            builder: (context) => AlertDialog(
              scrollable: true,
              title: Text('Run $action?'),
              content: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 10,
                children: [
                  const Text(
                    'Only run trusted Python. Imports and calls can read or change files and use the network with your account’s access.',
                  ),
                  if (description?['origin'] case String origin
                      when origin.isNotEmpty)
                    _readable('Origin · $origin'),
                  if (method != null) Text("Receiver · ${receiver!.type}"),
                  _readable(
                    'Arguments · $literalArgs\nKeywords · $literalKeywords',
                  ),
                  for (final entry in namedObjects.entries)
                    Text(
                      "${entry.key} = ${entry.value['label']} · ${entry.value['type']}",
                    ),
                  for (final field in parameters)
                    if (namedObjects[field['name']] case ExplorerData item)
                      if (_referenceAdvice(field, item) case String advice)
                        _advice(advice),
                  for (final ref in references)
                    Text("+ ${ref['label']} · ${ref['type']}"),
                  if (description?['replay'] == 'unknown')
                    const Text(
                      'Effects unknown. Review what this operation can change before running or replaying it.',
                    ),
                  if (description?['replay'] == 'consequential')
                    const Text(
                      'Exported Python stops before this operation for review.',
                    ),
                  if (savingImage)
                    const Text(
                      'Saving can overwrite an existing file. Check the destination before running.',
                    ),
                  if (onceOnly)
                    const Text(
                      'This operation requires one-time approval. Check destinations and possible effects before continuing.',
                    )
                  else
                    const Text(
                      kIsWeb
                          ? 'Session approval covers this operation with other inputs until revoked or the session ends. Tabs using this private link share the session.'
                          : 'Session approval covers this operation with other inputs until revoked or the session ends.',
                    ),
                ],
              ),
              actions: [
                TextButton(
                  autofocus: true,
                  onPressed: () => Navigator.pop(context),
                  child: const Text('Cancel'),
                ),
                if (!onceOnly)
                  TextButton(
                    onPressed: () => Navigator.pop(context, 'session'),
                    child: const Text('Approve for session'),
                  ),
                FilledButton(
                  onPressed: () => Navigator.pop(context, 'once'),
                  child: const Text('Run once'),
                ),
              ],
            ),
          );
    if (!mounted || approval == null) return;
    await _send({
      if (method == null) ...{
        'op': 'call',
        'module': name.substring(0, dot),
        'name': name.substring(dot + 1),
      } else ...{
        'op': 'invoke',
        'token': receiver!.token,
        'name': method,
      },
      'revision':
          (raw ? null : description!['variants']?[variant]?['revision']) ??
          description!['revision'],
      'args': [
        ...positional,
        for (final ref in references) {r'$ref': ref['token']},
      ],
      'kwargs': {
        ...named,
        if (raw)
          for (final entry in namedObjects.entries)
            entry.key: {r'$ref': entry.value['token']},
      },
      if (label.text.trim().isNotEmpty) 'label': label.text.trim(),
      if (approval != 'previous') 'approval': approval,
    });
  }

  Future<void> _attribute(ExplorerData item) async {
    // Pin getattr itself before approval without replacing the current form.
    // This reads its declaration only. The property stays unevaluated.
    if (busy) return;
    setState(() {
      busy = true;
      failedCall = false;
      error = null;
    });
    final active = ++generation;
    final reply = await widget.request({
      'action': 'workspace',
      'request': {'op': 'describe', 'module': 'builtins', 'name': 'getattr'},
    });
    if (!mounted || active != generation) return;
    final revision = reply['description']?['revision'];
    setState(() => busy = false);
    if (reply['ok'] != true || revision is! String || revision.isEmpty) {
      setState(() {
        if (reply['expired'] == true) _discard();
        error = reply['error'] ?? 'Could not prepare the field read.';
      });
      return;
    }
    // Suggestions are local strings, never the result of probing a property.
    final fields = switch (item['type']) {
      'PIL.Image.Image' ||
      'PIL.PngImagePlugin.PngImageFile' ||
      'PIL.JpegImagePlugin.JpegImageFile' => [
        'size',
        'mode',
        'width',
        'height',
      ],
      'pandas.DataFrame' => ['columns', 'dtypes', 'shape', 'index'],
      'pandas.Series' => ['name', 'dtype', 'shape', 'index'],
      'numpy.ndarray' => ['shape', 'dtype', 'ndim', 'size'],
      'datetime.date' || 'datetime.datetime' => ['year', 'month', 'day'],
      'pathlib.PurePosixPath' || 'pathlib.PureWindowsPath' => [
        'name',
        'suffix',
        'stem',
        'parts',
        'parent',
      ],
      'pint.registry.Quantity' => ['magnitude', 'units'],
      _ => const <String>[],
    };
    attribute.clear();
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text("Read a field of ${item['label']}?"),
        scrollable: true,
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 14,
          children: [
            Text("Receiver · ${item['type']}"),
            const Text(
              'Python getattr can run a property and other code with your account’s access. Only approve a trusted public field.',
            ),
            if (fields.isNotEmpty)
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final field in fields)
                    OutlinedButton(
                      autofocus: field == fields.first,
                      onPressed: () {
                        attribute.text = field;
                        attributeFocus.requestFocus();
                      },
                      child: Text(field),
                    ),
                ],
              ),
            TextField(
              autofillHints: null,
              autofocus: fields.isEmpty,
              controller: attribute,
              focusNode: attributeFocus,
              decoration: const InputDecoration(labelText: 'Public field'),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, attribute.text.trim()),
            child: const Text('Read once'),
          ),
        ],
      ),
    );
    if (!mounted || name == null) return;
    if (name.isEmpty || name.startsWith('_')) {
      setState(() => error = 'Enter a public field name.');
      return;
    }
    await _send({
      'op': 'call',
      'module': 'builtins',
      'name': 'getattr',
      'revision': revision,
      'approval': 'once',
      'args': [
        {r'$ref': item['token']},
        name,
      ],
      'kwargs': <String, dynamic>{},
    }, fieldRead: true);
  }

  Future<void> _forget(bool all) async {
    final title = all ? 'Reset workspace' : "Release ${result!['label']}";
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('$title?'),
        scrollable: true,
        content: Text(
          all
              ? 'Forget the session’s objects and history. This cannot undo Python effects.'
              : 'Remove this reference. Other objects may still use the same value.',
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(title),
          ),
        ],
      ),
    );
    if (yes == true && mounted) {
      await _send(
        all ? {'op': 'reset'} : {'op': 'release', 'token': result!['token']},
      );
    }
  }

  Widget? get _nameSuggestion {
    final base = switch (method ?? target.text.trim()) {
      'PIL.Image.new' || 'PIL.Image.open' => 'image',
      'datetime.date' => 'date',
      'collections.Counter' => 'counts',
      'pathlib.PurePath' => 'path',
      'pandas.DataFrame' || 'pandas.read_csv' => 'table',
      'numpy.array' => 'array',
      'pint.Quantity' => 'quantity',
      'resize' => 'resized',
      'crop' => 'cropped',
      'rotate' => 'rotated',
      'sort_values' => 'sorted_rows',
      'describe' => 'summary',
      'groupby' => 'groups',
      'sum' => 'total',
      _ => null,
    };
    if (base == null) return null;
    var name = base;
    for (var i = 2; usedNames.contains(name); i++) {
      name = '${base}_$i';
    }
    return ValueListenableBuilder(
      valueListenable: label,
      builder: (context, value, _) => value.text.isEmpty
          ? TextButton(
              onPressed: busy ? null : () => label.text = name,
              child: Text('Use $name'),
            )
          : const SizedBox.shrink(),
    );
  }

  Widget _form() => Column(
    key: formStart,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 14,
    children: [
      if (method == null) ...[
        Text('Call Python', style: Theme.of(context).textTheme.titleLarge),
        _draftInput(
          target,
          targetFocus,
          TextField(
            focusNode: targetFocus,
            autofillHints: null,
            controller: target,
            readOnly: busy,
            onSubmitted: (_) => _describe(),
            onChanged: (_) => setState(() {
              description = null;
              _disposeFields();
              references.clear();
              namedObjects.clear();
              args.text = '[]';
              kwargs.text = '{}';
              error = null;
            }),
            decoration: InputDecoration(
              labelText: 'Module and callable',
              hintText: 'PIL.Image.new',
              suffixIcon: PopupMenuButton<String>(
                tooltip: 'Load example',
                icon: const Icon(
                  Icons.auto_stories_outlined,
                  semanticLabel: kIsWeb ? null : 'Load example',
                ),
                onSelected: (name) => _select(name),
                itemBuilder: (_) => [
                  for (final name in examples.keys)
                    PopupMenuItem(value: name, child: Text(name)),
                ],
              ),
            ),
          ),
        ),
        if (target.text.isEmpty && result != null) ...[
          if (completed != null)
            const Text(
              'Inspect the original object to check for changes. Opening it again does not repeat the method.',
            )
          else ...[
            Text(
              "Continue with ${result!['label']}",
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const Text(
              'Choose a method on the selected object, or load another callable and use the layers button beside an input to pass a session object.',
            ),
          ],
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              icon: const Icon(Icons.history),
              label: const Text('View operation history'),
              onPressed: () => _send({'op': 'history'}),
            ),
          ),
        ],
        if (target.text.isEmpty && result == null)
          Align(
            alignment: Alignment.centerLeft,
            child: ActionChip(
              label: const Text('Try PIL.Image.new'),
              onPressed: () => _select('PIL.Image.new'),
            ),
          ),
      ] else
        Row(
          children: [
            Expanded(
              child: Text(
                "${receiver!.label}.$method",
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            TextButton(
              onPressed: () => setState(() => _draft('')),
              child: const Text('New call'),
            ),
          ],
        ),
      if (description == null) ...[
        if (method != null || target.text.trim().isNotEmpty)
          FilledButton.tonal(
            onPressed: busy || method == null && target.text.trim().isEmpty
                ? null
                : () => _describe(),
            child: const Text('Load inputs'),
          ),
      ] else ...[
        if (description!['variants'] case List variants
            when variants.length > 1)
          DropdownButtonFormField<int>(
            initialValue: variant,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Overload'),
            items: [
              for (final (i, v) in variants.indexed)
                DropdownMenuItem(
                  value: i,
                  child: Text(
                    "${i + 1} · ${v['signature']}",
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: (i) => setState(() {
              args.text = '[]';
              kwargs.text = '{}';
              _loadFields(i!);
            }),
          ),
        _readable(
          (description!['variants']?[variant]?['signature'] ??
                  description!['signature'])
              as String,
          style: Theme.of(context).textTheme.titleSmall,
        ),
        if (description!['doc'] case String doc when doc.isNotEmpty)
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: Text(
              doc.split('\n\n').first.replaceAll('\n', ' '),
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
            ),
            expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
            children: [_readable(doc)],
          ),
        if (description!['reason'] case String reason) _readable(reason),
        if (parameters.isNotEmpty)
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            value: raw,
            title: const Text('Raw JSON'),
            subtitle: const Text(
              'Use separate argument lists instead of the form.',
            ),
            onChanged: (v) => setState(() {
              raw = v;
              namedObjects.clear();
              references.clear();
            }),
          ),
        if (savingImage)
          Text(
            'Choose a destination in ${raw ? 'Arguments, e.g. ["thumbnail.png"]' : 'fp, e.g. thumbnail.png'}. Relative paths start in the Python working directory. Saving can overwrite files.',
          ),
        if (target.text == 'operator.getitem' && method == null && !raw)
          const Text(
            'Use the original object for a. Enter a key, column name or index for b. List indexes start at 0. Sorting and filtering the preview do not change the object.',
          ),
        if (raw) ...[
          TextField(
            autofillHints: null,
            controller: args,
            maxLines: 4,
            minLines: 1,
            decoration: const InputDecoration(
              labelText: 'Arguments · JSON list',
            ),
          ),
          if (objects.isNotEmpty)
            Wrap(
              spacing: 6,
              children: [
                for (final (index, ref) in references.indexed)
                  _binding(
                    "+ ${ref['label']}",
                    () => setState(() => references.removeAt(index)),
                  ),
                for (final entry in namedObjects.entries)
                  _binding(
                    "${entry.key} = ${entry.value['label']}",
                    () => setState(() => namedObjects.remove(entry.key)),
                  ),
                PopupMenuButton<ExplorerData>(
                  tooltip: 'Append a live object',
                  onSelected: (item) => setState(() => references.add(item)),
                  itemBuilder: (_) => [
                    for (final item in objects)
                      PopupMenuItem(
                        value: item,
                        child: Text("${item['label']} · ${item['type']}"),
                      ),
                  ],
                  child: const Chip(
                    avatar: Icon(Icons.add),
                    label: Text('Append object'),
                  ),
                ),
              ],
            ),
          TextField(
            autofillHints: null,
            controller: kwargs,
            maxLines: 4,
            minLines: 1,
            decoration: const InputDecoration(
              labelText: 'Keywords · JSON object',
            ),
          ),
        ] else ...[
          for (final p in parameters.take(3)) _parameter(p),
          if (parameters.length > 3)
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              title: Text('More inputs · ${parameters.length - 3}'),
              initiallyExpanded: parameters
                  .skip(3)
                  .any(
                    (p) =>
                        p['required'] == true ||
                        arguments[p['name']]!.text.isNotEmpty,
                  ),
              children: [
                for (final p in parameters.skip(3))
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: _parameter(p),
                  ),
              ],
            ),
        ],
        if (method != null)
          TextButton(
            onPressed: () => _send({
              'op': 'suggestions',
              'token': receiver!.token,
              'name': method,
            }),
            child: const Text('Find matching objects'),
          ),
        TextField(
          autofillHints: null,
          controller: label,
          decoration: InputDecoration(
            labelText: 'Result name (optional)',
            helperText: 'Leave blank for an automatic name.',
            helperMaxLines: 2,
            floatingLabelBehavior: FloatingLabelBehavior.always,
            suffixIcon: _nameSuggestion,
          ),
        ),
        if (receiver case final bound? when bound.token != result?['token'])
          Text(
            "Viewing ${result!['label']}. This call still uses ${bound.label}.${bound.method}.",
          ),
        FilledButton.icon(
          onPressed: busy ? null : _run,
          icon: const Icon(Icons.play_arrow),
          label: Text(
            granted ? 'Run · Approved for session' : 'Review and run',
          ),
        ),
      ],
    ],
  );

  Widget _methods(List<String> members) {
    const common = [
      'resize',
      'convert',
      'crop',
      'rotate',
      'save',
      'copy',
      'paste',
      'isoformat',
      'weekday',
      'replace',
      'most_common',
      'update',
      'with_suffix',
      'head',
      'describe',
      'sort_values',
      'sum',
      'to',
    ];
    final priority = switch (result?['type']) {
      'pandas.DataFrame' => const [
        'head',
        'describe',
        'sort_values',
        'groupby',
      ],
      'pandas.Series' => const ['head', 'describe', 'sum', 'sort_values'],
      _ => const <String>[],
    };
    final preferred = {...priority, ...common}.where(members.contains).toSet();
    final matches = filter.text.isEmpty
        ? [...preferred, ...members.where((m) => !preferred.contains(m))]
        : members
              .where((s) => s.toLowerCase().contains(filter.text.toLowerCase()))
              .toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 10,
      children: [
        TextField(
          autofillHints: null,
          controller: filter,
          // Leave room for the first match below the field while typing.
          scrollPadding: const EdgeInsets.fromLTRB(20, 20, 20, 80),
          onChanged: (_) => setState(() => expanded = false),
          decoration: const InputDecoration(
            prefixIcon: Icon(Icons.search),
            labelText: 'Find a method',
          ),
        ),
        if (matches.isEmpty) const Text('No matching methods.'),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final member in matches.take(expanded ? matches.length : 8))
              OutlinedButton(
                onPressed: () {
                  _select(member, member: true);
                  _reveal(formStart);
                },
                child: Text(member),
              ),
            if (matches.length > 8)
              TextButton(
                onPressed: () => setState(() => expanded = !expanded),
                child: Text(
                  expanded ? 'Show fewer' : 'All ${matches.length} methods',
                ),
              ),
          ],
        ),
      ],
    );
  }

  // The preview may contain clipped keys and reordered rows. Bind only the
  // original object and let the user specify the exact Python key for review.
  Future<void> _selectItem(ExplorerData item) async {
    setState(() => _draft('operator.getitem'));
    await _describe();
    if (!mounted ||
        description == null ||
        raw ||
        parameters.length != 2 ||
        parameters.first['name'] != 'a' ||
        parameters.last['name'] != 'b') {
      return;
    }
    setState(() => namedObjects['a'] = item);
    _reveal(formStart);
  }

  Widget _objects() {
    final item = result;
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(
          'Session objects · ${objects.length}',
          key: previewStart,
          style: theme.textTheme.titleLarge,
        ),
        if (objects.isEmpty)
          const Text(
            'Run a call to keep its result here. Select a result to inspect it or call a method. Objects stay in the local Python process until released or closed.',
          ),
        Wrap(
          spacing: 6,
          children: [
            for (final obj in objects)
              ChoiceChip(
                label: Text(obj['label']),
                selected: obj['token'] == item?['token'],
                onSelected: (_) =>
                    _send({'op': 'inspect', 'token': obj['token']}),
              ),
          ],
        ),
        if (item != null) ...[
          Row(
            children: [
              Expanded(
                child: _readable(
                  "${item['label']} · ${item['type']}",
                  style: theme.textTheme.titleMedium,
                ),
              ),
              if (completed == null)
                _iconAction(
                  label: 'View preview data',
                  icon: Icons.data_object,
                  onPressed: () => _previewData(item['preview']),
                ),
              IconButton(
                tooltip: 'Read a field',
                icon: const Icon(
                  Icons.manage_search,
                  semanticLabel: kIsWeb ? null : 'Read a field',
                ),
                onPressed: () => _attribute(item),
              ),
              TextButton(
                onPressed: () => _forget(false),
                child: const Text('Release'),
              ),
            ],
          ),
          if (completed case final action?)
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Semantics(
                  liveRegion: true,
                  child: Text(
                    "${action.label}.${action.method} returned None.",
                  ),
                ),
                TextButton(
                  onPressed: () =>
                      _send({'op': 'inspect', 'token': action.token}),
                  child: Text("Inspect ${action.label}"),
                ),
              ],
            )
          else
            _preview(item['preview']),
          if (const {
            'list',
            'dict',
            'tuple',
            'collections.Counter',
            'pandas.DataFrame',
            'pandas.Series',
            'numpy.ndarray',
          }.contains(item['type']))
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton.icon(
                icon: const Icon(Icons.data_object),
                label: const Text('Select item'),
                onPressed: () => _selectItem(item),
              ),
            ),
          if ((item['members'] as List).isNotEmpty)
            _methods((item['members'] as List).cast<String>()),
        ],
      ],
    );
  }

  Widget _tree(ExplorerData node, String label) => ExpansionTile(
    title: Text("$label · ${node['type']} (${node['count']})"),
    childrenPadding: const EdgeInsets.only(left: 12),
    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final pair in node['items'])
        if (pair[1] case ExplorerData child)
          _tree(child, pair[0])
        else
          _readable("${pair[0]} · ${pair[1]}"),
      if (node['items'].length < node['count'])
        const Text('Some items are hidden or omitted.'),
    ],
  );

  ExplorerData tableOptions = {};

  Future<void> _filterTable(List<String> columns) async {
    var query = tableOptions['query'] as String? ?? '';
    final selected =
        (tableOptions['columns'] as List?)?.cast<int>().toSet() ??
        Iterable<int>.generate(columns.length).toSet();
    final options = await showDialog<ExplorerData>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, refresh) => AlertDialog(
          scrollable: true,
          title: const Text('Filter and choose columns'),
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 12,
            children: [
              const Text(
                'This view uses up to 1,000 rows. It leaves the Python object unchanged.',
              ),
              TextFormField(
                autofillHints: null,
                initialValue: query,
                decoration: const InputDecoration(labelText: 'Filter rows'),
                onChanged: (value) => query = value,
              ),
              Wrap(
                spacing: 6,
                children: [
                  for (final (i, name) in columns.indexed)
                    FilterChip(
                      label: Text(name),
                      selected: selected.contains(i),
                      onSelected: (v) => refresh(() {
                        if (v) {
                          selected.add(i);
                        } else {
                          selected.remove(i);
                        }
                      }),
                    ),
                ],
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, <String, dynamic>{}),
              child: const Text('Reset view'),
            ),
            FilledButton(
              onPressed: selected.isEmpty
                  ? null
                  : () => Navigator.pop(context, <String, dynamic>{
                      'query': query,
                      'columns': selected.toList()..sort(),
                      if (selected.contains(tableOptions['sort'])) ...{
                        'sort': tableOptions['sort'],
                        'descending': tableOptions['descending'],
                      },
                    }),
              child: const Text('Apply view'),
            ),
          ],
        ),
      ),
    );
    if (options != null && mounted) _inspect(options);
  }

  void _inspect(ExplorerData options, {int offset = 0}) {
    _send({
      'op': 'inspect',
      'token': result!['token'],
      'offset': offset,
      ...options,
    });
  }

  Widget _table(ExplorerData preview) {
    final columns = (preview['columns'] as List).cast<String>();
    final all =
        (preview['all_columns'] as List?)?.cast<String>() ??
        (preview['kind'] == 'table' ? columns : null);
    final visible =
        (tableOptions['columns'] as List?)?.cast<int>() ??
        List.generate(columns.length, (i) => i);
    final sort = tableOptions['sort'] as int?;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (all != null) ...[
          // Chromium exposes a DataColumn as a header without a button role.
          // Keep sorting available to keyboard and screen reader users.
          Wrap(
            spacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              TextButton.icon(
                onPressed: () => _filterTable(all),
                icon: const Icon(Icons.tune),
                label: const Text('Filter and choose columns'),
              ),
              PopupMenuButton<(int, bool)>(
                tooltip: 'Sort rows',
                icon: const Icon(
                  Icons.sort,
                  semanticLabel: kIsWeb ? null : 'Sort rows',
                ),
                onSelected: (order) => _inspect({
                  ...tableOptions,
                  'sort': order.$1,
                  'descending': order.$2,
                }),
                itemBuilder: (_) => [
                  for (final i in visible)
                    for (final descending in [false, true])
                      PopupMenuItem(
                        value: (i, descending),
                        child: Text(
                          "${all[i]} · ${descending ? 'Descending' : 'Ascending'}",
                        ),
                      ),
                ],
              ),
            ],
          ),
          if (sort != null && sort < all.length)
            Text(
              "Sorted by ${all[sort]} · ${tableOptions['descending'] == true ? 'Descending' : 'Ascending'}",
            ),
          if ((tableOptions['query'] ?? '') != '')
            _readable("Filter · ${tableOptions['query']}"),
          if (preview['limited'] == true)
            const Text('View limited to the first 1,000 rows.'),
        ],
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: DataTable(
            columnSpacing: 24,
            horizontalMargin: 8,
            sortColumnIndex: sort != null && visible.contains(sort)
                ? visible.indexOf(sort)
                : null,
            sortAscending: tableOptions['descending'] != true,
            columns: [
              for (final (i, name) in columns.indexed)
                DataColumn(
                  label: Text(name),
                  onSort: all == null
                      ? null
                      : (_, asc) => _inspect({
                          ...tableOptions,
                          'sort': visible[i],
                          'descending': !asc,
                        }),
                ),
            ],
            rows: [
              for (final row in preview['rows'])
                DataRow(
                  // Keep cell text selectable and readable, but let Tab
                  // reach the next action without visiting every value.
                  cells: [
                    for (final value in row)
                      DataCell(ExcludeFocusTraversal(child: _readable(value))),
                  ],
                ),
            ],
          ),
        ),
      ],
    );
  }

  Future<void> _convert({String? encoding}) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(
          encoding == null
              ? 'Take the next 20 items?'
              : 'Read bytes as ${encoding.toUpperCase()}?',
        ),
        content: Text(
          encoding == null
              ? 'Advancing this iterator runs Python and can have side effects. Consumed items cannot be restored.'
              : 'The converted text will be kept as a new session object. Check for sensitive content before sharing.',
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Run once'),
          ),
        ],
      ),
    );
    if (yes == true && mounted) {
      await _send({
        'token': result!['token'],
        'approval': 'once',
        if (encoding == null) ...{
          'op': 'take',
          'limit': 20,
        } else ...{
          'op': 'decode',
          'encoding': encoding,
        },
      });
    }
  }

  Future<void> _previewData(ExplorerData preview) async {
    // Deliberately project the visible page only. A session reply can also
    // contain opaque references, original column names and encoded images.
    final text = const JsonEncoder.withIndent('  ').convert({
      for (final key in [
        'kind',
        'text',
        'columns',
        'rows',
        'offset',
        'count',
        'limited',
        'tree',
      ])
        if (preview.containsKey(key)) key: preview[key],
    });
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Preview data'),
        scrollable: true,
        content: SizedBox(
          width: 520,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              const Text(
                'Only the current preview is included. Values may be shortened or formatted as text. Check for private data before copying.',
              ),
              _readable(
                text,
                style: const TextStyle(fontFamily: 'monospace', height: 1.4),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
          FilledButton.icon(
            icon: const Icon(Icons.copy),
            label: const Text('Copy preview'),
            onPressed: () async {
              try {
                await Clipboard.setData(ClipboardData(text: text));
              } catch (_) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(
                    const SnackBar(
                      content: Text(
                        'Clipboard unavailable. Select the preview to copy it manually.',
                      ),
                    ),
                  );
                }
                return;
              }
              if (!context.mounted) return;
              Navigator.pop(context);
              ScaffoldMessenger.of(
                context,
              ).showSnackBar(const SnackBar(content: Text('Preview copied.')));
            },
          ),
        ],
      ),
    );
  }

  Widget _preview(ExplorerData preview) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 10,
    children: [
      if (preview['png'] case String png) _imagePreview(png, preview['text']),
      _readable(preview['text']),
      if (preview['tree'] case ExplorerData tree)
        _tree(tree, 'Inspect fields')
      else if (preview['columns'] case List columns when columns.isNotEmpty)
        _table(preview),
      if (preview['kind'] == 'iterator')
        OutlinedButton(
          onPressed: () => _convert(),
          child: const Text('Take next 20'),
        ),
      if (preview['kind'] == 'bytes')
        Wrap(
          spacing: 8,
          children: [
            for (final encoding in ['utf-8', 'ascii', 'hex'])
              OutlinedButton(
                onPressed: () => _convert(encoding: encoding),
                child: Text(encoding.toUpperCase()),
              ),
          ],
        ),
      if (preview['count'] case int count when count > 20)
        Wrap(
          spacing: 8,
          children: [
            for (final delta in [-20, 20])
              if ((preview['offset'] + delta) >= 0 &&
                  (preview['offset'] + delta) < count)
                TextButton(
                  onPressed: () =>
                      _inspect(tableOptions, offset: preview['offset'] + delta),
                  child: Text(delta < 0 ? 'Previous rows' : 'Next rows'),
                ),
          ],
        ),
    ],
  );

  @override
  Widget build(BuildContext context) =>
      LayoutBuilder(builder: (context, bounds) => _workspace(bounds.maxWidth));

  Widget _workspace(double width) => Scaffold(
    appBar: AppBar(
      leading: _iconAction(
        label: MaterialLocalizations.of(context).backButtonTooltip,
        icon: Icons.arrow_back,
        onPressed: () => Navigator.maybePop(context),
      ),
      title: const Text('Objects'),
      actions: [
        if (busy) TextButton(onPressed: _stop, child: const Text('Stop')),
        if (width > 540)
          Tooltip(
            message: 'Export Python',
            child: TextButton.icon(
              onPressed: busy ? null : () => _send({'op': 'source'}),
              icon: const Icon(Icons.code),
              label: const Text('Export Python'),
            ),
          )
        else
          IconButton(
            tooltip: 'Export Python',
            onPressed: busy ? null : () => _send({'op': 'source'}),
            icon: const Icon(
              Icons.code,
              semanticLabel: kIsWeb ? null : 'Export Python',
            ),
          ),
        if (width > 760)
          TextButton.icon(
            onPressed: busy ? null : () => _send({'op': 'function_options'}),
            icon: const Icon(Icons.functions),
            label: const Text('Save as function'),
          )
        else
          IconButton(
            tooltip: 'Save as function',
            onPressed: busy ? null : () => _send({'op': 'function_options'}),
            icon: const Icon(
              Icons.functions,
              semanticLabel: kIsWeb ? null : 'Save as function',
            ),
          ),
        PopupMenuButton<String>(
          enabled: !busy,
          tooltip: 'Manage session',
          icon: const Icon(
            Icons.more_vert,
            semanticLabel: kIsWeb ? null : 'Manage session',
          ),
          onSelected: (op) => op == 'reset' ? _forget(true) : _send({'op': op}),
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'history', child: Text('Operation history')),
            PopupMenuItem(value: 'revoke', child: Text('Revoke approvals')),
            PopupMenuItem(value: 'reset', child: Text('Reset workspace')),
          ],
        ),
      ],
    ),
    body: SafeArea(
      child: Column(
        children: [
          if (busy) const LinearProgressIndicator(),
          if (error != null)
            ConstrainedBox(
              constraints: BoxConstraints(
                maxHeight:
                    MediaQuery.sizeOf(context).height *
                    (failedCall ? .30 : .22),
              ),
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Semantics(
                      // Flutter web announces the live node's own label.
                      // Replace the nested label without disabling selection.
                      container: kIsWeb,
                      liveRegion: true,
                      label: kIsWeb ? error : null,
                      excludeSemantics: kIsWeb,
                      child: _readable(
                        error!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                    if (failedCall)
                      TextButton.icon(
                        focusNode: recoveryFocus,
                        onPressed: () => _send({'op': 'history'}),
                        icon: const Icon(Icons.history),
                        label: const Text('Review history'),
                      ),
                  ],
                ),
              ),
            ),
          Expanded(
            child: AbsorbPointer(
              absorbing: busy,
              child: LayoutBuilder(
                builder: (context, box) {
                  Widget pane(Widget child) => SingleChildScrollView(
                    primary: false,
                    padding: const EdgeInsets.all(20),
                    child: child,
                  );
                  if (box.maxWidth < 760) {
                    // Keep the fixed app bar out of the scrolling tab order.
                    return FocusTraversalGroup(
                      child: pane(
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          spacing: 20,
                          children: [_form(), const Divider(), _objects()],
                        ),
                      ),
                    );
                  }
                  return Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      SizedBox(
                        width: box.maxWidth.clamp(760, 1100) * .43,
                        child: FocusTraversalGroup(child: pane(_form())),
                      ),
                      const VerticalDivider(width: 1),
                      Expanded(
                        child: FocusTraversalGroup(child: pane(_objects())),
                      ),
                    ],
                  );
                },
              ),
            ),
          ),
        ],
      ),
    ),
  );
}
