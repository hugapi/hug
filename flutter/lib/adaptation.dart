part of 'explorer.dart';

/// Only the static adapter generates source. Saving consumes one review.
class _Adaptation extends StatefulWidget {
  const _Adaptation({
    required this.module,
    required this.form,
    required this.request,
  });
  final String module;
  final ExplorerData form;
  final Future<ExplorerData> Function(ExplorerData) request;

  @override
  State<_Adaptation> createState() => _AdaptationState();
}

class _InvalidEntry implements Exception {
  const _InvalidEntry(this.label, this.message);
  final String label, message;
}

typedef _Draft = ({
  Map<String, String> values,
  Set<String> inputs,
  Set<String> omitted,
  String conversion,
  bool requiredOnly,
  bool plainText,
});

class _AdaptationState extends State<_Adaptation> {
  static const choices = {
    '': 'Generated default',
    'raw': 'Keep the original result',
    'image': 'Mode, size and pixel',
    'records': 'Table rows · records',
    'size': 'Image dimensions · .size',
    'mode': 'Image mode · .mode',
    'columns': 'Table columns · to_dict',
    'array': 'Array values · tolist',
    'items': 'First 100 items',
    'hex': 'Bytes as hexadecimal',
    'utf-8': 'Decode UTF-8',
    'ascii': 'Decode ASCII',
    'text': 'Convert with str',
  };
  final inputs = <String>{}, omitted = <String>{};
  final values = <String, String>{};
  final focus = <String, FocusNode>{};
  _InvalidEntry? invalid;
  bool plainText = false;
  String conversion = '';
  bool requiredOnly = false, busy = false;
  ExplorerData? preview, receipt;
  String? error, copyStatus;
  final output = GlobalKey();
  final scroll = ScrollController();
  int revision = 0;
  _Draft? reviewed, previous, next;
  String? typing;

  String get target => "${widget.module}.${widget.form['name']}";
  String get filename => '${target.replaceAll('.', '_')}.py';
  String get function => widget.form['name'].split('.').last;

  @override
  void initState() {
    super.initState();
    FocusManager.instance.addListener(_revealFocus);
  }

  // Traversal can wrap in either direction. Recheck after layout, including
  // when a narrower viewport moves the same editor below the fold.
  Future<void> _revealFocus() async {
    await WidgetsBinding.instance.endOfFrame;
    if (!mounted || !scroll.hasClients) return;
    final focused = FocusManager.instance.primaryFocus?.context;
    if (focused == null || !focused.mounted) return;
    // Include the label, border and error message around the editable.
    final field = focused.findAncestorStateOfType<FormFieldState<String>>();
    final target = field?.context ?? focused;
    final viewport = Scrollable.maybeOf(target);
    if (viewport == null || viewport.position != scroll.position) return;
    final box = target.findRenderObject() as RenderBox;
    final top = box
        .localToGlobal(
          Offset.zero,
          ancestor: viewport.context.findRenderObject(),
        )
        .dy;
    final height = scroll.position.viewportDimension;
    final margin = field == null ? 0.0 : 12.0;
    if (top < margin || top + box.size.height > height - margin) {
      Scrollable.ensureVisible(
        target,
        alignment: box.size.height > height ? 0 : .35,
      );
    }
  }

  // On web the selectable text already has a keyboard stop. Its enclosing
  // SelectionArea otherwise takes a second Tab without updating DOM focus.
  Widget _selectable(String name, String text, {TextStyle? style}) {
    if (!kIsWeb) return _readable(text, style: style);
    return Semantics(
      container: true,
      child: SelectionArea(
        focusNode: focus.putIfAbsent(
          name,
          () => FocusNode(skipTraversal: true),
        ),
        child: Text(text, style: style),
      ),
    );
  }

  Future<void> _copy(String text, {bool command = false}) async {
    final current = preview ?? receipt;
    final status = await _requestCopy(text, command: command);
    if (mounted && current == (preview ?? receipt)) {
      setState(() => copyStatus = status);
    }
  }

  @override
  void dispose() {
    FocusManager.instance.removeListener(_revealFocus);
    for (final node in focus.values) {
      node.dispose();
    }
    scroll.dispose();
    super.dispose();
  }

