part of 'explorer.dart';

/// The module and the layout are separate transactions. Keep this receipt
/// across sketch edits so an inverse always addresses the original signatures.
class _BatchReceipt {
  _BatchReceipt(this.signatures, this.targets);
  final List<Data> signatures;
  final List<int> targets;
}

class _SketchModule extends StatefulWidget {
  const _SketchModule(
    this.request,
    this.forms,
    this.history,
    this.remember, {
    required this.replacesHistory,
  });
  final bool replacesHistory;
  final Request request;
  final List<Data> forms;
  final _BatchReceipt? history;
  final ValueChanged<_BatchReceipt> remember;
  @override
  State<_SketchModule> createState() => _SketchModuleState();
}

class _SketchModuleState extends State<_SketchModule> {
  late _BatchReceipt? receipt = widget.history;
  String file = 'actions.py';
  bool busy = false;
  String? error;

  Future<void> perform(Future<void> Function() run) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await run();
    } catch (e) {
      error = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> review() => perform(() async {
    final prior = receipt;
    final signatures =
        prior?.signatures ??
        <Data>[
          for (final form in widget.forms)
            <String, dynamic>{
              ...form['signature'] as Data,
              'path': file.trim(),
            },
        ];
    final request = <String, dynamic>{
      'op': prior == null ? 'sketch_functions' : 'sketch_functions_undo',
      if (prior == null) 'mode': 'review',
      'signatures': signatures,
    };
    final candidate = await widget.request(request);
    final diff = candidate['diff'], digest = candidate['digest'];
    final remove = prior != null && prior.targets.isNotEmpty;
    if (diff is! String ||
        diff.isEmpty ||
        digest is! String ||
        digest.isEmpty ||
        (prior != null && candidate['removing'] != remove)) {
      throw const FormatException(
        'Check the module on disk before continuing.',
      );
    }
    if (!mounted ||
        !await _confirm(
          context,
          title: remove ? 'Review removal' : 'Review Python',
          message: [
            if (prior == null && widget.replacesHistory) 'Saving replaces Undo or Redo for the previously generated module. Existing files stay untouched.',
            ..._strings(candidate['review']),
          ].join('\n\n'),
          accept: remove
              ? 'Remove module'
              : prior != null
              ? 'Restore module'
              : 'Save functions',
          consent: remove
              ? 'I checked for callers and want to remove the unchanged file.'
              : 'I reviewed the Python and will implement these functions before running.',
          diff: diff,
        ) ||
        !mounted)
      return;
    final saved = await widget.request({
      ...request,
      if (prior == null) 'mode': 'save',
      'digest': digest,
      'acknowledged': true,
    });
    if ((prior == null && saved['saved'] != true) ||
        (prior != null && saved['removed'] != remove)) {
      throw const FormatException(
        'Check your files. Studio could not confirm the save.',
      );
    }
    final ids = remove ? <int>[] : (saved['targets'] as List).cast<int>();
    if (!remove &&
        (ids.length != signatures.length || ids.toSet().length != ids.length)) {
      throw const FormatException(
        'Refresh the project to locate the saved functions.',
      );
    }
    final next = _BatchReceipt(signatures, ids);
    receipt = next;
    widget.remember(next);
  });

  Future<void> locate(int index) => perform(() async {
    final selection = receipt!;
    final id = selection.targets[index];
    final document = await widget.request({'op': 'open', 'target': id});
    if (!mounted) return;
    await showPython(context, widget.request, {
      'target': id,
      'revision': document['revision'],
    });
  });

  @override
  Widget build(BuildContext context) {
    final batch = receipt;
    final saved = batch != null && batch.targets.isNotEmpty;
    return PopScope(
      canPop: !busy,
      child: AlertDialog(
        title: Text(
          batch == null
              ? 'Create Python functions'
              : batch.signatures.first['path'],
        ),
        scrollable: true,
        content: SizedBox(
          width: 510,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            spacing: 12,
            children: [
              if (batch == null) ...[
                const Text(
                  'Create one file with the typed functions below. Your layout stays in the sketch until you connect the implementations.',
                ),
                TextFormField(
                  initialValue: file,
                  decoration: const InputDecoration(
                    labelText: 'New Python file',
                  ),
                  enabled: !busy,
                  onChanged: (v) => file = v,
                ),
                for (final form in widget.forms)
                  Text(form['signature']['name']),
              ] else if (saved) ...[
                const Text(
                  'Implement each function in your editor. Return to the sketch and choose Bind Python to check the updated file.',
                ),
                for (final (i, sig) in batch.signatures.indexed)
                  OutlinedButton.icon(
                    onPressed: busy ? null : () => locate(i),
                    icon: const Icon(Icons.code),
                    label: Text('Locate ${sig['name']}'),
                  ),
              ] else
                const Text(
                  'Removed the generated file. Your sketch is still here.',
                ),
              if (error != null)
                Semantics(
                  liveRegion: true,
                  child: Text(
                    error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: busy ? null : () => Navigator.pop(context),
            child: Text(batch == null ? 'Cancel' : 'Return to sketch'),
          ),
          if (batch == null)
            FilledButton(
              onPressed: busy ? null : review,
              child: const Text('Review functions'),
            )
          else
            TextButton(
              onPressed: busy ? null : review,
              child: Text(saved ? 'Undo creation' : 'Redo creation'),
            ),
        ],
      ),
    );
  }
}
