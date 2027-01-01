part of 'main.dart';

/// Format integer hundredths without rounding the underlying values.
String formatAmount(BigInt cents, String currency) {
  final digits = cents.abs().toString().padLeft(3, '0');
  final split = digits.length - 2;
  final whole = StringBuffer();
  for (var i = 0; i < split; i++) {
    if (i > 0 && (split - i) % 3 == 0) whole.write(',');
    whole.write(digits[i]);
  }
  final sign = cents.isNegative ? '-' : '';
  final prefix = currency.isEmpty
      ? ''
      : currency == 'USD'
      ? r'$'
      : '$currency ';
  return '$sign$prefix$whole.${digits.substring(split)}';
}

class Register extends StatefulWidget {
  const Register(
    this.spec,
    this.endpoint,
    this.file, {
    required this.tokens,
    super.key,
    this.post = postEntry,
  });
  final Node spec, tokens;
  final Uri endpoint;
  final File file;
  final Future<FormReply> Function(Uri, Node) post;
  @override
  State<Register> createState() => _RegisterState();
}

class _RegisterState extends State<Register> {
  CollectionStore? store;
  List rows = [];
  final undo = <List>[], redo = <List>[];
  final entry = GlobalKey<_FormState>();
  Node? preview, confirmed;
  bool stale = false, unreadable = false;
  String? storageError;
  bool busy = false;
  String filter = '';
  bool get blocked => stale || confirmed != null || unreadable;

  @override
  void initState() {
    super.initState();
    open();
  }

  void open() {
    unreadable = false;
    final spec = widget.spec;
    if (spec['persist'] != true) {
      rows = spec['items'];
      return;
    }
    store = CollectionStore(widget.file);
    try {
      rows = store!.open('register', spec['items']);
    } on Exception {
      unreadable = true;
    }
  }

  Future<bool> save(
    List next,
    List<List> history, {
    List<List>? reverse,
  }) async {
    try {
      if (store != null) await store!.commit(jsonEncode(next));
    } on Exception catch (error) {
      if (mounted) {
        setState(() {
          stale = error is CollectionChanged;
          storageError = stale
              ? 'Journal changed. Reopen before editing.'
              : confirmed == null
              ? 'Local change failed. Try again.'
              : 'Local save failed.';
        });
      }
      return false;
    }
    if (!mounted) return false;
    setState(() {
      storageError = null;
      confirmed = null;
      history.add(rows);
      if (history.length > 50) history.removeAt(0);
      if (reverse == null) {
        redo.clear();
      } else {
        reverse.removeLast();
      }
      rows = next;
    });
    return true;
  }

  Future<void> restore(List<List> source, List<List> target) async {
    if (busy || source.isEmpty || blocked) return;
    setState(() => busy = true);
    entry.currentState?.clearFeedback();
    await save(source.last, target, reverse: source);
    if (mounted) setState(() => busy = false);
  }

  Future<String> record(Uri uri, Node values) async {
    if (busy || blocked) return 'Journal unavailable.';
    try {
      store?.checkWritable();
    } on CollectionChanged {
      setState(() {
        stale = true;
        storageError = 'Journal changed. Reopen before editing.';
      });
      return 'Entry not sent.';
    } on Exception {
      return 'Journal unavailable. Entry not sent. Try again.';
    }
    setState(() {
      storageError = null;
      busy = true;
      if (validTransaction(values)) preview = values;
    });
    try {
      final reply = await widget.post(uri, values);
      if (reply.code >= 400) return reply.message!;
      final row = reply.data;
      if ((reply.code != 200 && reply.code != 201) ||
          row is! Node ||
          !validTransaction(row)) {
        throw const FormatException('Expected one confirmed transaction');
      }
      if (!mounted) return 'Journal closed.';
      setState(() {
        confirmed = row;
        preview = null;
      });
      if (!await save([row, ...rows], undo)) return '';
      entry.currentState?.form.currentState?.reset();
      return store == null
          ? 'Added for this session.'
          : 'Saved on this device.';
    } finally {
      if (mounted) {
        setState(() {
          preview = null;
          busy = false;
        });
      }
    }
  }

