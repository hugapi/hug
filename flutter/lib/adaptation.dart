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

class _AdaptationState extends State<_Adaptation> {
  static const choices = {
    '': 'Generated default',
    'raw': 'Keep the original result',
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
  final inputs = <String>{};
  String conversion = '';
  bool requiredOnly = false, busy = false;
  ExplorerData? preview;
  String? error, saved;
  final output = GlobalKey();

  Future<void> _submit({bool save = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    final response = await widget.request(
      save
          ? {'action': 'save_adapt', 'review': preview!['review']}
          : {
              'action': 'adapt',
              'module': widget.module,
              'symbol': widget.form['name'],
              'variant': ?widget.form['variant'],
              'json_inputs': inputs.toList(),
              'required_only': requiredOnly,
              'conversion': conversion,
            },
    );
    if (!mounted) return;
    setState(() {
      busy = false;
      if (response['error'] case String message) {
        error = message;
        if (!save) preview = null;
      } else if (save) {
        saved = "${response['saved']}:${response['function']}";
      } else {
        preview = response;
      }
    });
    if (error == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (output.currentContext case final BuildContext anchor) {
        Scrollable.ensureVisible(anchor);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final form = widget.form;
    final fields = (form['parameters'] as List).cast<ExplorerData>();
    final theme = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Adapt as Python')),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 14,
                children: [
                  _readable(
                    "${widget.module}.${form['name']}${form['signature']}",
                    style: theme.titleMedium,
                  ),
                  if (preview == null) ...[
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
                            : (value) => setState(() {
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
                            if (!requiredOnly || field['required'] == true)
                              FilterChip(
                                label: Text(field['name']),
                                selected: inputs.contains(field['name']),
                                onSelected: busy
                                    ? null
                                    : (enabled) => setState(() {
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
                      DropdownButtonFormField<String>(
                        initialValue: conversion,
                        isExpanded: true,
                        decoration: const InputDecoration(
                          labelText: 'Result conversion',
                        ),
                        items: [
                          for (final entry in choices.entries)
                            DropdownMenuItem(
                              value: entry.key,
                              child: Text(entry.value),
                            ),
                        ],
                        onChanged: busy
                            ? null
                            : (value) => setState(() => conversion = value!),
                      ),
                      const Text(
                        'Check that the result supports the conversion. Accessing attributes and converting values can run code or reveal data.',
                      ),
                    ],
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
                    ] else
                      _readable(
                        'Saved. Review before running.\n\nhug inspect $saved\nhug design $saved\nhug ui $saved\nhug tui $saved\nhug web $saved',
                      ),
                    _readable(preview!['source']),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        icon: const Icon(Icons.copy),
                        label: const Text('Copy Python'),
                        onPressed: () async {
                          try {
                            await Clipboard.setData(
                              ClipboardData(text: preview!['source']),
                            );
                          } catch (_) {
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                const SnackBar(
                                  content: Text(
                                    'Clipboard unavailable. Select the source to copy it manually.',
                                  ),
                                ),
                              );
                            }
                          }
                        },
                      ),
                    ),
                    if (saved == null)
                      Wrap(
                        spacing: 12,
                        children: [
                          TextButton(
                            onPressed: busy
                                ? null
                                : () => setState(() {
                                    preview = null;
                                    error = null;
                                  }),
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