  Iterable<String> get conversions sync* {
    yield '';
    yield 'raw';
    final annotation = (widget.form['returns'] ?? '').toString().replaceAll(
      RegExp('["\']'),
      '',
    );
    final hint = annotation.split('[').first.split('.').last;
    // Self on a class factory refers to its owner. Offer choices only.
    final frameFactory =
        widget.form['kind'] == 'classmethod' &&
        RegExp(r'^DataFrame\.\w+$').hasMatch(widget.form['name']) &&
        const {
          'Self',
          'typing.Self',
          'typing_extensions.Self',
        }.contains(annotation);
    if (hint == 'Image' && widget.module.startsWith('PIL.')) {
      yield 'image';
      yield 'size';
      yield 'mode';
    } else if (hint == 'bytes' || hint == 'bytearray') {
      yield* ['hex', 'utf-8', 'ascii'];
    } else if ((hint == 'DataFrame' || frameFactory) &&
        widget.module.split('.').first == 'pandas') {
      yield 'columns';
      yield 'records';
    } else if (['NDArray', 'ndarray'].contains(hint) ||
        widget.form['instance_type'] == 'numpy.ufunc') {
      yield 'array';
    } else if ([
      'Iterator',
      'Generator',
      'Iterable',
      'list',
      'tuple',
      'set',
    ].contains(hint)) {
      yield 'items';
    }
    yield 'text';
  }

  // Draft history contains only author choices, never source or save tokens.
  _Draft _snapshot() => (
    values: Map.of(values),
    inputs: Set.of(inputs),
    omitted: Set.of(omitted),
    conversion: conversion,
    requiredOnly: requiredOnly,
    plainText: plainText,
  );

  void _change(VoidCallback edit, {String? field}) {
    // Let the text field handle subsequent keystrokes without rebuilding the page.
    if (field != null && field == typing) {
      edit();
      return;
    }
    setState(() {
      previous = _snapshot();
      typing = field;
      next = null;
      edit();
    });
  }

  void _restore(_Draft draft, {bool redo = false}) {
    setState(() {
      final current = _snapshot();
      previous = redo ? current : null;
      next = redo ? null : current;
      if (draft == reviewed) reviewed = null;
      typing = null;
      values
        ..clear()
        ..addAll(draft.values);
      inputs
        ..clear()
        ..addAll(draft.inputs);
      omitted
        ..clear()
        ..addAll(draft.omitted);
      conversion = draft.conversion;
      requiredOnly = draft.requiredOnly;
      plainText = draft.plainText;
      invalid = null;
      error = null;
      revision++;
    });
  }

  bool get includeExample =>
      (values['Example inputs'] ?? '').isNotEmpty ||
      (values['Expected result'] ?? '').isNotEmpty;

  ExplorerData _review() {
    // Check syntax locally, but send the original digits to Python. Browser
    // numbers cannot represent every signed 64-bit example or default.
    String jsonText(String name) {
      final text = values[name] ?? '';
      if (name == 'Expected result' && plainText) return jsonEncode(text);
      if (text.isEmpty) {
        throw _InvalidEntry(
          name,
          name == 'Example inputs'
              ? 'Enter a JSON object. Use {} for no inputs.'
              : 'Enter an expected result or clear the example inputs.',
        );
      }
      final Object? value;
      try {
        value = jsonDecode(text);
      } on FormatException {
        throw _InvalidEntry(name, switch (name) {
          'Example inputs' =>
            'Enter valid JSON with double quotes around input names and text.',
          'Expected result' => 'Enter valid JSON or select Expect plain text to keep what you typed.',
          _ => 'Enter valid JSON. Use double quotes around text.',
        });
      }
      if (name == 'Example inputs') {
        if (value is! Map || value.values.any((v) => v is Map || v is List)) {
          throw _InvalidEntry(
            name,
            'Enter a JSON object with a scalar value for each input.',
          );
        }
      } else if (value is Map || value is List) {
        throw _InvalidEntry(
          name,
          'Enter one value, such as 4, true or "blue".',
        );
      }
      return text;
    }

    return {
      'action': 'adapt',
      'module': widget.module,
      'symbol': widget.form['name'],
      'variant': ?widget.form['variant'],
      'filename': values['Filename'] ?? filename,
      'function': values['Function name'] ?? function,
      'json_inputs': inputs.toList(),
      'required_only': requiredOnly,
      'conversion': conversion,
      'omit': omitted.toList(),
      if (!requiredOnly)
        'defaults': {
          for (final entry in values.entries)
            if (entry.key.startsWith('Default for ') &&
                entry.value.isNotEmpty &&
                !omitted.contains(entry.key.substring('Default for '.length)))
              entry.key.substring('Default for '.length): {
                'json': jsonText(entry.key),
              },
        },
      if (includeExample)
        'example': {
          'inputs_json': jsonText('Example inputs'),
          'expected_json': jsonText('Expected result'),
        },
    };
  }