  Future<void> retrySave() async {
    final row = confirmed;
    if (row == null || busy || stale) return;
    setState(() => busy = true);
    final saved = await save([row, ...rows], undo);
    if (!mounted) return;
    if (saved) entry.currentState?.savedLocally();
    setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) {
    if (unreadable) {
      return Column(
        children: [
          const Text(
            'Cannot open this journal. Check the saved file before editing.',
          ),
          OutlinedButton(
            onPressed: () => setState(open),
            child: const Text('Retry opening'),
          ),
        ],
      );
    }
    final accent = surfaceAccent(context, widget.tokens);
    final currency = widget.spec['currency'] as String? ?? 'USD';
    final pending = preview;
    final visible = [?pending, ...rows]
        .where((r) => (r['label'] as String).toLowerCase().contains(filter))
        .toList();
    var total = BigInt.zero, peak = 1;
    for (final row in visible) {
      final cents = row['cents'] as int;
      total += BigInt.from(cents);
      if (cents.abs() > peak) peak = cents.abs();
    }
    Widget transaction(dynamic row) {
      final cents = row['cents'] as int;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 6,
        children: [
          Row(
            children: [
              Expanded(child: Text(row['label'])),
              const SizedBox(width: 8),
              Flexible(
                child: Text(
                  formatAmount(BigInt.from(cents), currency),
                  textAlign: TextAlign.end,
                ),
              ),
            ],
          ),
          FractionallySizedBox(
            alignment: Alignment.centerLeft,
            widthFactor: cents.abs() / peak,
            child: Container(
              height: 6,
              color: cents < 0 ? const Color(0xffea996c) : accent,
            ),
          ),
        ],
      );
    }

    final locked = busy || blocked;
    return ResponsiveGroup(
      horizontal: true,
      breakpoint: 760,
      gap: 28,
      children: [
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 14,
          children: [
            Text(
              preview != null
                  ? 'PROJECTED TOTAL'
                  : filter.isEmpty
                  ? 'BALANCE'
                  : 'FILTERED TOTAL',
              style: const TextStyle(letterSpacing: 2),
            ),
            Semantics(
              liveRegion: true,
              child: Text(
                formatAmount(total, currency),
                style: TextStyle(
                  color: accent,
                  fontWeight: FontWeight.bold,
                  fontSize: 36,
                ),
              ),
            ),
            TextField(
              decoration: const InputDecoration(
                labelText: 'Filter transactions',
                prefixIcon: Icon(Icons.search),
              ),
              onChanged: (text) => setState(() => filter = text.toLowerCase()),
            ),
            if (visible.isEmpty) const Text('No matching entries'),
            for (final row in visible) transaction(row),
            Wrap(
              children: [
                TextButton(
                  onPressed: locked || undo.isEmpty
                      ? null
                      : () => restore(undo, redo),
                  child: const Text('Undo'),
                ),
                TextButton(
                  onPressed: locked || redo.isEmpty
                      ? null
                      : () => restore(redo, undo),
                  child: const Text('Redo'),
                ),
              ],
            ),
          ],
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            if (storageError != null)
              Semantics(liveRegion: true, child: Text(storageError!)),
            if (confirmed != null && !busy) ...[
              const Text(
                'Server accepted this entry. Not saved on this device. Do not resubmit. Copy it before closing.',
              ),
              SelectableText(jsonEncode(confirmed)),
              if (!stale)
                OutlinedButton(
                  onPressed: retrySave,
                  child: const Text('Retry local save'),
                ),
            ],
            PreviewForm(
              widget.spec,
              key: entry,
              endpoint: widget.endpoint,
              submit: record,
              disabled: blocked || busy,
            ),
          ],
        ),
      ],
    );
  }
}