  Future<void> _submit({bool save = false, bool reopen = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      copyStatus = null;
      typing = null;
      invalid = null;
      // A failed recheck must not leave a previous copy looking current.
      if (reopen) preview = null;
      error = null;
    });
    ExplorerData response;
    try {
      response = await widget.request(
        reopen
            ? {'action': 'adapt', 'reopen': receipt!['reopen']}
            : save
            ? {'action': 'save_adapt', 'review': preview!['review']}
            : _review(),
      );
    } on _InvalidEntry catch (e) {
      setState(() {
        busy = false;
        invalid = e;
        // Keep mounted editors and their browser accessibility values intact.
        if (focus[e.label]?.context?.mounted != true) revision++;
      });
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || invalid != e) return;
        final node = focus[e.label]!;
        node.requestFocus();
        if (node.context case final target?) {
          Scrollable.ensureVisible(target, alignment: .35);
        }
      });
      return;
    } on FormatException catch (e) {
      response = {'error': e.message};
    }
    if (!mounted) return;
    setState(() {
      busy = false;
      if (response['error'] case String message) {
        error = message;
      } else if (save) {
        reviewed = previous = next = null;
        receipt = response;
        preview = null;
      } else {
        preview = response;
      }
    });
    if (error == null) {
      scroll.jumpTo(0);
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (output.currentContext case final BuildContext anchor) {
        Scrollable.ensureVisible(anchor);
      }
    });
  }

  Widget _entry(String label, {String initial = '', String? hint}) =>
      TextFormField(
        key: ValueKey((revision, label)),
        initialValue: values[label] ?? initial,
        enabled: !busy,
        autocorrect: false,
        focusNode: focus.putIfAbsent(label, FocusNode.new),
        minLines: 1,
        maxLines: label == 'Expected result' || label == 'Example inputs'
            ? 5
            : 1,
        decoration: InputDecoration(
          labelText: label,
          hintText: hint,
          errorText: invalid?.label == label ? invalid?.message : null,
          errorMaxLines: 5,
        ),
        onChanged: (text) => _change(() {
          values[label] = text;
          if (invalid?.label == label) invalid = null;
        }, field: label),
      );

  Widget _parameter(ExplorerData field) {
    final String name = field['name'];
    final optional = field['required'] != true;
    final visible = !omitted.contains(name);
    final editable =
        !name.startsWith('new.') &&
        !name.startsWith('_') &&
        !(field['kind'] ?? '').startsWith('VAR_');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (optional && editable)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('Expose $name'),
            subtitle: Text("Library default · ${field['default']}"),
            value: visible,
            onChanged: busy
                ? null
                : (show) => _change(() {
                    if (show!) {
                      omitted.remove(name);
                    } else {
                      omitted.add(name);
                      inputs.remove(name);
                    }
                  }),
          )
        else
          Text('$name · ${optional ? 'Library default' : 'Required'}'),
        if (visible &&
            editable &&
            ['number', 'integer', 'text', 'boolean'].contains(field['control']))
          Padding(
            padding: const EdgeInsets.only(top: 10, bottom: 12),
            child: _entry('Default for $name', hint: 'Optional JSON value'),
          ),
      ],
    );
  }

  void _editChoices() {
    setState(() {
      copyStatus = null;
      reviewed = _snapshot();
      scroll.jumpTo(0);
      preview = null;
      error = null;
    });
  }

  @override
  Widget build(BuildContext context) => CallbackShortcuts(
    bindings: {
      if (!busy)
        const SingleActivator(
          LogicalKeyboardKey.escape,
        ): preview != null && receipt == null
            ? _editChoices
            : () => Navigator.maybePop(context),
    },
    child: FocusScope(
      autofocus: true,
      child: NotificationListener<ScrollMetricsNotification>(
        onNotification: (notification) {
          if (notification.depth == 0) _revealFocus();
          return false;
        },
        child: _page(context),
      ),
    ),
  );

  Widget _page(BuildContext context) {
    final form = widget.form;
    final fields = (form['parameters'] as List).cast<ExplorerData>();
    final saved = receipt == null
        ? null
        : "${receipt!['saved']}:${receipt!['function']}";
    final showCommands = !busy && error == null;
    final test = saved != null && includeExample
        ? 'hug test $saved --interfaces --examples all'
        : null;
    final theme = Theme.of(context).textTheme;
    final back = MaterialLocalizations.of(context).backButtonTooltip;
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          tooltip: back,
          icon: Icon(Icons.arrow_back, semanticLabel: kIsWeb ? null : back),
          onPressed: () => Navigator.maybePop(context),
        ),
        titleTextStyle: MediaQuery.sizeOf(context).width < 360
            ? theme.titleMedium
            : null,
        title: const Text('Adapt as Python'),
        actions: [
          if (preview == null && saved == null) ...[
            IconButton(
              tooltip: 'Undo last change',
              icon: const Icon(Icons.undo),
              onPressed: busy || previous == null
                  ? null
                  : () => _restore(previous!),
            ),
            IconButton(
              tooltip: 'Redo last change',
              icon: const Icon(Icons.redo),
              onPressed: busy || next == null
                  ? null
                  : () => _restore(next!, redo: true),
            ),
          ],
        ],
      ),
      bottomNavigationBar: copyStatus == null
          ? null
          : SafeArea(
              child: Semantics(
                liveRegion: true,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(copyStatus!),
                ),
              ),
            ),
      body: SafeArea(
        child: SingleChildScrollView(
          controller: scroll,
          padding: const EdgeInsets.all(20),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 14,
                children: [
                  _selectable(
                    'signature',
                    "${widget.module}.${form['name']}${form['signature']}",
                    style: theme.titleMedium,
                  ),
                  if (preview == null && saved == null) ...[
                    if (reviewed != null)
                      TextButton.icon(
                        onPressed: busy ? null : () => _restore(reviewed!),
                        icon: const Icon(Icons.restore),
                        label: const Text('Undo edits'),
                      ),
                    if (!form['name'].contains('.')) ...[
                      Align(
                        alignment: Alignment.centerLeft,
                        child: TextButton.icon(
                          icon: const Icon(Icons.layers_outlined),
                          label: const Text('Try library inputs in Objects'),
                          onPressed: busy
                              ? null
                              : () => Navigator.push<void>(
                                  context,
                                  MaterialPageRoute(
                                    builder: (_) => _ObjectWorkspace(
                                      target: target,
                                      request: widget.request,
                                      initialVariant: form['variant'],
                                    ),
                                  ),
                                ),
                        ),
                      ),
                      if (conversions.contains('image'))
                        const Text(
                          'Use Objects to view the image, resize it or save it to a file. The wrapper omits those steps.',
                        ),
                    ],
                    _entry('Filename', initial: filename),
                    _entry('Function name', initial: function),
                    const Text(
                      'Choose what the wrapper accepts and returns. Preview reads the declaration without calling the library.',
                    ),
                    if (fields.any((p) => p['required'] != true))
                      CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        title: const Text('Expose required inputs only'),
                        subtitle: const Text(
                          'Let the library supply its optional defaults.',
                        ),
                        value: requiredOnly,
                        onChanged: busy
                            ? null
                            : (value) => _change(() {
                                requiredOnly = value!;
                                if (requiredOnly) {
                                  inputs.removeWhere(
                                    (name) => fields.any(
                                      (p) =>
                                          p['name'] == name &&
                                          p['required'] != true,
                                    ),
                                  );
                                }
                              }),
                      ),
                    if (fields.isNotEmpty && !requiredOnly)
                      ExpansionTile(
                        key: ValueKey(revision),
                        initiallyExpanded:
                            omitted.isNotEmpty ||
                            values.entries.any(
                              (e) =>
                                  e.key.startsWith('Default for ') &&
                                  e.value.isNotEmpty,
                            ),
                        tilePadding: EdgeInsets.zero,
                        title: const Text('Parameters and defaults'),
                        children: [
                          const Text(
                            'Leave a default blank to keep the signature. Match the type of an existing number, boolean or string, even if the function accepts other types. Use JSON such as 4, true or "blue". Defaults are public.',
                          ),
                          const SizedBox(height: 12),
                          for (final field in fields) _parameter(field),
                        ],
                      ),
                    if (fields.isNotEmpty) ...[
                      Text(
                        'Decode JSON for selected inputs',
                        style: theme.titleSmall,
                      ),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final field in fields)
                            if ((!requiredOnly || field['required'] == true) &&
                                !omitted.contains(field['name']) &&
                                !field['name'].startsWith('new.'))
                              FilterChip(
                                label: Text(field['name']),
                                selected: inputs.contains(field['name']),
                                onSelected: busy
                                    ? null
                                    : (enabled) => _change(() {
                                        if (enabled) {
                                          inputs.add(field['name']);
                                        } else {
                                          inputs.remove(field['name']);
                                        }
                                      }),
                              ),
                        ],
                      ),
                    ],
                    if (form['receiver_result'] == null) ...[
                      if (conversions.contains('records'))
                        const Text(
                          'Table rows and Table columns both omit the DataFrame index, even if named. '
                          'To include it, review its values and add .reset_index() before .to_dict() in Python.',
                        ),
                      DropdownButtonFormField<String>(
                        key: ValueKey((revision, 'result')),
                        initialValue: conversion,
                        isExpanded: true,
                        decoration: const InputDecoration(
                          labelText: 'Result conversion',
                        ),
                        items: [
                          for (final option in conversions)
                            DropdownMenuItem(
                              value: option,
                              child: Text(choices[option]!),
                            ),
                        ],
                        onChanged: busy
                            ? null
                            : (value) => _change(() => conversion = value!),
                      ),
                      if (conversion == 'image')
                        const Text(
                          'Return the mode, dimensions and top-left pixel. Reading a pixel can load image data.',
                        ),
                      if (conversion == 'columns' || conversion == 'records')
                        Text(
                          conversion == 'columns'
                              ? 'Return all rows as lists keyed by column name.'
                              : 'Return all rows as dictionaries keyed by column name.',
                        ),
                      const Text(
                        'Check that the result supports the conversion. Accessing attributes and converting values can run code or reveal data.',
                      ),
                    ],
                    ExpansionTile(
                      key: ValueKey((revision, 'example')),
                      initiallyExpanded: includeExample,
                      tilePadding: EdgeInsets.zero,
                      title: const Text('Add a public example'),
                      childrenPadding: const EdgeInsets.only(bottom: 14),
                      children: [
                        const Text(
                          'Use generated parameter names and JSON values such as 4, true or "blue". Only hug test runs the assertion. Never include secrets.',
                        ),
                        const SizedBox(height: 16),
                        _entry('Example inputs', hint: '{"x": 9}'),
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          title: const Text('Expect plain text'),
                          subtitle: const Text(
                            'Keep spaces and line breaks exactly as typed.',
                          ),
                          value: plainText,
                          onChanged: busy
                              ? null
                              : (value) => _change(() {
                                  plainText = value!;
                                  if (invalid?.label == 'Expected result') {
                                    invalid = null;
                                  }
                                }),
                        ),
                        const SizedBox(height: 10),
                        _entry(
                          'Expected result',
                          hint: plainText ? 'Text without JSON quotes' : '3.0',
                        ),
                      ],
                    ),
                    FilledButton(
                      onPressed: busy ? null : () => _submit(),
                      child: const Text('Preview Python'),
                    ),
                  ] else ...[
                    if (saved == null) ...[
                      Text(
                        "Create ${preview!['file']} in the launch folder?",
                        style: theme.titleLarge,
                      ),
                      const Text(
                        'Review the full file. Saving creates one new file and leaves existing files untouched.',
                      ),
                    ] else ...[
                      if (showCommands) ...[
                        _readable(
                          'Saved. Review before running.\n\nhug inspect $saved\nhug design $saved\nhug ui $saved\nhug tui $saved\nhug web $saved',
                        ),
                        if (test != null)
                          _readable(
                            'Run the public example across interfaces only if it is safe to repeat the call.\n\n$test',
                          ),
                      ],
                      Wrap(
                        spacing: 8,
                        children: [
                          if (showCommands) ...[
                            TextButton.icon(
                              onPressed: () =>
                                  _copy('hug design $saved', command: true),
                              icon: const Icon(Icons.copy),
                              label: const Text('Copy Studio command'),
                            ),
                            if (test != null)
                              TextButton.icon(
                                onPressed: () => _copy(test, command: true),
                                icon: const Icon(Icons.copy),
                                label: const Text('Copy test command'),
                              ),
                          ],
                          TextButton(
                            onPressed: busy
                                ? null
                                : () => _submit(reopen: true),
                            child: const Text('Reopen saved Python'),
                          ),
                        ],
                      ),
                    ],
                    if (preview != null) ...[
                      _selectable('source', preview!['source']),
                      Align(
                        alignment: Alignment.centerLeft,
                        child: TextButton.icon(
                          onPressed: busy
                              ? null
                              : () => _copy(preview!['source']),
                          icon: const Icon(Icons.copy),
                          label: const Text('Copy Python'),
                        ),
                      ),
                    ],
                    if (saved == null)
                      Wrap(
                        spacing: 12,
                        children: [
                          TextButton(
                            onPressed: busy ? null : _editChoices,
                            child: const Text('Edit choices'),
                          ),
                          FilledButton(
                            onPressed: busy || error != null
                                ? null
                                : () => _submit(save: true),
                            child: const Text('Save new file'),
                          ),
                        ],
                      ),
                  ],
                  if (busy) const LinearProgressIndicator(),
                  if (error != null)
                    Semantics(
                      liveRegion: true,
                      child: _readable(
                        error!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                  SizedBox(key: output),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
